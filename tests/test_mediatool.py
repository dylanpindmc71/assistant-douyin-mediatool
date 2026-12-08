import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mediatool as m
from integrations.feishu import tables


def rule(rid, kind, keywords, reply):
    return dict(
        id=rid, kind=kind, keywords=keywords, reply=reply, enabled=True, since=0
    )


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = m.connect(Path(tmp.name), "alice")
        self.addCleanup(self.db.close)
        self.rules = [
            rule("aaa", "问候", "", "你好呀"),
            rule("bbb", "剪辑", "模板、剪辑包", "模板说明"),
        ]
        m.put(self.db, "rules", self.rules)
        m.put(self.db, "mode", "live")
        m.put(self.db, "verified", True)
        self.ev = dict(
            account="alice",
            peer_id="stable",
            message_id="1",
            time=dt.datetime.now(dt.timezone.utc).isoformat(),
            direction="inbound",
            type="dm",
            text="你好呀",
        )

    def test_ambiguous_negation_unknown_and_disabled(self):
        self.assertIsNone(m.classify("不需要模板", self.rules))
        self.assertIsNone(m.classify("喜欢这个模板", self.rules))
        conflict = self.rules + [rule("ccc", "其他", "剪辑包", "其他")]
        self.assertIsNone(m.classify("求剪辑包", conflict))
        self.rules[1]["enabled"] = False
        self.assertIsNone(m.classify("求模板", self.rules))
        for _ in range(2):
            m.process(self.db, self.ev | dict(text="电话private-sample"))
        self.assertEqual(
            self.db.execute("select count(*) from outbox").fetchone()[0], 1
        )
        self.assertNotIn(
            "private-sample", self.db.execute("select body from outbox").fetchone()[0]
        )

    def test_gates(self):
        for patch_ in [
            dict(account="bob"),
            dict(type="group"),
            dict(peer_id=""),
            dict(direction="outbound"),
        ]:
            with self.assertRaises(ValueError):
                m.process(self.db, self.ev | patch_)
        self.assertEqual(
            m.process(self.db, self.ev | dict(time="2000-01-01T00:00:00+00:00"))[
                "action"
            ],
            "historical",
        )
        m.put(self.db, "mode", "shadow")
        with self.assertRaises(ValueError):
            m.process(self.db, self.ev, True)

    def test_cli_record_matrix(self):
        m.put(self.db, "table_ids", {"回复规则": "tbl_rules"})
        response = {
            "fields": ["类别", "启用"],
            "record_id_list": ["rec_a"],
            "data": [["问候", True]],
            "total": 1,
        }
        with patch.object(tables, "base", return_value=response):
            self.assertEqual(
                list(tables.records(self.db, "回复规则")),
                [("rec_a", {"类别": "问候", "启用": True})],
            )

    def test_rule_revision_and_outbox_recovery(self):
        m.put(self.db, "base", "demo")
        m.put(self.db, "table_ids", {"待处理私信": "tbl-test"})
        src = [
            (
                "rr",
                {
                    "类别": "教程",
                    "启用": True,
                    "关键词及同义词": "教程",
                    "回复文案": "参考资料",
                },
            )
        ]
        with patch.object(tables, "records", return_value=src):
            tables.sync_rules(self.db)
            first = m.setting(self.db, "rules")
            tables.sync_rules(self.db)
            self.assertEqual(first, m.setting(self.db, "rules"))
        m.process(self.db, self.ev | dict(text="新问题"))
        mock = patch.object(tables, "privacy", return_value=[])
        mock.start()
        self.addCleanup(mock.stop)
        m.put(self.db, "acl", "[]")
        m.put(self.db, "private_verified", True)
        with (
            patch.object(tables, "records", return_value=[]),
            patch.object(
                tables, "base", side_effect=RuntimeError("no receipt")
            ) as write,
        ):
            for _ in range(2):
                with self.assertRaises((RuntimeError, ValueError)):
                    tables.flush(self.db)
            self.assertEqual(write.call_count, 1)


if __name__ == "__main__":
    unittest.main()
