"""Supervised one-reply ledger. Never drives a browser or enables auto-send."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from mediatool import connect, digest, dump, setting
from modules.engagement.contact_guard import RISK, check_request


def schema(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS inbound_observations(
      source_key TEXT PRIMARY KEY, target_binding TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS single_replies(
      ticket TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL,
      target_key TEXT NOT NULL, binding TEXT NOT NULL, peer TEXT NOT NULL,
      channel TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL,
      parent TEXT, authorization TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS single_reply_events(
      id INTEGER PRIMARY KEY, ticket TEXT NOT NULL, at REAL NOT NULL,
      state TEXT NOT NULL, evidence TEXT NOT NULL, receipt TEXT NOT NULL);
    ''')


def required(p, keys):
    for k in keys:
        if not isinstance(p.get(k), str) or not p[k].strip():
            raise ValueError('缺少字段: ' + k)


def inbound_target(db, p):
    if p.get('direction') != 'inbound' or p.get('inbound_checked') is not True:
        raise ValueError(RISK)
    required(p, ('account','profile','peer_id','channel','target_id'))
    if p['account'] != setting(db, 'account') or p['profile'] != setting(db, 'profile'):
        raise ValueError('账号或浏览器配置不匹配')
    if p['channel'] not in ('dm','comment'):
        raise ValueError('channel 必须为 dm/comment')
    if p['channel'] == 'comment':
        required(p, ('video_id',))
    target = digest(db, 'single-target', p['channel'], p['peer_id'], p.get('video_id',''), p['target_id'])
    return target


def binding(db, p):
    required(p, ('text',))
    target = inbound_target(db, p)
    return target, digest(db, target, p['text'], p['profile'])


def observation(db, p, *, register=False):
    target = inbound_target(db, p)
    if p.get('test') or p['target_id'].strip().casefold().startswith('manual:'):
        raise ValueError(RISK)
    key = digest(db, 'inbox-platform-id', p['channel'], p['target_id'].strip())
    identity = digest(db, 'inbox-observation', target, p['profile'])
    if register:
        db.execute('INSERT OR IGNORE INTO inbound_observations VALUES(?,?)', (key, identity))
    row = db.execute('SELECT target_binding FROM inbound_observations WHERE source_key=?', (key,)).fetchone()
    if row is None or row[0] != identity:
        raise ValueError(RISK + " 请先从收件箱或收到的评论登记同一条平台来源。")



def event(db, ticket, state, evidence='', receipt=''):
    db.execute('INSERT INTO single_reply_events(ticket,at,state,evidence,receipt) VALUES(?,?,?,?,?)',
               (ticket,time.time(),state,evidence,receipt))


def run(db, action, p, automatic=False):
    if action == 'observe':
        surfaces = {'dm': 'dm_inbox', 'comment': 'received_comments'}
        if p.get('channel') not in surfaces or p.get('surface') != surfaces[p['channel']]:
            raise ValueError(RISK)
        observation(db, p, register=True)
        return {'observed': True}
    if action in ('prepare', 'claim'):
        check_request(p)
        observation(db, p)
    if action == 'history':
        return {'single': [dict(r) for r in db.execute('SELECT ticket,channel,state,created,parent FROM single_replies ORDER BY created DESC LIMIT 50')], 'legacy': [dict(r) for r in db.execute('SELECT ticket,rule,status FROM replies LIMIT 50')]}
    if action == 'prepare':
        if setting(db,'mode') != ('scheduled' if automatic else 'shadow'):
            raise ValueError('单条人工回复要求 shadow；先 pause')
        target, bound = binding(db,p)
        required(p, ('request_id','authorization'))
        if p.get('user_authorized') is not True:
            raise ValueError('需要用户对本条目标和逐字文案的明确授权')
        req = digest(db,'single-request',p['request_id'])
        old = db.execute('SELECT * FROM single_replies WHERE request_key=?',(req,)).fetchone()
        if old:
            if old['binding'] != bound:
                raise ValueError('同一 request_id 不可改变目标或文案')
            return {'ticket':old['ticket'],'state':old['state'],'reused':True}
        prior = db.execute('SELECT * FROM single_replies WHERE target_key=? ORDER BY created DESC,rowid DESC LIMIT 1',(target,)).fetchone()
        peer = digest(db,'person',p['peer_id'])
        legacy = db.execute('SELECT ticket FROM replies WHERE peer=? LIMIT 1',(peer,)).fetchone() if p['channel']=='dm' else None
        if prior and prior['state'] in ('visible','delivered'):
            raise ValueError(RISK + " 这条来源已回复；请等待对方的新消息。")
        parent = prior['ticket'] if prior else (legacy['ticket'] if legacy else None)
        if automatic and parent:
            raise ValueError('已回复或存在历史许可，禁止重复')
        if parent:
            required(p, ('retest_of','retest_reason'))
            if p['retest_of'] != parent or p.get('retest_authorized') is not True:
                raise ValueError('历史已存在；重测需明确授权并引用最新 ticket')
            if prior and prior['state'] in ('reserved','sending','uncertain'):
                raise ValueError('前次结果未核清，禁止重测；先记录可核实结果或取消未发送预留')
        ticket = secrets.token_hex(16)
        db.execute('INSERT INTO single_replies VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (ticket,req,target,bound,peer,p['channel'],'reserved',time.time(),parent,
                    dump({'authorization':p['authorization'],'retest_reason':p.get('retest_reason','')})))
        event(db,ticket,'reserved')
        return {'ticket':ticket,'state':'reserved','reply':p['text'],'parent':parent}
    required(p, ('ticket',))
    row = db.execute('SELECT * FROM single_replies WHERE ticket=?',(p['ticket'],)).fetchone()
    if not row:
        raise ValueError('ticket 不存在')
    if action == 'claim':
        _, bound = binding(db,p)
        if bound != row['binding'] or setting(db,'mode') != ('scheduled' if automatic else 'shadow'):
            raise ValueError('发送绑定或模式改变')
        if row['state'] != 'reserved' or time.time()-row['created'] > 300:
            raise ValueError('ticket 已使用或过期；不得重发')
        if p.get('identity_checked') is not True or p.get('history_checked') is not True:
            raise ValueError('发送前须核对当前账号、接收方和发件历史')
        required(p, ('identity_receipt',))
        state = 'sending'
        event(db,row['ticket'],state,'preflight',p['identity_receipt'])
    elif action == 'cancel':
        if row['state'] != 'reserved':
            raise ValueError('只能取消尚未取得发送许可的预留')
        state = 'cancelled'
        event(db,row['ticket'],state)
    elif action == 'record':
        required(p, ('evidence','receipt'))
        allowed = {'uncertain':'uncertain','sender_echo':'visible','recipient_ack':'delivered','platform_delivered':'delivered'}
        if row['channel']=='comment':
            del allowed['sender_echo']
            allowed['nested_author_reply'] = 'visible'
        if p['evidence'] not in allowed:
            raise ValueError('不支持的证据')
        state = allowed[p['evidence']]
        if row['state'] not in ('sending','uncertain','visible','delivered'):
            raise ValueError('尚未取得发送许可')
        if row['state']=='delivered' and state!='delivered':
            raise ValueError('不可降级已送达记录')
        if row['channel']=='dm' and state in ('visible','delivered'):
            # Preserve old ledger; ensure future automatic greeting cannot duplicate this manual reply.
            db.execute('INSERT OR IGNORE INTO replies VALUES(?,?,?,?)',(row['peer'],'greeting',row['ticket'],'sent'))
        event(db,row['ticket'],state,p['evidence'],p['receipt'])
    else:
        raise ValueError('未知动作')
    db.execute('UPDATE single_replies SET state=? WHERE ticket=?',(state,row['ticket']))
    return {'ticket':row['ticket'],'state':state,'send_once':action=='claim'}


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--account',required=True)
    ap.add_argument('--data-root',type=Path,required=True)
    ap.add_argument('action',choices=['observe','prepare','claim','record','cancel','history'])
    a=ap.parse_args()
    db=connect(a.data_root,a.account)
    schema(db)
    p={} if a.action=='history' else json.load(sys.stdin)
    with db:
        db.execute('BEGIN IMMEDIATE')
        result=run(db,a.action,p)
    print(dump(result))


if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,sqlite3.Error,OSError) as exc:
        sys.exit(str(exc))
