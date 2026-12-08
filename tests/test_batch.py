import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from modules.benchmark import batch as b

URL = 'https://www.douyin.com/user/test_A'
CARD = dict(id='123',kind='video',title='example',url='https://www.douyin.com/video/123',raw='3万',metrics={})


def profile(url=URL):
    return dict(target=url,handle=url.split('/')[-1],name='test',reason='end',cards=[CARD,CARD])


class Fake:
    def __init__(self):
        self.records = {}
        self.calls = []
        self.exists = False
        self.lost = False

    def privacy(self,db):
        return []

    def base(self,op,*args):
        self.calls.append(op)
        def arg(flag):
            return args[args.index(flag)+1]
        if op=='table-list':
            return dict(tables=[dict(name=b.TAB,table_id='tblTest')] if self.exists else [])
        if op=='table-create':
            assert arg('--name')==b.TAB and not self.exists
            self.exists=True
            self.schema=json.loads(arg('--fields'))
            return {}
        assert arg('--table-id')=='tblTest'
        if op=='field-list':
            return dict(fields=self.schema)
        if op=='record-list':
            key=json.loads(arg('--filter-json'))['conditions'][0][-1]
            return dict(record_id_list=[key] if key in self.records else [])
        assert op=='record-upsert'
        body=json.loads(arg('--json'))
        key=body['业务键']
        if self.lost:
            raise TimeoutError()
        if key in self.records:
            assert arg('--record-id')==key
        self.records[key]=body
        return dict(record_id=key)


class Batch(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.execute('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT)')
        b.init(self.db)
        self.api=Fake()
        self.cfg=dict(private_verified=True,base='fake',acl='[]')
        self.m=SimpleNamespace(setting=lambda db,k:self.cfg[k],dump=b.dump)
        with contextlib.redirect_stdout(io.StringIO()):
            self.run_id=b.save(self.db,self.folder,profile(),50)

    def sync(self):
        return b.sync(self.db,self.run_id,self.api,self.m)

    def test_batch_cli(self):
        other=URL+'B'
        def browser(script):
            if 'finish(' in script:
                return SimpleNamespace(returncode=0)
            config=json.loads(script.splitlines()[0][10:-1])
            self.assertEqual(config['urls'],[URL,other])
            out='\n'.join('BENCH '+b.dump(x) for x in [dict(space=12),profile(),profile(other)])
            return SimpleNamespace(stdout='',stderr=out,returncode=0)
        args=['batch.py','--data-root',str(self.folder),'--account','test',URL,URL+'?q=x',other]
        with patch.object(sys,'argv',args),patch.object(b,'ego',browser),contextlib.redirect_stdout(io.StringIO()):
            b.main()
        db=sqlite3.connect(self.folder/'douyin-clean-v1/test/benchmark.sqlite3')
        self.addCleanup(db.close)
        self.assertEqual(db.execute('select count(*) from benchmark_items').fetchone()[0],2)
        self.assertEqual(db.execute('select count(*) from benchmark_runs').fetchone()[0],2)
        self.assertEqual(len(db.execute("select name from sqlite_master where type='table'").fetchall()),3)

    def test_identity(self):
        for url in [URL.replace('com','com.evil'),URL.replace('test_A','self')]:
            with self.assertRaises(ValueError):
                b.canonical(url)
        with self.assertRaises(ValueError):
            b.save(self.db,self.folder,dict(profile(),handle=''),50)
        self.assertEqual(list(b.rows(self.db,self.run_id))[0]['已确认指标'],'{}')

    def test_handoff(self):
        out='BENCH {"space":42}\nBENCH '+b.dump(dict(target=URL,reason='verification',cards=[]))
        with patch.object(b,'ego',return_value=SimpleNamespace(stdout=out,stderr='',returncode=0)) as ego,contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError,'--space 42'):
                b.collect(self.db,self.folder,[URL],50)
            ego.assert_called_once()

    def test_permissions(self):
        for key,value in [('private_verified',False),('acl','changed')]:
            with patch.dict(self.cfg,{key:value}),self.assertRaises(ValueError):
                self.sync()
        self.assertEqual(self.api.calls,[])

    def test_sync_and_attach(self):
        self.assertEqual(self.sync(),1)
        self.assertEqual(self.sync(),0)
        folder=self.folder/self.run_id
        schema=json.loads((b.HERE/'references/account-deconstruction-schema.json').read_text())
        for name in schema['required_artifacts']:
            if name!='collection_log.json':
                (folder/name).write_text('[{"video_id":"999"}]')
        with self.assertRaises(ValueError):
            b.attach(self.db,self.folder,self.run_id)
        (folder/'top_videos_deconstruction.json').write_text('[{"video_id":"123"}]')
        b.attach(self.db,self.folder,self.run_id)
        self.assertEqual(self.sync(),8)
        self.assertEqual(len(self.api.records),8)
        self.assertEqual(self.sync(),0)

    def test_lost_ack(self):
        self.api.lost=True
        with self.assertRaises(TimeoutError):
            self.sync()
        self.api.lost=False
        with self.assertRaisesRegex(ValueError,'结果不明'):
            self.sync()
        self.assertEqual(self.api.calls.count('record-upsert'),1)
        self.api.records[self.run_id+'-123']={}
        self.assertEqual(self.sync(),1)
