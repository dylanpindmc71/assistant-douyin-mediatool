"""Command routing for private rendering and the explicitly enabled Feishu destination."""

import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from integrations.feishu import mobile as cloud
from .tracking import ZONE
from .mobile import build
from .mobile_view import export

ENTRY = Path(__file__).resolve().parents[2] / "mediatool.py"


def invoke(home, action, *options):
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(ENTRY),
            "--account",
            home.name,
            "--data-root",
            str(home.parent.parent),
            action,
            *options,
        ],
        capture_output=True,
        text=True,
        timeout=360,
    )


def cycle(args, home, state, save):
    from integrations.feishu.card_delivery import deliver, receipt_expired

    push = getattr(args, "push_card", False)
    day = datetime.now(ZONE).date().isoformat() if getattr(args, "daily", False) else None
    warning = None
    if push:
        if not state.get("card_target"):
            raise ValueError("未绑定私聊卡片收件人")
        last = state.get("card_last", {})
        chat_id = state["card_target"]["chat_id"]
        if day and last.get("schedule_day") == day and last.get("chat_id") == chat_id:
            return {"card": last, "already_completed": True}
        if day and any(job.get("schedule_day") == day and job["chat_id"] == chat_id
                       for job in state.get("card_unconfirmed", {}).values()):
            raise ValueError("当日定时卡片回执待核实")
        pending_card = state.get("card_pending")
        if pending_card:
            if (day and pending_card.get("schedule_day") == day) or (not args.collect and args.space_id is None):
                return {"card": deliver(home, state, save), "resumed": True}
            if receipt_expired(pending_card):
                # Keep the ambiguous receipt for inspection. Never replay it after the deduplication window.
                state.setdefault("card_unconfirmed", {})[pending_card["batch"]] = state.pop("card_pending")
                save()
            else:
                deliver(home, state, save)
        if not args.collect and args.space_id is None:
            return {"card": "没有待推送批次"}
    if args.collect or args.space_id is not None:
        pending = state.get("capture_space")
        if pending is not None and args.space_id != pending:
            raise ValueError(
                f"作品采集待恢复，核对原空间 {pending} 后使用 --space-id {pending}"
            )
        options = (
            ["--space-id", str(args.space_id)] if args.space_id is not None else []
        )
        receipt = invoke(home, "works", *options)
        if receipt.returncode:
            match = re.search(r"DOUYIN_SPACE (\d+)", receipt.stderr)
            if args.space_id is not None and "原任务空间已关闭" in receipt.stderr:
                state.pop("capture_space", None)
                save()
                raise ValueError("原采集空间已关闭，下一次采集将使用新空间")
            if match:
                state["capture_space"] = int(match.group(1))
                save()
            raise ValueError(
                "作品采集未完成，"
                + ("请检查原空间 " + match.group(1) if match else "请核对本机采集环境")
            )
        if push:
            report = json.loads(receipt.stdout)
            warning = report.get("cleanup_warning")
            if (
                report.get("account") != home.name
                or not report.get("captured_at")
                or type(report.get("works")) is not int
                or report["works"] <= 0
            ):
                raise ValueError("无法确认本次采集批次或账号")
            state["card_pending"] = {
                "batch": report["captured_at"],
                "schedule_day": day,
                "chat_id": state["card_target"]["chat_id"],
            }
        state.pop("capture_space", None)
        save()
    data = build(home)
    mobile = export(home, data)
    desktop = invoke(home, "dashboard", "--days", str(args.days))
    if desktop.returncode:
        raise ValueError("手机页已生成，电脑看板生成失败：" + desktop.stderr[-240:])
    remote = (
        cloud.publish(home, state, save, data)
        if state.get("enabled") and not push
        else {"published": False, "enabled": bool(state.get("enabled"))}
    )
    result = {"mobile": mobile, "desktop": json.loads(desktop.stdout), "feishu": remote}
    if warning:
        result["cleanup_warning"] = warning
    if push:
        result["card"] = deliver(home, state, save)
    return result


def dispatch(args, home):
    if args.action == "mobile-card":
        from integrations.feishu.mobile_card import export as export_card

        return export_card(home, build(home))
    if args.action == "mobile-dashboard":
        return export(home, build(home))
    with cloud.locked(home) as (state, save):
        cmd = args.action
        if cmd == "mobile-status":
            return {
                k: state.get(k) for k in ("last_success", "last_error", "capture_space")
            } | {
                "enabled": bool(state.get("enabled")),
                "pending_creates": len(state.get("pending", [])),
                "card_bound": bool(state.get("card_target")),
                "card_pending_batch": state.get("card_pending", {}).get("batch"),
                "card_unconfirmed_batches": sorted(state.get("card_unconfirmed", {})),
                "card_last_batch": state.get("card_last", {}).get("batch"),
            }
        state["account"] = home.name
        if cmd == "mobile-bind-chat":
            from integrations.feishu.user_cli import verify_private_chat
            payload = json.load(sys.stdin)
            if payload.get("authorized") is not True:
                raise ValueError("请核对专用私聊并明确授权绑定")
            target = {k: payload.get(k) for k in ("app_id", "open_id", "chat_id")}
            for key, prefix in (("app_id", "cli_"), ("open_id", "ou_"), ("chat_id", "oc_")):
                if not isinstance(target[key], str) or not re.fullmatch(prefix + r"[A-Za-z0-9]+", target[key]):
                    raise ValueError("飞书绑定标识无效")
            if state.get("card_target") != target and (state.get("card_pending") or state.get("card_unconfirmed")):
                raise ValueError("请先核对旧收件人的待处理批次")
            verify_private_chat(target)
            state["card_target"] = target
            save()
            return {"card_bound": True}
        if cmd == "mobile-create":
            return cloud.create(home, state, save)
        if cmd == "mobile-bind":
            return cloud.bind(home, state, save, json.load(sys.stdin))
        if cmd == "mobile-disable":
            state["enabled"] = False
            save()
            return {"enabled": False}
        try:
            if cmd == "mobile-sync":
                if not state.get("enabled"):
                    raise ValueError("手机看板飞书同步未启用")
                result = cloud.publish(home, state, save, build(home))
            else:
                result = cycle(args, home, state, save)
        except (
            OSError,
            ValueError,
            RuntimeError,
            KeyError,
            sqlite3.Error,
            subprocess.SubprocessError,
        ) as error:
            # Keep status free of CLI payloads, source text, collaborator IDs and tokens.
            state["last_error"] = {"action": cmd, "kind": type(error).__name__}
            save()
            raise
        state.pop("last_error", None)
        save()
        return result
