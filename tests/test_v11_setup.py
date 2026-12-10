"""Portable installation and opt-in boundaries. All destinations are fixtures."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import mediatool
from integrations.feishu import mobile, user_cli
from modules.analytics import mobile_commands
from modules.engagement import engagement


class Setup(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = mediatool.folder(self.root, "example")
        self.db = mediatool.connect(self.root, "example")
        self.addCleanup(self.db.close)
        engagement.schema(self.db)
        self.target = dict(app_id="cli_app", open_id="ou_user", chat_id="oc_chat")
        self.policy = dict(account="example", authorized=True, default_reply="示例",
                           authorization="fixture", platform_allowed=True,
                           platform_evidence="fixture", until=time.time()+300)

    def test_failed_review_setup_does_not_enable_sending(self):
        for change in ({"platform_allowed": False}, {"until": 0}, {"account": "other"},
                       {"target": self.target}, {"target": self.target, "publish_originals": True}):
            with self.assertRaises(ValueError), self.db:
                engagement.run(self.db, "review-config", dict(self.policy, **change))
            self.assertEqual(mediatool.setting(self.db, "mode"), "shadow")
            self.assertFalse(mediatool.setting(self.db, "scheduled_policy"))

    def test_p2p_binding_requires_visible_chat(self):
        auth = dict(verified=True, brand="feishu", identity="user", appId="cli_app",
                    identities={"user": {"openId": "ou_user"}})
        def page(chats, more=False):
            return dict(ok=True, identity="user", data=dict(chats=chats, has_more=more, page_token="next"))
        def check(replies):
            args = []
            def run(cmd):
                args.append(cmd)
                return replies.pop(0)
            user_cli.verify_private_chat(self.target, run)
            return args
        chat = dict(chat_id="oc_chat", chat_mode="p2p")
        self.assertIn("--page-token", check([auth, page([], True), page([chat])])[-1])
        with self.assertRaises(ValueError):
            check([auth, page([dict(chat, chat_mode="group")])])

    def test_failed_rebind_keeps_destination(self):
        with mobile.locked(self.home) as (state, save):
            state.update(account="example", card_target=self.target, card_pending={"batch":"fixture"})
            save()
        args = type("Args", (), {"action": "mobile-bind-chat"})()
        replacement = dict(self.target, chat_id="oc_other", authorized=True)
        with patch("sys.stdin", io.StringIO(json.dumps(replacement))), self.assertRaises(ValueError):
            mobile_commands.dispatch(args, self.home)
        with mobile.locked(self.home) as (state, _):
            self.assertEqual(state["card_target"], self.target)
