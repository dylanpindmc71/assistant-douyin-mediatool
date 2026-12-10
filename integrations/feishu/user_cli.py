"""User identity and receipts for a private Feishu destination."""

import json
import subprocess


def cli(args, directory=None):
    try:
        result = subprocess.run(
            ["lark-cli", *args], cwd=directory, capture_output=True, text=True, timeout=60
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("飞书命令超时：" + " ".join(args[:2])) from None
    if result.returncode:
        # Do not include CLI payloads, card contents or keychain details in status.
        raise RuntimeError("飞书命令失败：" + " ".join(args[:2]))
    return json.loads(result.stdout)


def verify(target, run=cli):
    auth = run(["auth", "status", "--json", "--verify"])
    who = auth.get("identities", {}).get("user", {})
    if not (
        auth.get("verified") is True
        and auth.get("identity") == "user"
        and auth.get("brand") == "feishu"
        and auth.get("appId") == target["app_id"]
        and who.get("openId") == target["open_id"]
    ):
        raise ValueError("飞书应用或已绑定管理员的登录身份不符")


def result_data(result):
    if result.get("ok") is not True or result.get("identity") != "user":
        raise ValueError("飞书用户身份回执无效")
    return result["data"]


def verify_private_chat(target, run=cli):
    """Bind only a visible person-to-person chat under the verified identity."""
    verify(target, run)
    args = ["im", "+chat-list", "--as", "user", "--types", "p2p", "--page-size", "100"]
    seen = set()
    page = []
    while True:
        data = result_data(run(args + page))
        for chat in data["chats"]:
            if chat["chat_id"] == target["chat_id"] and chat.get("chat_mode") == "p2p":
                return
        token = data.get("page_token")
        if not data.get("has_more") or not token or token in seen:
            raise ValueError("登录用户的可见私聊中没有找到指定聊天")
        seen.add(token)
        page = ["--page-token", token]
