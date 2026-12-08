"""Opt-in connection only. Credentials and requests stay in the official client."""

import hashlib
import hmac
import json
import re
import shutil
import subprocess
from pathlib import Path

from core.storage import put, setting

KEY = "douyin_cli_binding"
CLIENT = "douyin-open-cli"
READS = ("video list", "video text", "video parse", "user favorites")


def invoke(executable, *args):
    try:
        result = subprocess.run(
            [executable, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def probe(executable):
    if not executable:
        return {"state": "not_installed"}
    help_text = invoke(executable, "--help") or ""
    version = invoke(executable, "--version") or ""
    match = re.search(r"\b(\d+\.\d+\.\d+)\b", version)
    if CLIENT not in help_text or not match:
        return {"state": "unsupported"}
    commands = []
    for cmd in ("auth status", *READS):
        usage = invoke(executable, *cmd.split(), "--help") or ""
        if f"{CLIENT} {cmd} " in usage:
            commands.append(cmd)
    return {
        "state": "available" if "auth status" in commands else "unsupported",
        "version": match[1],
        "commands": [cmd for cmd in commands if cmd in READS],
    }


def locate():
    path = shutil.which(CLIENT)
    return str(Path(path).resolve()) if path else None


def identity(executable):
    # Never return the original response, error body, token or OpenID.
    try:
        result = json.loads(invoke(executable, "auth", "status") or "{}")
    except ValueError:
        return "invalid_status", None
    if not isinstance(result, dict) or result.get("ok") is not True:
        return "invalid_status", None
    data = result.get("data")
    if not isinstance(data, dict):
        return "invalid_status", None
    if data.get("token_expired") is True:
        return "expired", None
    if data.get("logged_in") is not True:
        return "login_required" if data.get(
            "logged_in"
        ) is False else "invalid_status", None
    uid = data.get("open_id")
    if not isinstance(uid, str) or not uid.strip():
        return "identity_unavailable", None
    return "authenticated", uid


def manage(db, action, payload=None):
    if action == "cli-disconnect":
        db.execute("DELETE FROM settings WHERE key=?", (KEY,))
        return {"state": "disabled"}
    row = db.execute("SELECT value FROM settings WHERE key=?", (KEY,)).fetchone()
    bound = json.loads(row[0]) if row else None
    if not bound and action == "cli-status":
        return {"state": "disabled"}
    if action not in ("cli-connect", "cli-status"):
        raise ValueError("不支持的 CLI 操作")
    if action == "cli-connect" and (
        not isinstance(payload, dict)
        or payload.get("account") != setting(db, "account")
        or payload.get("identity_checked") is not True
    ):
        raise ValueError("需核对 CLI 所属账号与当前运营账号一致")
    executable = locate()
    info = probe(executable)
    if info["state"] != "available":
        return info
    state, uid = identity(executable)
    if not uid:
        return dict(info, state=state)
    signature = hmac.new(
        bytes.fromhex(setting(db, "salt")), uid.encode(), hashlib.sha256
    ).hexdigest()
    if bound and not hmac.compare_digest(bound, signature):
        return dict(info, state="account_changed")
    if action == "cli-connect":
        put(db, KEY, signature)
    return dict(info, state="connected")
