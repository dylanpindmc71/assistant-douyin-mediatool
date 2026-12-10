"""Public distribution only. Verify denial before a ticket is issued or consumed."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import mediatool as m
from modules.engagement import engagement, reply_once
from modules.engagement.contact_guard import check_request


class ContactGuard(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = m.connect(Path(tmp.name), "fixture")
        self.addCleanup(self.db.close)
        m.put(self.db, "profile", "qa")
        engagement.schema(self.db)
        self.msg = dict(account="fixture", profile="qa", peer_id="person", channel="dm", target_id="m1",
                        direction="inbound", inbound_checked=True, text="资料在置顶", contact_purpose="reply_to_inbound",
                        authorization="本次答复", user_authorized=True, request_id="r")
        self.proof = dict(identity_receipt="fixture", history_checked=True, identity_checked=True)

    def run_once(self, action, **fields):
        with self.db:
            return reply_once.run(self.db, action, dict(self.msg, **fields))

    def test_stops_marketing_tasks_and_lists(self):
        for purpose in (None, "unsolicited_dm", "mass_send", "content_push", "lead_generation"):
            with self.subTest(purpose=purpose), self.assertRaisesRegex(ValueError, "账号风险"):
                check_request(dict(contact_purpose=purpose))
        for fields in (dict(operator_request="把链接群发"), dict(recipients=["a","b"]),
                       dict(text="加我微信领优惠券"), dict(text="扫　码 领券")):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "账号风险"):
                check_request(dict(self.msg, **fields))

    def test_requires_observed_original_and_same_recipient(self):
        with self.assertRaisesRegex(ValueError, "平台来源"):
            self.run_once("prepare")
        for fields in (dict(surface="public_profile"), dict(surface="received_comments"),
                       dict(surface="dm_inbox", target_id="manual:1"), dict(surface="dm_inbox", direction="outbound")):
            with self.assertRaisesRegex(ValueError, "已阻止"):
                self.run_once("observe", **fields)
        self.run_once("observe", surface="dm_inbox")
        with self.assertRaisesRegex(ValueError, "已阻止"):
            self.run_once("observe", surface="dm_inbox", peer_id="someone_else")
        with self.assertRaisesRegex(ValueError, "已阻止"):
            self.run_once("prepare", peer_id="someone_else")
        self.assertEqual(self.db.execute("select count(*) from single_replies").fetchone()[0], 0)

    def test_rechecks_at_claim_including_legacy_reservations(self):
        self.run_once("observe", surface="dm_inbox")
        ticket = self.run_once("prepare")["ticket"]
        with self.assertRaisesRegex(ValueError, "账号风险"):
            self.run_once("claim", ticket=ticket, contact_purpose="content_push", **self.proof)
        with self.db:
            self.db.execute("DELETE FROM inbound_observations")
        with self.assertRaisesRegex(ValueError, "平台来源"):
            self.run_once("claim", ticket=ticket, **self.proof)
        self.assertEqual(self.db.execute("select state from single_replies").fetchone()[0], "reserved")

    def test_scheduled_send_screens_selected_copy_without_screening_incoming_text(self):
        msg = dict(self.msg, nickname="fixture", source_time=datetime.now(timezone.utc).isoformat(),
                   original_text="如何屏蔽群发广告？", text="加我微信领券")
        with self.db:
            source = engagement.run(self.db, "archive", msg)
        with self.assertRaisesRegex(ValueError, "账号风险"), self.db:
            engagement.run(self.db, "prepare", dict(source, contact_purpose="reply_to_inbound"))
        self.assertEqual(self.db.execute("select count(*) from single_replies").fetchone()[0], 0)
        self.assertTrue(self.run_once("prepare", text="可以在消息设置里关闭群发提醒")["ticket"])
