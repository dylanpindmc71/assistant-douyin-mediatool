import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from openpyxl import Workbook

import mediatool as m
from core.storage import folder
from integrations.feishu import tables
from modules.analytics import works
from modules.engagement import engagement, reply_once


class Release(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.account = 'fixture_owner'
        self.config = dict(profile='fixture_profile', groups=['示例群'])
        self.home = self.root / 'douyin-clean-v1' / self.account

    def cli(self, action, body=None, account=None, fail=False):
        # A missing browser/Lark executable must not affect local commands.
        result = subprocess.run([sys.executable, '-B', str(Path(m.__file__)),
                                 '--account', account or self.account, '--data-root', str(self.root), action],
                                input=json.dumps(body), text=True, capture_output=True,
                                cwd=self.root, env={**os.environ, 'PATH': str(self.root)})
        if fail:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_separate_accounts_and_legacy(self):
        legacy = self.root / self.account / 'mediatool' / 'state.sqlite3'
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(b'old')
        self.cli('configure', self.config)
        self.assertEqual({p.stem for p in self.home.glob('*.sqlite3')},
                         {'benchmark','analytics','engagement','group_digest'})
        self.assertEqual(legacy.read_bytes(), b'old')
        self.assertEqual(self.cli('status', account='fixture_other')['groups'], [])
        self.assertFalse(self.cli('status')['scheduled_enabled'])
        self.assertFalse(self.cli('status')['private_verified'])
        self.cli('flush', fail=True)
        self.cli('flush-groups', fail=True)
        self.cli('sync-rules', fail=True)

    def test_path_checks(self):
        self.cli('status', account='../escape', fail=True)
        with self.assertRaises(ValueError):
            folder(Path(m.__file__).parent, self.account)
        (self.root / 'douyin-clean-v1').symlink_to(self.root)
        self.cli('configure', self.config, fail=True)

    def test_group_allowlist_and_no_copy_to_engagement(self):
        self.cli('configure', self.config)
        p = dict(account=self.account, group='示例群', date='2025-01-01',
                 focus=['示例'], 话题='主题', 摘要='样例', 证据='匿名', 覆盖='部分', 选题与关键词='示例')
        self.cli('group', dict(p, group='示例群扩展'), fail=True)
        self.cli('group', p)
        self.cli('group', dict(p, 摘要='更新'))
        self.assertEqual(self.cli('status')['group_queue'], {'new':1})
        self.assertEqual(self.cli('status')['outbox'], {})
        q = sqlite3.connect(self.home/'group_digest.sqlite3')
        self.addCleanup(q.close)
        q.row_factory = sqlite3.Row
        self.assertIn('更新', q.execute('select body from outbox').fetchone()[0])
        db = m.connect(self.root,self.account)
        self.addCleanup(db.close)
        for key, value in dict(private_verified=True, acl='[]', base='fake',
                               table_ids={'群聊摘要':'test_table'}).items():
            m.put(db, key, value)
        db.commit()
        with patch.object(tables,'privacy',return_value=[]), patch.object(tables,'records',return_value=[]), patch.object(tables,'base',return_value={'created':True}):
            self.assertEqual(tables.flush(db,q), {'synced':1})
            self.assertEqual(tables.flush(db,q), {'synced':0})
        self.assertEqual(self.cli('status')['group_queue'], {'done':1})

    def test_snapshots(self):
        self.cli('configure', self.config)
        self.assertEqual(self.cli('trends')['snapshots'], [])
        for n in (10,12,20):
            book = Workbook()
            book.active.append(['作品名称','发布时间','播放量'])
            book.active.append(['测试','2025-01-01',n])
            book.save(self.root/'test.xlsx')
            book.close()
            works.ingest_export(self.root/'test.xlsx',self.home/'analytics.sqlite3')
        self.assertEqual([s['plays'] for s in self.cli('trends')['snapshots']],[20,12])

    def test_drafts_and_leases(self):
        self.cli('configure', dict(self.config, rules=[dict(kind='问候',keywords='你好',reply='示例')]))
        lease = self.cli('begin-run')
        self.cli('begin-run',fail=True)
        self.cli('end-run',dict(id='wrong'),fail=True)
        self.cli('end-run',dict(id=lease['id']))
        p = dict(account=self.account, peer_id='sample', message_id='example',
                 time=dt.datetime.now(dt.timezone.utc).isoformat(),type='dm',direction='inbound',text='你好')
        self.assertEqual(self.cli('preview',p)['action'],'preview')
        self.cli('preview',dict(p,direction='outbound'),fail=True)

    def test_scheduled_scope(self):
        self.cli('configure',self.config)
        db=m.connect(self.root,self.account)
        self.addCleanup(db.close)
        engagement.schema(db)
        def call(a,p):
            if a in ('prepare','claim'):
                p = dict(p, contact_purpose='reply_to_inbound')
            with db:
                return engagement.run(db,a,p)
        src=dict(account=self.account,profile='fixture_profile',peer_id='fixture_peer',channel='comment',
                 target_id='sample',video_id='example',text='示例',direction='inbound',inbound_checked=True,
                 source_time=dt.datetime.now(dt.timezone.utc).isoformat(),original_text='样本',nickname='fixture')
        for invalid in (dict(direction='outbound'),dict(inbound_checked=False)):
            with self.assertRaises(ValueError):
                call('archive',dict(src,**invalid))
            with self.assertRaises(ValueError):
                reply_once.run(db,'prepare',dict(src,**invalid,user_authorized=True,authorization='example',request_id='test'))
        event=call('archive',src)
        with self.assertRaises(ValueError):
            call('prepare',event)
        auth=dict(src,user_authorized=True,authorization='fixture')
        with self.assertRaises(ValueError):
            call('enable',auth)
        call('enable',dict(auth,platform_allowed=True,platform_evidence='fixture'))
        with self.assertRaises(ValueError):
            call('prepare',event)
        with db:
            m.put(db,'lease',dict(id='fixture',until=time.time()+300))
        other=call('archive',dict(src,target_id='another'))
        with self.assertRaises(ValueError):
            call('prepare',other)
        ticket=call('prepare',event)['ticket']
        claim=dict(event,identity_checked=True,history_checked=True,identity_receipt='proof')
        self.assertTrue(call('claim',claim)['send_once'])
        self.assertEqual(m.setting(db,'mode'),'shadow')
        with self.assertRaises(ValueError):
            call('claim',claim)
        with db:
            reply_once.run(db,'record',dict(ticket=ticket,evidence='nested_author_reply',receipt='sample'))
        self.assertEqual(db.execute('SELECT count(*) FROM outbox').fetchone()[0],0)
