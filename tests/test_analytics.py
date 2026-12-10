from contextlib import closing
import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from core.storage import open_db
from modules.analytics import dashboard, works
from modules.analytics import tracking as t


class Analytics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.db = open_db(self.home, "analytics")
        self.addCleanup(self.db.close)
        t.initialize(self.db)
        self.start = dt.datetime(2025, 1, 1, 9)

    def sample(self, index, hour, plays=100, title="同名作品"):
        pub = self.start + dt.timedelta(days=10 * index)
        stamp = str(pub + dt.timedelta(hours=hour))
        v = dict(
            title=title,
            publish_date=str(pub),
            video_id=str(index + 1),
            plays=plays,
            likes=4,
            comments=1,
            shares=2,
            finish_5s_rate=42,
            avg_duration_sec=15,
        )
        t.identify([v])
        self.db.execute(
            f"INSERT INTO video_stats(timestamp,{','.join(v)}) VALUES(?{',?' * len(v)})",
            [stamp, *v.values()],
        )
        t.checkpoint(self.db, v, stamp)
        t.expire(self.db, stamp)
        return v

    def test_identity_ambiguity_and_text_ids(self):
        self.assertIsNone(t.video_id({"作品id": 10**18}))
        self.assertEqual(t.video_id({"作品id": str(10**18)}), str(10**18))
        self.assertEqual(
            t.video_id({"作品链接": "https://www.douyin.com/video/123?test=1"}), "123"
        )
        with self.assertRaises(ValueError):
            t.video_id({"作品id": "1", "视频id": "2"})
        a = dict(title="same", publish_date=str(self.start))
        rows = [a, a.copy(), dict(a, publish_date="2020-01-01")]
        t.identify(rows)
        self.assertEqual(
            [v["identity_source"] for v in rows], ["ambiguous", "ambiguous", "unknown"]
        )
        self.assertTrue(all(r["work_key"] is None for r in rows))

    def test_export_checkpoint_end_to_end(self):
        book = Workbook()
        book.active.append(["作品名称", "发布时间", "播放量", "作品ID", "2s跳出率"])
        book.active.append(["测试作品", self.start, 500, "123", 0.2])
        path = self.home / "test.xlsx"
        book.save(path)
        book.close()
        stamp = str(self.start + dt.timedelta(hours=1))
        self.db.commit()
        for i in range(2):
            if i:
                with self.assertRaises(ValueError):
                    works.ingest_export(
                        path, self.home / "analytics.sqlite3", captured_at=stamp
                    )
            else:
                works.ingest_export(
                    path, self.home / "analytics.sqlite3", fans=54, captured_at=stamp
                )
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM video_tracking").fetchone()[0], 1
        )
        row = t.summary(self.db)["latest"][0]
        self.assertEqual(row["video_id"], "123")
        self.assertIsNone(row["predicted_final_plays"])
        self.assertIsNone(row["engagement_rate"])

    def test_baseline_velocity_and_rename(self):
        v = self.sample(0, 1)
        t.checkpoint(self.db, v, str(self.start + dt.timedelta(hours=1)))
        self.sample(0, 3, 180, "改名")
        row = t.summary(self.db)["latest"][0]
        self.assertEqual(
            (row["plays_per_hour"], row["cumulative_growth"], row["title"]),
            (40, 80, "改名"),
        )
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM video_tracking").fetchone()[0], 2
        )
        self.sample(0, 24, 500)
        self.sample(0, 25, 550)
        self.assertEqual(t.summary(self.db)["latest"][0]["tracking_active"], 0)
        self.assertEqual(t.summary(self.db)["latest"][0]["plays"], 500)
        self.sample(0, 192, 800)
        self.assertIsNone(t.summary(self.db)["latest"][0]["actual_7d"])

    def test_no_future_leak_and_robust_median(self):
        for i in range(4):
            self.sample(i, 1)
            self.sample(i, 168, 10000 if i == 1 else 300)
        before = str(self.start + dt.timedelta(days=18))
        self.assertIsNone(t.forecast(self.db, "new", before, 1, 100, (42, 7, 15))[0])
        result = t.summary(self.db)
        self.assertEqual(result["latest"][0]["predicted_final_plays"], 300)
        self.assertEqual(result["evaluated_points"], 1)
        self.assertEqual(result["mape"], 0)
        self.assertEqual(t.modifier(None, [1, 2, 3], [0.5, 0.8, 1, 1.2, 1.5]), 1)

    def test_backtest_and_calibration(self):
        for i in range(7):
            self.sample(i, 3)
            self.sample(i, 169, 200 if i < 3 else 300)
        row = t.summary(self.db)["latest"][0]
        self.assertAlmostEqual(row["calibration"], 1.25)
        saved = self.db.total_changes
        history = t.backtest(self.db)
        self.assertEqual(self.db.total_changes, saved)
        self.assertEqual(history["evaluated_works"], 4)
        self.assertEqual(history["periods"][0]["period"], "2–6h")
        self.assertAlmostEqual(history["mape"], t.summary(self.db)["mape"])

    def test_fan_deltas(self):
        for i, (amount, expected) in enumerate(
            [(100, None), (110, 10), (103, -7), (115, 5)]
        ):
            stamp = str(self.start + dt.timedelta(hours=i * 12))
            self.assertEqual(
                t.record_fans(self.db, amount, stamp, "verified")["today_new_fans"],
                expected,
            )
        for value in ("1万", False, -1):
            with self.assertRaises(ValueError):
                t.record_fans(self.db, value, "2025-04-01 11:00:00", "verified")

    def test_desktop_group_summary_projection(self):
        import mediatool
        from modules.group_digest.summary import dashboard_rows

        home = mediatool.folder(self.home, "sample")
        with closing(mediatool.connect(self.home, "sample")) as db, db:
            mediatool.put(db, "groups", ["授权群"])
        with closing(mediatool.open_db(home, "group_digest")) as db, db:
            db.execute("CREATE TABLE outbox(id TEXT PRIMARY KEY, tab TEXT, body TEXT, state TEXT)")
            for group in ("授权群", "其他群"):
                mediatool.enqueue(db, group, "群聊摘要", {
                    "日期":"2026-12-09", "群":group, "话题":"讨论重点", "摘要":"第一项已确认。第二项仍在讨论。\n第一项已确认。",
                    "覆盖":"部分", "证据":"私有消息原文"
                })
        self.assertEqual(dashboard_rows(home), [{
            "日期":"2026-12-09", "群":"授权群", "话题":"讨论重点", "要点":["第一项已确认。", "第二项仍在讨论。"]
        }])

    def test_offline_report_and_untrusted_text(self):
        self.sample(1, 1, title="</script><script>alert(1)</script>")
        path = Path(dashboard.export(self.db, self.home)["path"])
        text = path.read_text()
        self.assertNotIn("<script>alert(1)", text)
        self.assertIn("connect-src 'none'", text)
        self.assertNotIn("<script src=", text)
        self.assertIn("Apache ECharts", text)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertTrue(
            all(x in text for x in ("账号总览", "播放预测", "对标分析", "作品分析"))
        )

    def test_cli_ledger_isolation(self):
        def run(action, p=None, ok=True):
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "mediatool.py",
                    "--account",
                    "sample",
                    "--data-root",
                    str(self.home),
                    action,
                ],
                input=json.dumps(p),
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            if ok:
                return json.loads(result.stdout)

        run("configure", {"profile": "test", "groups": []})
        run("fans", dict(account="wrong", identity_checked=True, total_fans=10), False)
        run("fans", dict(account="sample", identity_checked=True, total_fans=10))
        self.assertEqual(run("tracking")["latest"], [])
        self.assertEqual(run("backtest")["snapshots"], 0)
        self.assertTrue(Path(run("dashboard")["path"]).is_file())
        self.assertEqual(
            len(list((self.home / "douyin-clean-v1/sample").glob("*.sqlite3"))), 4
        )
