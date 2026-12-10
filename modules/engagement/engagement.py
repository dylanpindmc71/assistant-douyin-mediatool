"""Archive inbound interactions and coordinate explicitly authorized scheduled replies."""
import fcntl
import argparse, datetime as dt, json, os, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import mediatool as m
from modules.engagement import reply_once as once, review
def schema(db):
    once.schema(db)
    db.execute('CREATE TABLE IF NOT EXISTS interactions(id TEXT PRIMARY KEY, body TEXT NOT NULL, ticket TEXT, created REAL NOT NULL)')
    db.execute("INSERT OR IGNORE INTO settings VALUES('scheduled_policy','{}')")
    review.schema(db)
    db.commit()

def archive(db,p):
    once.binding(db,p)
    once.required(p,('original_text','source_time','nickname'))
    if p.get('direction')!='inbound': raise ValueError('只采集收到的评论或私信')
    stamp=dt.datetime.fromisoformat(p['source_time'])
    if stamp.tzinfo is None or stamp.timestamp()>time.time()+60: raise ValueError('来源时间须真实且带时区')
    key,_=once.binding(db,p)
    config=m.setting(db,'review_config')
    if config and db.execute("""SELECT 1 FROM interactions WHERE id!=?
             AND json_extract(body,'$.channel')=? AND trim(json_extract(body,'$.target_id'))=?""",
             (key,p['channel'],p['target_id'].strip())).fetchone():
        raise ValueError("同一平台来源的身份发生变化，待核对")
    old=db.execute('SELECT * FROM interactions WHERE id=?',(key,)).fetchone()
    body=m.dump({k:p[k] for k in ('account','profile','channel','peer_id','target_id','video_id','text','original_text','source_time','nickname','direction','inbound_checked','test') if k in p})
    if not p.get('test') and not p['target_id'].strip().casefold().startswith('manual:'):
        once.observation(db, p, register=True)
    if old:
        before=json.loads(old['body'])
        if any(before[k]!=p[k] for k in ('original_text','source_time','peer_id','channel','target_id')):
            raise ValueError('同一来源内容不一致，需人工核对')
        item=db.execute("SELECT * FROM review_items WHERE source=?", (key,)).fetchone()
        return {'id':key,'existing':True,'route':item['route'] if item else 'historical'}
    db.execute('INSERT INTO interactions VALUES(?,?,NULL,?)',(key,body,time.time()))
    policy = m.setting(db,'scheduled_policy')
    if (config and policy.get('scope') == 'review' and m.setting(db,'mode') == 'scheduled'
            and time.time() < policy['until']):
        item=review.choose(db,key,p,config)
        return {'id':key,'existing':False,'route':item['route'],'number':item['number']}
    return {'id':key,'existing':False}

def policy_check(db,p,approved=None):
    cfg=m.setting(db,'scheduled_policy')
    if m.setting(db,'mode')!='scheduled' or not cfg.get('enabled'): raise ValueError('定时回复未启用')
    if time.time() >= cfg['until'] or (cfg.get('scope') != 'review' and once.binding(db,p)[1] != cfg['binding']):
        raise ValueError('授权已过期或来源不符')
    if p['text']!=(cfg['text'] if approved is None else approved) or p['account']!=cfg['account']: raise ValueError('超出固定文案或账号范围')
    if p.get('test') or p['target_id'].startswith('manual:'): raise ValueError('自动任务不允许测试或手工事件编号')
    if dt.datetime.fromisoformat(p['source_time']).timestamp()<cfg['since']: raise ValueError('历史消息不自动回复')
    lease=m.setting(db,'lease')
    if not lease or lease['until']<=time.time(): raise ValueError('账号租约不存在或过期')
    return cfg

def reserve_source(db, key, source, policy):
    args = dict(source, request_id='scheduled:'+key, user_authorized=True,
                authorization=policy['authorization'])
    ticket = once.run(db,'prepare',args,automatic=True)['ticket']
    db.execute('UPDATE interactions SET ticket=?,body=? WHERE id=?',(ticket,m.dump(source),key))
    return ticket


def run(db,action,p):
    if action in ('prepare', 'claim'):
        once.check_request(p)
    if action.startswith('review-'):
        return review.command(db,action,p)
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
    item=db.execute("SELECT * FROM review_items WHERE source=?", (row['id'],)).fetchone()
    config=m.setting(db,'review_config')
    approved=None
    if config and m.setting(db,'scheduled_policy').get('scope') == 'review' and action in ('prepare','claim'):
        if not item:
            return {'skip':True,'reason':'切换前已有来源'}
        if item['route']=='manual' and not row['ticket'] and config.get('target'):
            from integrations.feishu.review_queue import sync
            sync(db,config,notify=False,only=item["number"])
            item=review.get(db,item['number'])
        if item['route']=='skip' or (item['route']=='manual' and not item['confirmed']):
            return {'skip':True,'reason':review.status(db,item) if item['route']=='manual' else '排除来源'}
        approved=item['answer']
        source['text']=approved
    if action in ('prepare','claim'):
        source['contact_purpose'] = p['contact_purpose']
        once.check_request(source)
    if action=='link':
        ticket=p['ticket']; r=db.execute('SELECT target_key,binding FROM single_replies WHERE ticket=?',(ticket,)).fetchone()
        key,bound=once.binding(db,source)
        if r is None or r['target_key']!=key or r['binding']!=bound: raise ValueError('ticket 与来源不匹配')
    elif action=='prepare':
        if row['ticket']: return {'skip':True,'ticket':row['ticket']}
        cfg=policy_check(db,source,approved)
        if item and item['route']=='manual':
            return {'id':row['id'],'review_version':item['version'],'reply':source['text']}
        ticket=reserve_source(db,row['id'],source,cfg)
    elif action=='claim':
        cfg=policy_check(db,source,approved)
        ticket=row['ticket']
        if item and item['route']=='manual' and not ticket:
            if p.get('review_version')!=item['version']:
                raise ValueError('管理员答复版本已变化，请重新核对')
            ticket=reserve_source(db,row['id'],source,cfg)
        args=dict(source,ticket=ticket,identity_checked=p.get('identity_checked'),history_checked=p.get('history_checked'),identity_receipt=p.get('identity_receipt'))
        result = once.run(db,'claim',args,automatic=True)
        if cfg.get('scope') != 'review':
            m.put(db,'mode','shadow')
            m.put(db,'scheduled_policy',{})
        return dict(result,reply=source['text'])
    else: raise ValueError('未知动作')
    db.execute('UPDATE interactions SET ticket=? WHERE id=?',(ticket,p['id']))
    return {'id':p['id'],'ticket':ticket,'reply':source['text']}

def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(); ap.add_argument('--account',required=True); ap.add_argument('--data-root',type=Path,required=True)
    ap.add_argument('action',choices=['archive','status','enable','link','prepare','claim',*review.ACTIONS])
    a=ap.parse_args(); db=m.connect(a.data_root,a.account)
    lock=open(m.folder(a.data_root,a.account)/"review.lock","a")
    fcntl.flock(lock,fcntl.LOCK_EX)
    schema(db)
    p={} if a.action in ('status','refresh','review-list','review-sync','review-rules') else json.load(sys.stdin)
    with db:
        db.execute('BEGIN IMMEDIATE'); result=run(db,a.action,p)
    print(m.dump(result))
if __name__=='__main__':
    try: main()
    except (ValueError,KeyError,sqlite3.Error,OSError) as e: sys.exit(str(e))
