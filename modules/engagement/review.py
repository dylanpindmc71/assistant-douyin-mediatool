"""Account-scoped decisions. SQLite owns the source, draft revision and send ticket."""

import json
import re
import time
from datetime import datetime

import mediatool as m


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS review_items(
        number INTEGER PRIMARY KEY, source TEXT UNIQUE NOT NULL, route TEXT NOT NULL,
        answer TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 0,
        local TEXT NOT NULL DEFAULT '', local_version INTEGER NOT NULL DEFAULT 0, phone TEXT NOT NULL DEFAULT '',
        decision TEXT NOT NULL DEFAULT '', confirmed INTEGER NOT NULL DEFAULT 0,
        remote_input TEXT NOT NULL DEFAULT '', record_id TEXT NOT NULL DEFAULT '',
        create_pending INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS review_notices(
        issue TEXT PRIMARY KEY, number INTEGER NOT NULL, batch TEXT, started REAL, receipt TEXT)""")
    db.execute("INSERT OR IGNORE INTO settings VALUES('review_config','{}')")


def get(db, number):
    row = db.execute("SELECT * FROM review_items WHERE number=?", (number,)).fetchone()
    if row is None:
        raise ValueError("找不到这个账号的待办编号")
    return row


def note(db, row, reason):
    db.execute(
        "INSERT OR IGNORE INTO review_notices(issue,number) VALUES(?,?)",
        (f"{row['number']}/{reason}", row["number"]),
    )


def choose(db, source, p, cfg):
    """The inspector interprets the complete message in the context of its work."""
    policy = m.setting(db, "scheduled_policy")
    if p.get("assessment") not in ("routine", "special", "skip"):
        raise ValueError("需结合完整留言与作品语境标注 routine、special 或 skip")
    stamp = datetime.fromisoformat(p["source_time"]).timestamp()
    if (
        stamp < max(cfg["since"], policy["since"])
        or p.get("test")
        or p["target_id"].startswith("manual:")
    ):
        route, answer = "skip", ""
    elif p["assessment"] == "special":
        route, answer = "manual", ""
        # A rule must be both selected for this intent and anchored in the message.
        rule_id = p.get("matched_rule")
        for r in m.setting(db, "rules"):
            if r["id"] != rule_id or not r["enabled"] or r["since"] > stamp:
                continue
            words = [
                m.norm(w)
                for w in re.split(r"[,，、;；|\n]", r["keywords"])
                if w.strip()
            ]
            if any(w in m.norm(p["original_text"]) for w in words):
                route, answer = "template", r["reply"]
    elif p["assessment"] == "routine":
        route, answer = "default", policy["text"]
    else:
        route, answer = "skip", ""
    cur = db.execute(
        "INSERT INTO review_items(source,route,answer) VALUES(?,?,?)",
        (source, route, answer),
    )
    row = get(db, cur.lastrowid)
    if route == "manual":
        note(db, row, "new")
    return row


def ticket_state(db, source):
    row = db.execute(
        """SELECT r.state FROM interactions i JOIN single_replies r
                        ON r.ticket=i.ticket WHERE i.id=?""",
        (source,),
    ).fetchone()
    return row[0] if row else ""


def status(db, row):
    state = ticket_state(db, row["source"])
    if state:
        return {
            "reserved": "已预留",
            "sending": "发送中或待核实",
            "uncertain": "待核实",
            "visible": "已回复",
            "delivered": "已送达",
            "cancelled": "已取消",
        }.get(state, state)
    if (
        row["local"]
        and row["phone"]
        and row["local"] != row["phone"]
        and not row["decision"]
    ):
        return "两版待选择"
    return "已确认" if row["confirmed"] else "待回复"


def edit(db, row, side, text, confirm=False, pick="", expected=None):
    if row["route"] != "manual" or ticket_state(db, row["source"]):
        raise ValueError("该来源已进入发送流程或无需人工处理")
    if (
        expected is not None
        and expected != row["version"]
        and not (
            side == "local"
            and not pick
            and isinstance(expected, int)
            and row["local_version"] <= expected < row["version"]
            and text != row["local"]
        )
    ):
        raise ValueError("版本已变化，请重新查看两端文案")
    if (
        not isinstance(text, str)
        or not isinstance(confirm, bool)
        or pick not in ("", "local", "phone")
    ):
        raise ValueError("草稿或确认参数无效")
    text = text.strip()
    drafts = {k: row[k] for k in ("local", "phone")}
    changed = drafts[side] != text
    drafts[side] = text
    conflict = all(drafts.values()) and drafts["local"] != drafts["phone"]
    decision = pick or (row["decision"] if not changed else "")
    if decision and not drafts[decision]:
        raise ValueError("选中的版本为空")
    answer = (
        drafts[decision]
        if decision
        else ("" if conflict else drafts["local"] or drafts["phone"])
    )
    agreed = bool(
        answer and (confirm or (row["confirmed"] and row["answer"] == answer))
    )
    if not changed and not confirm and not pick:
        return row
    if (drafts["local"], drafts["phone"], answer, decision, agreed) != (
        row["local"],
        row["phone"],
        row["answer"],
        row["decision"],
        bool(row["confirmed"]),
    ):
        db.execute(
            """UPDATE review_items SET local=?,phone=?,answer=?,decision=?,confirmed=?,local_version=?,
                      version=version+1 WHERE number=?""",
            (
                drafts["local"],
                drafts["phone"],
                answer,
                decision,
                agreed,
                row["version"] + 1 if side == "local" else row["local_version"],
                row["number"],
            ),
        )
    row = get(db, row["number"])
    if status(db, row) == "两版待选择":
        note(db, row, "conflict-" + str(row["version"]))
    return row


def view(db, row):
    p = json.loads(
        db.execute(
            "SELECT body FROM interactions WHERE id=?", (row["source"],)
        ).fetchone()[0]
    )
    return dict(
        number=row["number"],
        version=row["version"],
        id=row["source"],
        channel=p["channel"],
        original=p["original_text"],
        local=row["local"],
        phone=row["phone"],
        reply=row["answer"],
        status=status(db, row),
    )


def activation(db, payload):
    policy = m.setting(db, "scheduled_policy")
    if payload.get("account") == m.setting(db, "account") and payload.get("authorized") is True and "default_reply" in payload:
        if (m.setting(db, "mode") != "shadow" or payload.get("platform_allowed") is not True
            or not all(isinstance(payload.get(k), str) and payload[k].strip()
                       for k in ("default_reply", "platform_evidence", "authorization"))
            or type(payload.get("until")) not in (int, float)
            or not time.time() < payload["until"] < float("inf")):
            raise ValueError("请先暂停旧许可，填写平台许可依据、默认文案、授权范围和未来到期时间")
        policy = dict(scope="review", account=payload["account"], text=payload["default_reply"],
                      authorization=payload["authorization"], platform_evidence=payload["platform_evidence"],
                      since=time.time(), until=payload["until"], enabled=True)
    return policy


def configured(db, payload, policy):
    if (
        policy.get("scope") != "review"
        or payload.get("account") != m.setting(db, "account")
        or payload.get("authorized") is not True
        or not policy.get("enabled")
        or (m.setting(db, "mode") != "scheduled" and "default_reply" not in payload)
    ):
        raise ValueError("请先确认本账号的定时回复授权及默认文案")
    cfg = m.setting(db, "review_config")
    target = payload.get("target")
    if target is not None:
        if payload.get("publish_originals") is not True:
            raise ValueError("私有审核表会同步待办原文，请明确 publish_originals=true")
        for key, prefix in (("app_id", "cli_"), ("open_id", "ou_"), ("chat_id", "oc_")):
            if not isinstance(target.get(key), str) or not re.fullmatch(
                prefix + r"[a-zA-Z0-9]+", target[key]
            ):
                raise ValueError("无效的管理员飞书绑定")
    requested = dict(target=target, base=m.setting(db, "base") if target else "")
    if target and not requested["base"]:
        raise ValueError("请先绑定账号的私有飞书 Base")
    if cfg and not cfg.get("target") and target:
        if (
            db.execute(
                "SELECT 1 FROM review_items WHERE route='manual' LIMIT 1"
            ).fetchone()
            and payload.get("include_existing") is not True
        ):
            raise ValueError("切换到飞书会同步现有待办，需明确 include_existing=true")
        return dict(cfg, **requested)
    if cfg and any(cfg.get(k) != v for k, v in requested.items()):
        raise ValueError("已有不同绑定，请先核对账号与未结待办")
    return cfg or dict(**requested, since=time.time())


def list_items(db):
    rows = db.execute(
        "SELECT * FROM review_items WHERE route='manual' ORDER BY number"
    ).fetchall()
    return [
        view(db, r) for r in rows if status(db, r) not in ("已回复", "已送达", "已取消")
    ]


ACTIONS = (
    "review-config",
    "review-list",
    "review-edit",
    "review-sync",
    "review-rules",
    "review-rule-edit",
    "review-template",
    "review-source",
)


def command(db, action, p):
    from integrations.feishu import review_queue as cloud
    from integrations.feishu.tables import sync_rules

    cfg = m.setting(db, "review_config")
    if action == "review-config":
        policy = activation(db, p)
        cfg = configured(db, p, policy)
        if cfg.get("target"):
            from integrations.feishu.user_cli import verify_private_chat
            verify_private_chat(cfg["target"])
            cfg = cloud.provision(db, cfg)
        if "default_reply" in p:
            m.put(db, "scheduled_policy", policy)
            m.put(db, "mode", "scheduled")
        m.put(db, "review_config", cfg)
        return {
            "enabled": True,
            "notifications": "local+feishu" if cfg.get("target") else "local",
            "default_reply": m.setting(db, "scheduled_policy")["text"],
        }
    if not cfg:
        raise ValueError("本账号尚未配置留言待办")
    if action == "review-rule-edit":
        return cloud.write_rule(db, cfg, p)
    if action == "review-rules":
        if cfg.get("target"):
            cloud.access(db, cfg)
            sync_rules(db)
        return {"rules": m.setting(db, "rules")}
    if action == "review-sync":
        cloud.sync(db, cfg)
    if action in ("review-list", "review-sync"):
        ambiguous = [
            r[0]
            for r in db.execute(
                "SELECT DISTINCT number FROM review_notices WHERE receipt='待核实'"
            )
        ]
        return {"items": list_items(db), "notification_receipts_to_check": ambiguous}
    row = get(db, p["number"])
    if action == "review-source":
        source = json.loads(
            db.execute(
                "SELECT body FROM interactions WHERE id=?", (row["source"],)
            ).fetchone()[0]
        )
        return {
            k: source[k]
            for k in (
                "account",
                "profile",
                "peer_id",
                "channel",
                "target_id",
                "video_id",
                "source_time",
            )
            if k in source
        }
    if type(p.get("version")) is not int or (
        action == "review-template" and p["version"] != row["version"]
    ):
        raise ValueError("请读取当前待办版本后再提交")
    if action == "review-template":
        return cloud.save_template(db, cfg, row, p["keywords"])
    row = edit(
        db,
        row,
        "local",
        p["text"],
        p.get("confirm", False),
        p.get("pick", ""),
        p["version"],
    )
    return view(db, row)
