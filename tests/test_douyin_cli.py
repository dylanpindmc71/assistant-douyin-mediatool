import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mediatool
from integrations.douyin_cli import adapter as cli


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.db = mediatool.connect(self.home, "example")
        self.addCleanup(self.db.close)
        self.confirm = dict(account="example", identity_checked=True)
        self.status = dict(
            ok=True,
            data=dict(
                open_id="synthetic-id", logged_in=True, token="secret-test-value"
            ),
        )

    def fake(self, path, *args):
        if args == ("auth", "status"):
            return json.dumps(self.status)
        if args == ("--version",):
            return "douyin-open-cli version 1.0.12"
        self.assertEqual(args[-1], "--help")
        return "douyin-open-cli " + " ".join(args[:-1]) + " [flags]"

    def test_no_cli(self):
        with (
            patch.object(cli, "locate", return_value=None),
            patch.object(cli, "invoke") as call,
        ):
            self.assertEqual(
                cli.manage(self.db, "cli-connect", self.confirm)["state"],
                "not_installed",
            )
            call.assert_not_called()
        out = subprocess.check_output(
            [sys.executable, "-B", "mediatool.py", "cli-check"],
            env={**os.environ, "PATH": str(self.home)},
        )
        self.assertEqual(json.loads(out)["state"], "not_installed")

    def test_opt_in_and_disconnect(self):
        with (
            patch.object(cli, "locate", return_value="fake"),
            patch.object(cli, "invoke", side_effect=self.fake) as call,
        ):
            self.assertEqual(cli.manage(self.db, "cli-status")["state"], "disabled")
            for p in (
                {},
                dict(self.confirm, account="other"),
                dict(self.confirm, identity_checked=False),
            ):
                with self.assertRaises(ValueError):
                    cli.manage(self.db, "cli-connect", p)
            call.assert_not_called()
            self.assertEqual(cli.probe("fake")["state"], "available")
            self.assertTrue(
                all(c.args[-1] in ("--help", "--version") for c in call.call_args_list)
            )
            result = cli.manage(self.db, "cli-connect", self.confirm)
            self.assertEqual(result["state"], "connected")
            self.assertIn("video list", result["commands"])
            saved = str(result) + str(
                list(
                    self.db.execute(
                        "SELECT value FROM settings WHERE key=?", (cli.KEY,)
                    ).fetchone()
                )
            )
            for value in ("synthetic-id", "secret-test-value"):
                self.assertNotIn(value, saved)
            self.assertEqual(cli.manage(self.db, "cli-status")["state"], "connected")
            other = mediatool.connect(self.home, "other")
            self.addCleanup(other.close)
            self.assertEqual(cli.manage(other, "cli-status")["state"], "disabled")
            self.status["data"]["open_id"] = "another"
            self.assertEqual(
                cli.manage(self.db, "cli-status")["state"], "account_changed"
            )
            self.assertEqual(
                cli.manage(self.db, "cli-connect", self.confirm)["state"],
                "account_changed",
            )
            call.reset_mock()
            cli.manage(self.db, "cli-disconnect")
            self.assertEqual(cli.manage(self.db, "cli-status")["state"], "disabled")
            call.assert_not_called()

    def test_denials(self):
        for data, state in [
            ({}, "invalid_status"),
            ({"logged_in": False}, "login_required"),
            ({"logged_in": True}, "identity_unavailable"),
            ({"token_expired": True}, "expired"),
        ]:
            with patch.object(
                cli, "invoke", return_value=json.dumps(dict(ok=True, data=data))
            ):
                self.assertEqual(cli.identity("fake"), (state, None))
        with patch.object(cli, "invoke", return_value="not valid"):
            self.assertEqual(cli.identity("fake"), ("invalid_status", None))
        with patch.object(
            cli.subprocess, "run", side_effect=subprocess.TimeoutExpired("fake", 10)
        ):
            self.assertEqual(cli.probe("fake")["state"], "unsupported")
