import io
import json
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from modules.analytics import works


class EgoExportTests(unittest.TestCase):
    def test_reads_successful_ego_receipts_written_to_stderr(self):
        result = subprocess.CompletedProcess(
            ["ego-browser"], 0, "", 'DOUYIN_SPACE 55\nDOUYIN_EXPORT {"account":"alice"}\n',
        )

        self.assertEqual(works.read_receipt(result), (55, {"account": "alice"}))

    def test_ingests_download_into_the_requested_database(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            export = folder / "作品列表.xlsx"
            database = folder / "alice.sqlite3"
            book = Workbook()
            book.active.append(["作品名称", "发布时间", "播放量", "点赞量", "评论量"])
            book.active.append(["测试作品", "2026-11-30", 42, 3, 2])
            book.save(export)
            book.close()

            result = works.ingest_export(export, database)

            self.assertEqual(result, {"works": 1, "plays": 42, "likes": 3, "comments": 2})
            with sqlite3.connect(database) as connection:
                rows = connection.execute("SELECT title, plays FROM video_stats").fetchall()
            self.assertEqual(rows, [("测试作品", 42)])

    def test_legacy_snapshot_and_distinct_rates(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder)/'alice.sqlite3'
            xlsx = Path(folder)/'作品列表.xlsx'
            with sqlite3.connect(db) as con:
                con.execute('CREATE TABLE video_stats(timestamp DATETIME, title TEXT, ctr REAL)')
                con.execute("INSERT INTO video_stats VALUES('old','old',33)")
            book = Workbook()
            book.active.append(['播放量','5s完播率','作品名称','发布时间','完播率','平均播放时长','封面点击率','2s跳出率'])
            book.active.append([50,0.4,'新作品','2026-12-08','0.2%',1.75,1,'-'])
            book.save(xlsx)
            works.ingest_export(xlsx, db)
            with sqlite3.connect(db) as con:
                self.assertEqual(con.execute('select title,ctr,finish_5s_rate,finish_rate,avg_duration_sec,cover_ctr,bounce_2s_rate from video_stats order by rowid').fetchall(),
                                 [('old',33,None,None,None,None,None),('新作品',40,40,0.2,1.75,100,None)])

    def test_committed_capture_survives_browser_cleanup_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            def browser(script):
                if "await task.finish" in script:
                    raise subprocess.TimeoutExpired("ego-browser", 120)
                export = next((root / "exports").iterdir()) / "作品列表.xlsx"
                book = Workbook()
                book.active.append(["作品名称", "发布时间", "播放量"])
                book.active.append(["作品", "2026-12-09", 10])
                book.save(export)
                book.close()
                receipt = json.dumps(dict(account="fixture", path=str(export), fans=11))
                return subprocess.CompletedProcess([], 0, "DOUYIN_SPACE 42\nDOUYIN_EXPORT " + receipt, "")
            output = io.StringIO()
            with patch.object(works, "ego_browser", side_effect=browser), redirect_stdout(output), redirect_stderr(io.StringIO()):
                self.assertEqual(works.run("fixture", "fixture", root), 0)
            result = json.loads(output.getvalue())
            self.assertIn("42", result["cleanup_warning"])
            with sqlite3.connect(root / "analytics.sqlite3") as db:
                self.assertEqual(db.execute("SELECT timestamp FROM video_stats").fetchall(), [(result["captured_at"],)])

    def test_invalid_export_does_not_create_database(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder)/'alice.sqlite3'
            xlsx = Path(folder)/'作品列表.xlsx'
            book = Workbook()
            book.active.append(['名称','时间'])
            book.save(xlsx)
            with self.assertRaises(ValueError):
                works.ingest_export(xlsx, db)
            self.assertFalse(db.exists())
