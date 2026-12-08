"""Archive inbound interactions and coordinate explicitly authorized scheduled replies."""
import argparse, datetime as dt, json, os, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import mediatool as m
from modules.engagement import reply_once as once

def schema(db):
    once.schema(db)
    db.execute('CREATE TABLE IF NOT EXISTS interactions(id TEXT PRIMARY KEY, body TEXT NOT NULL, ticket TEXT, created REAL NOT NULL)')
    db.execute("INSERT OR IGNORE INTO settings VALUES('scheduled_policy','{}')")
    db.commit()

def archive(db,p):
    once.binding(db,p)
    once.required(p,('original_text','source_time','nickname'))
    if p.get('direction')!='inbound': raise ValueError('只采集收到的评论或私信')
    stamp=dt.datetime.fromisoformat(p['source_time'])
    if stamp.tzinfo is None or stamp.timestamp()>time.time()+60: raise ValueError('来源时间须真实且带时区')
    key,_=once.binding(db,p)
    old=db.execute('SELECT * FROM interactions WHERE id=?',(key,)).fetchone()
    body=m.dump({k:p[k] for k in ('account','profile','channel','peer_id','target_id','video_id','text','original_text','source_time','nickname','direction','inbound_checked','test') if k in p})
    if old:
        before=json.loads(old['body'])
        if any(before[k]!=p[k] for k in ('original_text','source_time','peer_id','channel','target_id')):
            raise ValueError('同一来源内容不一致，需人工核对')
        return {'id':key,'existing':True}
    db.execute('INSERT INTO interactions VALUES(?,?,NULL,?)',(key,body,time.time()))
    return {'id':key,'existing':False}


def policy_check(db,p):
    cfg=m.setting(db,'scheduled_policy')
    if m.setting(db,'mode')!='scheduled' or not cfg.get('enabled'): raise ValueError('定时回复未启用')
    if time.time() >= cfg['until'] or once.binding(db,p)[1] != cfg['binding']:
        raise ValueError('授权已过期或来源不符')
    if p['text']!=cfg['text'] or p['account']!=cfg['account']: raise ValueError('超出固定文案或账号范围')
    if p.get('test') or p['target_id'].startswith('manual:'): raise ValueError('自动任务不允许测试或手工事件编号')
    if dt.datetime.fromisoformat(p['source_time']).timestamp() < cfg['since']: raise ValueError('来源不符合授权时段')
    lease=m.setting(db,'lease')
    if not lease or lease['until']<=time.time(): raise ValueError('账号租约不存在或过期')
    return cfg

def run(db,action,p):
    if action=='archive': return archive(db,p)
    if action=='status': return {'expires':m.setting(db,'scheduled_policy').get('until'),'mode':m.setting(db,'mode'),'counts':dict(db.execute('SELECT state,count(*) FROM single_replies GROUP BY state'))}
    if action=='enable':
        once.required(p, ('account','text','authorization','platform_evidence'))
        if p.get('user_authorized') is not True or p.get('platform_allowed') is not True:
            raise ValueError('须核实平台许可和本条逐字授权')
        if m.setting(db,'mode') != 'shadow':
            raise ValueError('请先暂停既有许可')
        if p['target_id'].startswith('manual:') or p.get('test'):
            raise ValueError('仅限已核对的真实入站事件')
        _,bound=once.binding(db,p)
        now=time.time()
        cfg=dict(account=p['account'],text=p['text'],authorization=p['authorization'],
                 enabled=True,since=now-86400,until=now+900,binding=bound,
                 platform_evidence=p['platform_evidence'])
        m.put(db,'scheduled_policy',cfg)
        m.put(db,'mode','scheduled')
        return {'expires':cfg['until']}
    once.required(p,('id',))
    row=db.execute('SELECT * FROM interactions WHERE id=?',(p['id'],)).fetchone()
    if row is None: raise ValueError('先 archive 来源内容')
    source=json.loads(row['body'])
    if action=='link':
        ticket=p['ticket']; r=db.execute('SELECT target_key,binding FROM single_replies WHERE ticket=?',(ticket,)).fetchone()
        key,bound=once.binding(db,source)
        if r is None or r['target_key']!=key or r['binding']!=bound: raise ValueError('ticket 与来源不匹配')
    elif action=='prepare':
        cfg=policy_check(db,source)
        if row['ticket']: return {'skip':True,'ticket':row['ticket']}
        args=dict(source,request_id='scheduled:'+p['id'],user_authorized=True,authorization=cfg['authorization'])
        result=once.run(db,'prepare',args,automatic=True); ticket=result['ticket']
    elif action=='claim':
        policy_check(db,source)
        args=dict(source,ticket=row['ticket'],identity_checked=p.get('identity_checked'),history_checked=p.get('history_checked'),identity_receipt=p.get('identity_receipt'))
        result=once.run(db,'claim',args,automatic=True)
        m.put(db,'mode','shadow')
        m.put(db,'scheduled_policy',{})
        return result
    else: raise ValueError('未知动作')
    db.execute('UPDATE interactions SET ticket=? WHERE id=?',(ticket,p['id']))
    return {'id':p['id'],'ticket':ticket}

def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(); ap.add_argument('--account',required=True); ap.add_argument('--data-root',type=Path,required=True)
    ap.add_argument('action',choices=['archive','status','enable','link','prepare','claim'])
    a=ap.parse_args(); db=m.connect(a.data_root,a.account); schema(db)
    p={} if a.action in ('status',) else json.load(sys.stdin)
    with db:
        db.execute('BEGIN IMMEDIATE'); result=run(db,a.action,p)
    print(m.dump(result))
if __name__=='__main__':
    try: main()
    except (ValueError,KeyError,sqlite3.Error,OSError) as e: sys.exit(str(e))
