"""Deliver a verified collection once to the explicitly bound private chat."""

import hashlib
import json
from datetime import datetime
from pathlib import Path
import time

from modules.analytics.mobile import build
from .mobile_card import export
from .user_cli import cli, result_data, verify as verify_user


def verify(target):
    verify_user(target, cli)


def receipt_expired(job):
    started = job.get("sending_since")
    return started is not None and time.time() - started > 3300


def deliver(home, state, save):
    job = state["card_pending"]
    target = state["card_target"]
    stamp = job["batch"]
    if job["chat_id"] != target["chat_id"]:
        raise ValueError("待推送批次与当前私聊绑定不符")
    if stamp in state.get("card_unconfirmed", {}):
        raise ValueError("本批私聊消息回执待核对，跳过重发")
    previous = state.get("card_last", {})
    if (
        previous.get("chat_id") == target["chat_id"]
        and previous.get("batch", "") >= stamp
    ):
        state.pop("card_pending")
        save()
        return previous
    if receipt_expired(job):
        raise ValueError("飞书回执待核实，已超过安全重试窗口，请先核对已绑定私聊")
    verify(target)
    if not job.get("package"):
        data = build(home, datetime.fromisoformat(stamp))
        if data["stamps"][:1] != [stamp]:
            raise ValueError("未找到与采集回执对应的作品快照")
        job["package"] = Path(export(home, data)["path"]).name
        save()
    directory = home / "reports" / "feishu-card" / job["package"]
    if directory.name in (".", "..") or directory.parent != home / "reports" / "feishu-card" or directory.is_symlink():
        raise ValueError("卡片包路径不符")
    card = json.loads((directory / "card.json").read_text())
    elements = card["body"]["elements"][0]["columns"][0]["elements"]
    refs = {item["img_key"]: item for item in elements if item["tag"] == "img"}
    for name in ("fans", "rank"):
        item = refs["{{" + name + "_image_key}}"]
        keys = job.setdefault("images", {})
        if name not in keys:
            response = cli(
                [
                    "im",
                    "images",
                    "create",
                    "--as",
                    "user",
                    "--data",
                    '{"image_type":"message"}',
                    "--file",
                    "image=" + name + ".png",
                ],
                directory,
            )
            key = result_data(response)["image_key"]
            if not key.startswith("img_"):
                raise ValueError("飞书图片回执无效")
            keys[name] = key
            save()
        item["img_key"] = keys[name]
    identifier = hashlib.sha256(
        "\n".join([home.name, target["chat_id"], stamp]).encode()
    ).hexdigest()[:48]
    job.setdefault("sending_since", time.time())
    save()
    response = cli(
        [
            "im",
            "+messages-send",
            "--as",
            "user",
            "--chat-id",
            target["chat_id"],
            "--idempotency-key",
            identifier,
            "--msg-type",
            "interactive",
            "--content",
            json.dumps(card, ensure_ascii=False, separators=(",", ":")),
        ]
    )
    receipt = result_data(response)
    if receipt.get("chat_id") != target["chat_id"] or not receipt.get(
        "message_id", ""
    ).startswith("om_"):
        raise ValueError("私聊消息回执待核对")
    state["card_last"] = {k: receipt[k] for k in ("chat_id", "message_id")}
    state["card_last"]["batch"] = stamp
    if job.get("schedule_day"):
        state["card_last"]["schedule_day"] = job["schedule_day"]
    state.pop("card_pending")
    save()
    return state["card_last"]
