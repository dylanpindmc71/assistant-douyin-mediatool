"""Collect public Douyin profile cards, store snapshots and optionally sync benchmark rows."""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
HOST = HERE.parents[1]
TAB = '对标账号拆解'
FIELDS = '业务键 批次 账号 抖音号 主页 作品ID 类型 标题 链接 卡片原值 已确认指标 采集状态 分析结果'.split()


def canonical(url):
    match = re.fullmatch(r'https://www\.douyin\.com/user/([A-Za-z0-9_-]+)/?(?:[?#].*)?', url.strip())
    if not match or match[1] == 'self':
        raise ValueError('请提供指定账号的完整抖音主页链接 /user/<ID>')
    return 'https://www.douyin.com/user/' + match[1]


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS benchmark_runs(
      run TEXT PRIMARY KEY, target TEXT NOT NULL, collected TEXT NOT NULL,
      handle TEXT, name TEXT, reason TEXT NOT NULL, requested INTEGER, analysis TEXT);
    CREATE TABLE IF NOT EXISTS benchmark_items(
      run TEXT, video TEXT, body TEXT NOT NULL, PRIMARY KEY(run,video));
    CREATE TABLE IF NOT EXISTS benchmark_sync(
      key TEXT PRIMARY KEY, dest TEXT NOT NULL, state TEXT NOT NULL, digest TEXT);
    """)


def save(db, folder, result, limit):
    url = canonical(result['target'])
    run = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + secrets.token_hex(6)
    stamp = dt.datetime.now(dt.timezone.utc).isoformat()
    cards = {v['id']:v for v in result['cards']}
    if cards and not result.get('handle'):
        raise ValueError('无法核对抖音号')
    for vid,v in cards.items():
        if not re.fullmatch(r'\d+',vid) or v['kind'] not in ('video','note') or v['url'].rstrip('/') != 'https://www.douyin.com/'+v['kind']+'/'+vid:
            raise ValueError('作品来源不匹配')
    output = folder / run
    output.mkdir(parents=True, mode=0o700)
    with db:
        db.execute('INSERT INTO benchmark_runs VALUES(?,?,?,?,?,?,?,NULL)',
                   (run,url,stamp,result.get('handle'),result.get('name'),result['reason'],limit))
        db.executemany('INSERT INTO benchmark_items VALUES(?,?,?)',[(run,k,dump(v)) for k,v in cards.items()])
    log = dict(run=run,target=url,requested=limit,collected_at=stamp,count=len(cards),reason=result['reason'],
               handle=result.get('handle'), name=result.get('name'),coverage='主页公开作品卡片，未核实的数值不参与互动排名')
    (output/'collection_log.json').write_text(dump(log))
    (output/'cards.json').write_text(dump(list(cards.values())))
    print(dump(dict(log,output=str(output))))
    return run


def attach(db, folder, run):
    if not db.execute('SELECT 1 FROM benchmark_runs WHERE run=?',(run,)).fetchone():
        raise ValueError('无此采集批次')
    files = ['deep_deconstruction.md','account_strategy.json','top_videos_deconstruction.json',
             'script_templates.json','visual_templates.json','topic_bank.json','content_calendar.json']
    data = {}
    for file in files:
        value = (folder/run/file).read_text()
        data[file] = json.loads(value) if file.endswith('json') else value
        if not data[file]:
            raise ValueError('缺少分析内容 '+file)
    ids = {r[0] for r in db.execute('SELECT video FROM benchmark_items WHERE run=?',(run,))}
    top = data['top_videos_deconstruction.json']
    if not isinstance(top,list) or any(not isinstance(v,dict) or str(v.get('video_id')) not in ids for v in top):
        raise ValueError('分析引用了本批次之外的作品')
    with db:
        existing = db.execute('SELECT analysis FROM benchmark_runs WHERE run=?',(run,)).fetchone()[0]
        if existing and existing != dump(data) and db.execute(
                'SELECT 1 FROM benchmark_sync WHERE key GLOB ?', (run+'-*-*',)).fetchone():
            raise ValueError('已同步的分析快照不可覆盖，请使用新批次')
        db.execute('UPDATE benchmark_runs SET analysis=? WHERE run=?',(dump(data),run))


def rows(db, run):
    r = db.execute('SELECT * FROM benchmark_runs WHERE run=?',(run,)).fetchone()
    if not r or not r['handle']:
        raise ValueError('没有可同步的已核对账号')
    analysis = json.loads(r['analysis'] or '{}')
    top = {str(v['video_id']):v for v in analysis.get('top_videos_deconstruction.json',[])}
    for item in db.execute('SELECT body FROM benchmark_items WHERE run=?',(run,)):
        v = json.loads(item[0])
        values = [run+'-'+v['id'],run,r['name'],r['handle'],r['target'],v['id'],v['kind'],
                  v['title'],v['url'],v['raw'],dump(v['metrics']),r['reason'],
                  dump(top[v['id']])[:3000] if v['id'] in top else '']
        yield {k:str(x) for k,x in zip(FIELDS,values) if x is not None and x!=''}
    for file,body in analysis.items():
        content = body if isinstance(body,str) else dump(body)
        for offset in range(0,len(content),3000):
            yield dict(业务键=f'{run}-{file}-{offset}',批次=run,账号=r['name'],抖音号=r['handle'],
                       主页=r['target'],类型='分析',标题=file,分析结果=content[offset:offset+3000])


def sync(db,run,api,m,config=None):
    config = db if config is None else config
    payloads = list(rows(db,run))
    if not payloads:
        return 0
    if not config.execute("SELECT 1 FROM sqlite_master WHERE name='settings'").fetchone():
        raise ValueError('请先在运营工具中绑定并核验私有飞书表')
    if not m.setting(config,'base') or not m.setting(config,'private_verified') or m.dump(api.privacy(config))!=m.setting(config,'acl'):
        raise ValueError('飞书私有权限未核验或协作范围改变')
    token = m.setting(config,'base')
    args = ['--base-token',token]
    def find():
        page = api.base('table-list',*args)
        if page.get('has_more') or page.get('total',0)>len(page['tables']):
            raise ValueError('表目录不完整')
        return [t.get('id') or t['table_id'] for t in page['tables'] if t['name']==TAB]
    matches = find()
    if not matches:
        api.base('table-create',*args,'--name',TAB,'--fields',dump([dict(name=f,type='text') for f in FIELDS]))
        matches = find()
    if len(matches)!=1:
        raise ValueError('对标表不唯一')
    dest = matches[0]
    args += ['--table-id',dest]
    schema = api.base('field-list',*args)['fields']
    if {f['name'] for f in schema if f['type']=='text'}!=set(FIELDS):
        raise ValueError('对标表字段不匹配')
    count = 0
    for body in payloads:
        key = body['业务键']
        digest = hashlib.sha256(dump(body).encode()).hexdigest()
        # The per-account file lock serializes sync. Never lock the shared
        # operations database while waiting for a remote API response.
        prev = db.execute('SELECT * FROM benchmark_sync WHERE key=?',(key,)).fetchone()
        if prev and prev['dest']!=dest:
            raise ValueError('目标表发生变化')
        if prev and prev['state']=='done' and prev['digest']==digest:
            continue
        result = api.base('record-list',*args,'--limit','2','--filter-json',
                          dump({'logic':'and','conditions':[['业务键','==',key]]}))
        ids = result.get('record_id_list')
        if ids is None:
            ids = [x['record_id'] for x in result['records']]
        if len(ids)>1 or result.get('has_more') or (prev and not ids):
            raise ValueError('重复或上次写入结果不明，请按业务键核查 '+key)
        with db:
            db.execute("INSERT OR REPLACE INTO benchmark_sync VALUES(?,?,'uncertain',?)",(key,dest,digest))
        suffix = ['--record-id',ids[0]] if ids else []
        response = api.base('record-upsert',*args,'--json',dump(body),*suffix)
        if response.get('ignored_fields') or not any(response.get(k) for k in ('record','created','updated','record_id')):
            raise ValueError('写入回执不完整 '+key)
        with db:
            db.execute("UPDATE benchmark_sync SET state='done' WHERE key=? AND digest=?",(key,digest))
        count += 1
    return count


def ego(script):
    return subprocess.run(['ego-browser','nodejs'],input=script,capture_output=True,text=True,timeout=600)


def collect(db,folder,urls,limit,space=None,expect=None):
    name='独立版对标采集-'+hashlib.sha256(dump([urls,limit]).encode()).hexdigest()[:14]
    if expect:
        name='独立版对标定位'
    cfg=dict(urls=urls,limit=limit,name=name,space=space)
    result=ego('const cfg='+dump(cfg)+';\n'+(HERE/'collect.mjs').read_text())
    lines=(result.stdout+'\n'+result.stderr).splitlines()
    data=[json.loads(s[6:]) for s in lines if s.startswith('BENCH ')]
    if not data or 'space' not in data[0]:
        raise RuntimeError('ego-lite 未返回空间编号 '+(result.stderr or result.stdout)[-500:])
    sid=int(data[0]['space'])
    print('ego-lite space',sid, file=sys.stderr)
    runs=[]
    for i,item in enumerate(data[1:]):
        if item['target']!=urls[i]:
            raise ValueError('采集批次错位')
        if expect and item['reason']!='verification' and item.get('handle')!=expect:
            raise ValueError('目标抖音号与定位结果不一致，未入库，请核查原空间')
        runs.append(save(db,folder,item,limit))
        if item['reason']=='verification':
            raise RuntimeError(f'请在任务空间 {sid} 完成验证，确认后用相同参数加 --space {sid} 继续')
    if result.returncode:
        raise RuntimeError('采集异常，保留原空间 '+str(sid)+' '+result.stderr[-400:])
    cleanup=ego(f'const t=await taskSpace({sid});await t.finish({{keep:[]}});')
    if cleanup.returncode:
        raise RuntimeError(f'请检查原任务空间 {sid} 清理结果')
    if len(runs)!=len(urls) or any(v['reason'] not in ('limit','end') for v in data[1:]):
        raise RuntimeError('采集覆盖不足，已保存可见部分，请核查 collection_log.json')
    return runs


def main():
    import fcntl
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account',required=True,help='运营账本所属账号，不是对标账号')
    parser.add_argument('--data-root',type=Path,required=True)
    parser.add_argument('--limit',type=int,default=50,choices=range(1,101),metavar='1-100')
    parser.add_argument('--space',type=int)
    parser.add_argument('--expect',help='核对已定位主页的唯一抖音号')
    parser.add_argument('--sync',action='store_true',help='同步到已核验的私有飞书对标表')
    parser.add_argument('--attach',help='保存本批次的七份分析产物')
    parser.add_argument('--retry',help='仅重试指定批次的飞书同步')
    parser.add_argument('urls',nargs='*')
    a=parser.parse_args()
    if sum(map(bool,[a.urls,a.retry,a.attach]))!=1:
        parser.error('指定有效运营账号，并选择主页链接、--attach 或 --retry 之一')
    urls=list(dict.fromkeys(canonical(url) for url in a.urls))
    if a.expect is not None and (not a.expect.strip() or len(urls)!=1 or not a.space):
        parser.error('--expect 需要一个已定位的主页和 --space')
    sys.path.insert(0,str(HOST))
    from core.storage import folder as private_folder, open_db
    base=private_folder(a.data_root,a.account)
    folder=base/'reports'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    db=open_db(base,'benchmark')
    try:
        return process_batch(a, db, folder, urls)
    finally:
        db.close()


def process_batch(a, db, folder, urls):
    from contextlib import closing
    import fcntl
    init(db)
    if a.attach:
        with (folder/'sync.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            attach(db,folder,a.attach)
            print(dump(dict(run=a.attach,attached=True)))
    runs=[a.attach or a.retry]
    if a.urls:
        runs=collect(db,folder,urls,a.limit,a.space,a.expect)
    if a.sync or a.retry:
        import mediatool
        from integrations.feishu import tables
        with closing(mediatool.connect(a.data_root,a.account)) as config, (folder/'sync.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            for run in runs:
                print(dump(dict(run=run,synced=sync(db,run,tables,mediatool,config))))


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,RuntimeError,sqlite3.Error,subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
