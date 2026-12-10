"""Exercise the normal CLI with isolated ledgers; no real browser or Feishu requests."""
from importlib.util import find_spec
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

import mediatool as m
from integrations.feishu import user_cli
from modules.group_digest import commands
from modules.group_digest.report import collect_topics

ENTRY = Path(m.__file__).resolve().parent / "mediatool.py"
DAY = "2026-12-09"
TARGET = dict(app_id="cli_demo", open_id="ou_admin", chat_id="oc_self")
HAS_DOCX = find_spec("docx") is not None


class GroupReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cli("configure", dict(profile="fixture", groups=["群甲", "群乙"]))
        self.cli("group-report-config", dict(account="fixture", focus=["交付日期", "实测与依据", "起因", "讨论与分歧"]))
        self.topic = dict(account="fixture", group="群甲", date=DAY, 话题="工具试用", 摘要="测试完成。",
                          证据="仅供核对", 覆盖="14:00 到 16:00，部分覆盖", 选题与关键词="试用")
        self.home = m.folder(self.root, "fixture")

    def cli(self, action, payload=None, day=None, account="fixture", fail=False, options=()):
        args = [sys.executable, "-B", str(ENTRY), "--data-root", str(self.root), "--account", account, action]
        args.extend(options)
        if day:
            args += ["--date", day]
        result = subprocess.run(args, capture_output=True, text=True, input=json.dumps(payload))
        if fail:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_default_summary_only_and_no_historical_fabrication(self):
        self.cli("group", self.topic)
        state = self.cli("group-report-status", day=DAY)
        self.assertFalse(any(state[k] for k in ("word", "send", "admin_bound")))
        result = self.cli("group-report-cycle", day=DAY)
        self.assertNotIn("word", result)
        self.assertTrue(Path(result["dashboard"]["path"]).exists())
        self.assertIn("暂无已归档详细内容", self.cli("group-report-word", day=DAY, fail=True))
        self.assertIn("尚未授权", self.cli("group-report-send", day=DAY, fail=True))

    @unittest.skipUnless(HAS_DOCX, "需要 requirements-group-word.txt")
    def test_word_dashboard_old_rows_and_two_accounts(self):
        self.cli("group", dict(self.topic, 详细内容={"讨论与分歧":"仅 Word 可见的脱敏细节"}))
        self.cli("group", dict(self.topic, 话题="旧归档"))
        self.cli("group-report-config", dict(account="fixture", word=True, send=False))
        result = self.cli("group-report-cycle", day=DAY)
        with ZipFile(result["word"]) as package:
            self.assertIsNone(package.testzip())
            body = "".join(ElementTree.fromstring(package.read("word/document.xml")).itertext())
        for expected in ("仅 Word 可见的脱敏细节", DAY, "部分覆盖", "旧归档", "缺少对应版本", "讨论情况未知"):
            self.assertIn(expected, body)
        self.assertNotIn("仅供核对", body)
        html = Path(result["dashboard"]["path"]).read_text()
        self.assertIn("测试完成。", html)
        self.assertNotIn("仅 Word 可见的脱敏细节", html)
        with sqlite3.connect(self.home/"group_digest.sqlite3") as db:
            self.assertTrue(all("仅 Word 可见" not in body for body, in db.execute("SELECT body FROM outbox")))
        self.cli("configure", dict(profile="other", groups=["群甲"]), account="other")
        self.assertFalse(self.cli("group-report-status", day=DAY, account="other")["word"])
        self.assertIn("暂无已归档详细内容", self.cli("group-report-word", day=DAY, account="other", fail=True))
        self.cli("group", dict(self.topic, 摘要="归档已修改。"))
        self.assertIn("暂无已归档详细内容", self.cli("group-report-word", day=DAY, fail=True))

    def test_scope_is_admin_selected_and_one_off_is_not_persisted(self):
        self.cli("group-report-config", dict(account="fixture", focus=[]))
        self.assertEqual(self.cli("group-report-status")["focus"], [])
        self.assertIn("关注重点", self.cli("group-report-plan", fail=True))
        self.assertIn("关注重点", self.cli("group-report-cycle", fail=True))
        self.assertIn("关注重点", self.cli("group", self.topic, fail=True))
        topic = {k: v for k, v in self.topic.items() if k != "选题与关键词"}
        self.cli("group", dict(topic, focus=["开课日期"], 详细内容={"开课日期":"周五开课"}))
        self.assertEqual(self.cli("group-report-status")["focus"], [])
        self.cli("group-report-config", dict(account="fixture", word=True, groups=["群乙"], focus=["报名人数"]))
        state = self.cli("group-report-status")
        self.assertEqual((state["focus"], state["groups"]), (["报名人数"], ["群乙"]))
        self.assertIn("群未授权", self.cli("group", topic, fail=True))
        self.cli("group-report-config", dict(account="fixture", focus=[" 库存 ", "库存"]))
        self.assertIn("列表", self.cli("group-report-config", dict(account="fixture", groups=[], focus="错误"), fail=True))
        state = self.cli("group-report-status")
        self.assertTrue(state["word"])
        self.assertEqual((state["groups"], state["focus"]), (["群乙"], ["库存"]))
        self.cli("group-report-config", dict(account="fixture", groups=[]))
        self.assertIn("关注的群", self.cli("group-report-plan", fail=True))

    @unittest.skipUnless(HAS_DOCX, "需要 requirements-group-word.txt")
    def test_word_renders_custom_sections_and_cycle_uses_current_focus(self):
        self.cli("group", dict(self.topic, 详细内容={"交付日期":"月底上线"}))
        self.cli("group", dict(self.topic, 话题="报名情况", focus=["报名人数"], 详细内容={"报名人数":"五人报名"}))
        self.cli("group-report-config", dict(account="fixture", focus=["报名人数"], word=True))
        result = self.cli("group-report-cycle", day=DAY)
        with ZipFile(result["word"]) as package:
            body = "".join(ElementTree.fromstring(package.read("word/document.xml")).itertext())
        self.assertIn("报名人数", body)
        self.assertIn("五人报名", body)
        self.assertNotIn("月底上线", body)
        self.cli("group", dict(self.topic, group="群乙", focus=["报名人数"], 详细内容={"报名人数":"另一群数据"}))
        options = ["--focus", "报名人数", "--group", "群甲"]
        result = self.cli("group-report-word", day=DAY, options=options)
        with ZipFile(result["word"]) as package:
            body = "".join(ElementTree.fromstring(package.read("word/document.xml")).itertext())
        self.assertIn("五人报名", body)
        self.assertNotIn("另一群数据", body)
        self.assertIn("未授权群", self.cli("group-report-word", day=DAY, options=["--group", "其他群"], fail=True))

    def test_invalid_detail_is_atomic_and_revoked_group_excluded(self):
        bad = self.cli("group", dict(self.topic, 详细内容={"未知栏目":"覆盖"}), fail=True)
        self.assertIn("详细内容", bad)
        self.cli("group", dict(self.topic, 详细内容={"起因":"合法"}))
        self.cli("configure", dict(profile="fixture", groups=["群乙"]))
        self.assertIn("暂无已归档详细内容", self.cli("group-report-word", day=DAY, fail=True))

    def test_cron_plan_is_scoped_to_one_account_and_directory(self):
        plan = self.cli("group-report-plan")
        self.assertEqual(plan["timezone"], "Asia/Shanghai")
        self.assertIn("--account fixture", plan["prompt"])
        self.assertIn(str(self.root), plan["prompt"])
        self.cli("configure", dict(profile="qa-two", groups=["群乙"]), account="other")
        self.assertIn("关注重点", self.cli("group-report-plan", account="other", fail=True))
        self.cli("group-report-config", dict(account="other", focus=["库存"]), account="other")
        second = self.cli("group-report-plan", account="other")
        self.assertNotEqual(plan["name"], second["name"])
        self.assertIn("--account other", second["prompt"])

    @unittest.skipUnless(HAS_DOCX, "需要 requirements-group-word.txt")
    def test_cycle_sends_real_word_to_mock_chat_once(self):
        from datetime import date
        self.cli("group", dict(self.topic, 详细内容={"起因":"提出一个问题"}))
        settings = m.connect(self.root, "fixture")
        archive = m.group_db(self.home)
        self.addCleanup(settings.close)
        self.addCleanup(archive.close)
        with settings, patch.object(user_cli, "verify_private_chat"):
            commands.configure(settings, self.home, dict(account="fixture", target=TARGET,
                               authorized=True, word=True, send=True))
        def transport(args, directory=None):
            if args[0] == "auth":
                return dict(verified=True, identity="user", brand="feishu", appId=TARGET["app_id"],
                            identities={"user": {"openId": TARGET["open_id"]}})
            self.assertEqual(args[args.index("--chat-id")+1], TARGET["chat_id"])
            document = directory / args[args.index("--file")+1]
            with ZipFile(document) as package:
                self.assertIn("word/document.xml", package.namelist())
            return dict(ok=True, identity="user", data=dict(chat_id="oc_self", message_id="om_ok"))
        with patch.object(user_cli, "cli", side_effect=transport) as cli:
            for expected in ("sent", "already_sent"):
                result = commands.run("group-report-cycle", settings, archive, self.home,
                                      date.fromisoformat(DAY), lambda: {"updated": True})
                self.assertEqual(result["delivery"]["state"], expected)
            self.assertEqual(cli.call_count, 2)
        self.assertEqual(self.cli("group-report-status", day=DAY)["delivery"], "sent")

    def test_binding_and_delivery_retry(self):
        self.cli("group", dict(self.topic, 详细内容={"实测与依据":"脱敏结论"}))
        settings = m.connect(self.root, "fixture")
        archive = m.group_db(self.home)
        self.addCleanup(settings.close)
        self.addCleanup(archive.close)
        options = dict(account="fixture", word=True, send=True, target=TARGET)
        with self.assertRaisesRegex(ValueError, "明确授权"):
            commands.configure(settings, self.home, options)
        with patch.object(user_cli, "verify_private_chat") as verify:
            cfg = commands.configure(settings, self.home, dict(options, authorized=True))
        verify.assert_called_once_with(TARGET, user_cli.cli)
        self.assertTrue(cfg["admin_bound"])
        topics = collect_topics(archive, DAY, ["群甲"], "")
        path = self.root/"fixture.docx"
        calls = []
        def transport(args, directory=None):
            if args[0] == "auth":
                return dict(verified=True, identity="user", brand="feishu", appId=TARGET["app_id"],
                            identities={"user":{"openId":TARGET["open_id"]}})
            self.assertEqual(args[args.index("--file")+1], "./fixture.docx")
            self.assertEqual(args[args.index("--chat-id")+1], TARGET["chat_id"])
            self.assertEqual(directory, path.parent)
            calls.append(args[args.index("--idempotency-key")+1])
            if len(calls) == 1:
                raise RuntimeError("模拟回执丢失")
            return dict(ok=True, identity="user", data=dict(chat_id="oc_self", message_id="om_fixture"))
        def send(target=TARGET, version=commands.fingerprint(topics)):
            return commands.deliver(archive, self.home, DAY, target, version, path)
        with patch.object(user_cli, "cli", side_effect=transport):
            with self.assertRaisesRegex(RuntimeError, "回执丢失"):
                send()
            with self.assertRaisesRegex(ValueError, "上次附件回执"):
                send(version="changed")
            with self.assertRaisesRegex(ValueError, "其他收件"):
                send(dict(TARGET, chat_id="oc_other"))
            with patch.object(commands.time, "time", return_value=10**11):
                with self.assertRaisesRegex(ValueError, "停止自动重发"):
                    send()
            self.assertEqual(send()["state"], "sent")
            self.assertTrue(send(version="changed")["local_updated"])
        self.assertEqual(calls, [calls[0], calls[0]])
