import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import mediatool as m
from modules.engagement import reply_once as r

class SingleReply(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=m.connect(Path(self.tmp.name),'alice')
        m.put(self.db,'profile','sample')
        r.schema(self.db)
        self.p=dict(contact_purpose='reply_to_inbound',account='alice',profile='sample',direction='inbound',inbound_checked=True,peer_id='bob',channel='dm',target_id='msg1',text='你好呀',request_id='request1',user_authorized=True,authorization='user turn reference')
    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()
    def run_action(self,a,p):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return r.run(self.db,a,p)
    def prepare(self):
        surface = 'dm_inbox' if self.p['channel'] == 'dm' else 'received_comments'
        self.run_action('observe', dict(self.p, surface=surface))
        return self.run_action('prepare',self.p)['ticket']
    def claim(self,t,**kw):
        return self.run_action('claim',dict(self.p,ticket=t,identity_checked=True,history_checked=True,identity_receipt='local evidence',**kw))
    def record(self,t,e='sender_echo'):
        return self.run_action('record',dict(ticket=t,evidence=e,receipt='local evidence'))
    def test_once_and_receipts(self):
        t=self.prepare()
        self.assertTrue(self.run_action('prepare',self.p)['reused'])
        self.claim(t)
        with self.assertRaises(ValueError): self.claim(t)
        self.assertEqual(self.record(t)['state'],'visible')
        self.assertEqual(self.record(t,'recipient_ack')['state'],'delivered')
        self.assertEqual(m.setting(self.db,'mode'),'shadow')
        self.assertFalse(m.setting(self.db,'verified'))
        self.assertFalse(m.setting(self.db,'platform_authorized'))
    def test_identity_and_payload(self):
        t=self.prepare()
        for changes in ({'account':'other'},{'peer_id':'eve'},{'text':'changed'},{'profile':'other'},{'history_checked':False}):
            p=dict(self.p,ticket=t,identity_checked=True,history_checked=True,identity_receipt='proof')
            p.update(changes)
            with self.assertRaises(ValueError): self.run_action('claim',p)
    def test_history_retest_without_deletion(self):
        self.db.execute('INSERT INTO replies VALUES(?,?,?,?)',(m.digest(self.db,'person','bob'),'greeting','old','sent'))
        self.db.commit()
        with self.assertRaises(ValueError): self.prepare()
        self.p.update(retest_of='old',retest_reason='explicit retest',retest_authorized=True)
        t=self.prepare(); self.claim(t); self.record(t)
        self.assertEqual(self.db.execute('SELECT ticket FROM replies').fetchone()[0],'old')
        self.p.update(request_id='request2',retest_of=t)
        with self.assertRaisesRegex(ValueError, '这条来源已回复'):
            self.prepare()
        self.assertEqual(self.db.execute('SELECT count(*) FROM single_replies').fetchone()[0],1)
    def test_uncertain_blocks_retest(self):
        t=self.prepare(); self.claim(t); self.record(t,'uncertain')
        self.p.update(request_id='request2',retest_of=t,retest_reason='try again',retest_authorized=True)
        with self.assertRaises(ValueError): self.prepare()
    def test_comment_separate_and_nested(self):
        self.p.update(channel='comment',video_id='v1',target_id='c1')
        t=self.prepare(); self.claim(t)
        self.assertEqual(self.record(t,'nested_author_reply')['state'],'visible')
        self.assertEqual(self.db.execute('SELECT count(*) FROM replies').fetchone()[0],0)
    def test_pause_revokes_reservation(self):
        t=self.prepare()
        subprocess.run([sys.executable,'-B',str(Path(m.__file__)),
                        '--account','alice','--data-root',self.tmp.name,'pause'],
                       check=True,capture_output=True)
        with self.assertRaises(ValueError): self.claim(t)
        self.assertEqual(self.db.execute('SELECT state FROM single_replies').fetchone()[0],'cancelled')
    def test_expiry_cancel_and_mutated_request(self):
        t=self.prepare()
        self.db.execute('UPDATE single_replies SET created=0'); self.db.commit()
        with self.assertRaises(ValueError): self.claim(t)
        self.assertEqual(self.run_action('cancel',{'ticket':t})['state'],'cancelled')
        self.p['text']='other'
        with self.assertRaises(ValueError): self.prepare()

if __name__=='__main__': unittest.main()
