import datetime as dt
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import mediatool as m
from modules.engagement import engagement as eng, review, reply_once
from integrations.feishu import review_queue as cloud


class ReviewFlow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = m.connect(Path(temp.name), "sample")
        self.addCleanup(self.db.close)
        m.put(self.db, "profile", "sample-profile")
        eng.schema(self.db)
        self.enable = dict(account="sample", authorized=True, publish_originals=True)
        self.run_cmd("review-config", dict(self.enable, default_reply="群置顶",
                     platform_allowed=True, platform_evidence="fixture", authorization="fixture",
                     until=time.time()+3600))
        self.run_cmd("review-config", self.enable)
        m.put(self.db, "lease", dict(until=time.time() + 900))
        self.db.commit()

    def run_cmd(self, action, p):
        if action in ('prepare','claim'):
            p = dict(p, contact_purpose='reply_to_inbound')
        with self.db:
            return eng.run(self.db, action, p)

    def inbound(self, key, assessment="special", **extra):
        return dict(
            dict(
                account="sample",
                profile="sample-profile",
                direction="inbound", inbound_checked=True,
                target_id=key,
                peer_id="one",
                nickname="测试",
                channel="comment",
                video_id="work",
                text="群置顶",
                assessment=assessment,
                original_text="资料找到了但安卓打不开",
                source_time=dt.datetime.now(dt.timezone.utc).isoformat(),
            ),
            **extra,
        )

    def take(self, key):
        return self.run_cmd("prepare", {"id": key})

    def test_routes_and_source_identity(self):
        r = dict(
            id="rule",
            kind="技术支持",
            keywords="安卓",
            reply="请检查版本",
            enabled=True,
            since=0,
        )
        m.put(self.db, "rules", [r])
        for num, (intent, rule, txt) in enumerate(
            [
                ("routine", None, "群置顶"),
                ("special", "rule", "请检查版本"),
                ("special", "missing", None),
                ("skip", None, None),
            ]
        ):
            source = self.inbound(str(num), intent, matched_rule=rule)
            result = self.run_cmd("archive", source)
            prepared = self.take(result["id"])
            self.assertEqual(prepared.get("reply"), txt)
            self.assertTrue(self.run_cmd("archive", source)["existing"])
        self.assertEqual(len(review.list_items(self.db)), 1)
        source = self.inbound("dm", channel="dm", peer_id="two")
        self.assertEqual(self.run_cmd("archive", source)["route"], "manual")
        with self.assertRaises(ValueError):
            self.run_cmd("archive", self.inbound("missing", assessment=None))
        self.assertEqual(
            self.run_cmd(
                "archive", self.inbound("old", source_time="2020-01-01T00:00:00+08:00")
            )["route"],
            "skip",
        )

    def test_conflict_cannot_send_until_resolved_and_only_once(self):
        result = self.run_cmd("archive", self.inbound("x"))
        n = result["number"]
        self.run_cmd(
            "review-edit", dict(number=n, version=0, text="电脑方案", confirm=True)
        )
        row = cloud.import_input(
            self.db, review.get(self.db, n), {"本次回复": "手机方案", "确认发送": True}
        )
        self.assertEqual(review.status(self.db, row), "两版待选择")
        self.assertTrue(self.take(result["id"])["skip"])
        with self.assertRaisesRegex(ValueError, "版本"):
            self.run_cmd("review-edit", dict(number=n, version=0, text="过期内容"))
        row = cloud.import_input(
            self.db,
            row,
            {
                "本次回复": "手机方案",
                "确认发送": True,
                "冲突选择": f"{row['version']} 手机",
            },
        )
        prepared = self.take(result["id"])
        claim = dict(
            id=result["id"],
            review_version=prepared["review_version"],
            identity_checked=True,
            history_checked=True,
            identity_receipt="fixture",
        )
        claimed = self.run_cmd("claim", claim)
        ticket = claimed["ticket"]
        self.assertEqual(claimed["reply"], "手机方案")
        with self.assertRaises(ValueError):
            self.run_cmd("claim", claim)
        reply_once.run(
            self.db,
            "record",
            dict(ticket=ticket, evidence="uncertain", receipt="模拟未确认"),
        )
        self.assertEqual(review.status(self.db, row), "待核实")
        self.assertTrue(self.take(result["id"])["skip"])
        with self.assertRaises(ValueError):
            self.run_cmd(
                "review-edit", dict(number=n, version=row["version"], text="晚到")
            )
        self.assertEqual(m.setting(self.db, "rules"), [])
        self.run_cmd(
            "review-template", dict(number=n, version=row["version"], keywords="安卓")
        )
        self.run_cmd(
            "review-template", dict(number=n, version=row["version"], keywords="安卓")
        )
        self.assertEqual(len(m.setting(self.db, "rules")), 1)

    def test_private_record_then_notice_retry_and_phone_input(self):
        cfg = dict(
            target={"chat_id": "oc_example"},
            table_id="tbl_example",
            base="base_example",
        )
        first = self.run_cmd("archive", self.inbound("a"))
        self.run_cmd("archive", self.inbound("b", channel="dm"))
        rows = {}

        def upsert(op, *args):
            fields = json.loads(args[args.index("--json") + 1])
            rid = "rec" + fields["编号"]
            rows.setdefault(rid, {}).update(fields)
            return {"record": {"id": rid}}

        def listing(token, table):
            return [(rid, dict(f)) for rid, f in rows.items()]

        keys = []

        def send(args):
            self.assertEqual(len(rows), 2)
            keys.append(args[args.index("--idempotency-key") + 1])
            self.assertIn("record=rec", args[-1])
            if len(keys) == 1:
                raise RuntimeError("lost ack")
            return {
                "ok": True,
                "identity": "user",
                "data": {"chat_id": "oc_example", "message_id": "om_ok"},
            }

        with (
            patch.object(cloud, "access"),
            patch.object(cloud, "check_fields"),
            patch.object(cloud.tables, "base", side_effect=upsert),
            patch.object(cloud.tables, "table_records", side_effect=listing),
            patch.object(cloud, "cli", side_effect=send),
        ):
            with self.assertRaises(RuntimeError):
                cloud.sync(self.db, cfg)
            cloud.sync(self.db, cfg)
            rows["rec1"].update({"本次回复": "手机版", "确认发送": True})
            cloud.sync(self.db, cfg)
            cloud.sync(self.db, cfg)
            self.assertEqual(keys, [keys[0], keys[0]])
            self.assertEqual(self.take(first["id"])["reply"], "手机版")

    def test_late_local_draft_and_edited_phone_confirmation(self):
        source = self.run_cmd("archive", self.inbound("late"))
        number = source["number"]
        row = cloud.import_input(
            self.db, review.get(self.db, number), {"本次回复": "A", "确认发送": True}
        )
        before = self.take(source["id"])
        changed = cloud.import_input(self.db, row, {"本次回复": "B", "确认发送": True})
        self.assertFalse(changed["confirmed"])
        self.assertTrue(
            self.run_cmd(
                "claim", dict(id=source["id"], review_version=before["review_version"])
            )["skip"]
        )
        result = self.run_cmd(
            "review-edit", dict(number=number, version=0, text="C", confirm=True)
        )
        self.assertEqual(
            (result["status"], result["local"], result["phone"]),
            ("两版待选择", "C", "B"),
        )
        edited = self.run_cmd(
            "review-edit",
            dict(
                number=number,
                version=result["version"],
                text="C",
                pick="local",
                confirm=True,
            ),
        )
        with self.assertRaisesRegex(ValueError, "版本已变化"):
            self.run_cmd(
                "claim", dict(id=source["id"], review_version=before["review_version"])
            )
        self.assertEqual(edited["reply"], "C")

    def test_ambiguous_notice_expires_without_blocking_later_items(self):
        cfg = dict(base="base", table_id="tbl", target={"chat_id": "oc_example"})
        for target in ("first", "next"):
            self.run_cmd("archive", self.inbound(target))
        self.db.execute("UPDATE review_items SET record_id='rec'||number")
        self.db.execute(
            "UPDATE review_notices SET started=1,batch='old' WHERE number=1"
        )
        with patch.object(
            cloud,
            "cli",
            return_value={
                "ok": True,
                "identity": "user",
                "data": {"chat_id": "oc_example", "message_id": "om_ok"},
            },
        ) as calls:
            self.assertEqual(cloud.notifications(self.db, cfg), 1)
            self.assertEqual(cloud.notifications(self.db, cfg), 1)
            self.assertEqual(calls.call_count, 1)
        self.assertEqual(
            self.run_cmd("review-list", {})["notification_receipts_to_check"], [1]
        )

    def test_local_template_update_and_stale_revision(self):
        original = dict(
            kind="报价", keywords="合作", reply="请描述合作形式", enabled=True
        )
        self.run_cmd("review-rule-edit", dict(original, previous=None))
        new = dict(original, reply="请说明合作形式和排期")
        self.run_cmd("review-rule-edit", dict(new, previous=original))
        self.run_cmd("review-rule-edit", dict(new, previous=original))
        with self.assertRaisesRegex(ValueError, "已被修改"):
            self.run_cmd("review-rule-edit", dict(original, previous=None))
        self.assertEqual(
            self.run_cmd("review-rules", {})["rules"][0]["reply"], new["reply"]
        )

    def test_partial_remote_create_is_adopted(self):
        self.run_cmd("archive", self.inbound("t"))
        row = review.get(self.db, 1)
        cfg = {"base": "B", "table_id": "T"}
        with patch.object(cloud.tables, "base", side_effect=RuntimeError("lost ack")):
            with self.assertRaises(RuntimeError):
                cloud.sync_row(self.db, cfg, row, {})
        row = review.get(self.db, 1)
        with self.assertRaisesRegex(ValueError, "回执待核对"):
            cloud.sync_row(self.db, cfg, row, {})
        fields = {"业务键": row["source"]}
        with patch.object(
            cloud.tables, "base", return_value={"record": {"record_id": "rec_a"}}
        ) as update:
            cloud.sync_row(self.db, cfg, row, {row["source"]: ("rec_a", fields)})
            self.assertIn("--record-id", update.call_args.args)
