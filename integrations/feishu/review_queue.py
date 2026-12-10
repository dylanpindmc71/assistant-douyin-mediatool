"""Private Base review inbox. Operator input and publisher-owned columns are separate."""

import hashlib
import json
import time

import mediatool as m
from modules.engagement import review
from . import tables
from .user_cli import cli, result_data, verify
from .tables import inventory

NAME = "留言待回复"
FIELDS = {
    name: "text"
    for name in (
        "编号",
        "原内容",
        "渠道",
        "本次回复",
        "本机草稿",
        "处理状态",
        "版本",
        "冲突选择",
        "模板关键词",
        "业务键",
    )
}
FIELDS["确认发送"] = "checkbox"
FIELDS["存为模板"] = "checkbox"


def access(db, cfg):
    if cfg["base"] != m.setting(db, "base") or not m.setting(db, "private_verified"):
        raise ValueError("待办 Base 与已核验账号绑定不一致")
    verify(cfg["target"])
    if m.dump(tables.privacy(db)) != m.setting(db, "acl"):
        raise ValueError("待办 Base 的协作者或分享范围已变化")


def check_fields(token, tid):
    fields = {
        f["name"]: f["type"] for f in inventory("field-list", token, "--table-id", tid)
    }
    if any(fields.get(k) != v for k, v in FIELDS.items()):
        raise ValueError("待回复表字段缺失或类型不一致")


def provision(db, cfg):
    access(db, cfg)
    token = cfg["base"]

    def lookup():
        found = [
            r["id"] if "id" in r else r["table_id"]
            for r in inventory("table-list", token)
            if r["name"] == NAME
        ]
        if len(found) > 1:
            raise ValueError("同名待回复表超过一张")
        return found[0] if found else None

    tid = lookup()
    if not tid:
        if (
            cfg.get("table_id")
            or db.execute(
                "SELECT 1 FROM settings WHERE key='review_table_creating'"
            ).fetchone()
        ):
            raise ValueError("上次建表结果待核对")
        m.put(db, "review_table_creating", True)
        db.commit()
        tables.base(
            "table-create",
            "--base-token",
            token,
            "--name",
            NAME,
            "--fields",
            m.dump([dict(name=k, type=v) for k, v in FIELDS.items()]),
        )
        tid = lookup()
    if not tid or cfg.get("table_id", tid) != tid:
        raise ValueError("待回复表绑定不匹配")
    check_fields(token, tid)
    db.execute("DELETE FROM settings WHERE key='review_table_creating'")
    return dict(cfg, table_id=tid)


def import_input(db, row, fields):
    phone = tables.plain(fields.get("本次回复"))
    checked = fields.get("确认发送") is True
    pick = tables.plain(fields.get("冲突选择"))
    value = m.dump([phone, checked, pick])
    if value == row["remote_input"] or review.ticket_state(db, row["source"]):
        return row
    old_phone, old_checked, old_pick = json.loads(
        row["remote_input"] or '["",false,""]'
    )
    # A conflict choice must name the exact displayed revision, e.g. "3 手机".
    options = {f"{row['version']} 本地": "local", f"{row['version']} 手机": "phone"}
    selection = options.get(pick, "") if pick != old_pick else ""
    fresh_check = checked and (not old_checked or bool(selection))
    if phone != old_phone and old_checked:
        fresh_check = False
    row = review.edit(db, row, "phone", phone, fresh_check, selection)
    if old_checked and not checked:
        db.execute(
            "UPDATE review_items SET confirmed=0 WHERE number=?", (row["number"],)
        )
    db.execute(
        "UPDATE review_items SET remote_input=? WHERE number=?", (value, row["number"])
    )
    return review.get(db, row["number"])


def sync_row(db, cfg, row, remote):
    token, tid = cfg["base"], cfg["table_id"]
    rid, fields = remote.get(row["source"], ("", {}))
    if row["record_id"] and rid != row["record_id"]:
        raise ValueError(f"待办 {row['number']} 的云端记录缺失或已更换")
    if not rid and row["create_pending"]:
        raise ValueError(f"待办 {row['number']} 创建回执待核对")
    if rid:
        row = import_input(db, row, fields)
    item = review.view(db, row)
    output = {
        "编号": str(row["number"]),
        "业务键": row["source"],
        "原内容": item["original"],
        "渠道": "私信" if item["channel"] == "dm" else "评论",
        "本机草稿": row["local"],
        "处理状态": item["status"],
        "版本": str(row["version"]),
    }
    if not rid or any(tables.plain(fields.get(k)) != v for k, v in output.items()):
        if not rid:
            db.execute(
                "UPDATE review_items SET create_pending=1 WHERE number=?",
                (row["number"],),
            )
            db.commit()
        args = ["--record-id", rid] if rid else []
        result = tables.base(
            "record-upsert",
            "--base-token",
            token,
            "--table-id",
            tid,
            *args,
            "--json",
            m.dump(output),
        )
        record = result.get("record") or {}
        actual = result.get("record_id") or record.get("record_id") or record.get("id")
        if result.get("ignored_fields") or not actual or (rid and actual != rid):
            raise ValueError("待办写入回执待核对")
        rid = actual
    db.execute(
        "UPDATE review_items SET record_id=?,create_pending=0 WHERE number=?",
        (rid, row["number"]),
    )
    db.commit()
    if fields.get("存为模板") is True and item["status"] in ("已回复", "已送达"):
        save_template(db, cfg, row, tables.plain(fields.get("模板关键词")))


def save_template(db, cfg, row, keywords):
    if (
        not isinstance(keywords, str)
        or not keywords.strip()
        or not row["answer"]
        or not row["confirmed"]
    ):
        raise ValueError("存为模板需要已确认的文案和关键词")
    keywords = keywords.strip()
    kind = f"待办 {row['number']} 模板"
    key = "review_template_" + str(row["number"])
    found = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if found and json.loads(found[0]) == "saved":
        return {"saved": True, "kind": kind}
    write_rule(
        db,
        cfg,
        dict(
            kind=kind,
            reply=row["answer"],
            keywords=keywords,
            enabled=True,
            previous=None,
        ),
    )
    m.put(db, key, "saved")
    return {"saved": True, "kind": kind}


def write_rule(db, cfg, p):
    fields = ("kind", "keywords", "reply", "enabled")
    if (
        any(not isinstance(p.get(k), str) or not p[k].strip() for k in fields[:3])
        or type(p.get("enabled")) is not bool
        or "previous" not in p
    ):
        raise ValueError("需要类别、关键词、文案、启用状态和旧版本")
    desired = {k: p[k].strip() if isinstance(p[k], str) else p[k] for k in fields}
    if cfg.get("target"):
        access(db, cfg)
        tables.sync_rules(db)
    rules = m.setting(db, "rules")
    matches = [r for r in rules if r["kind"] == desired["kind"]]
    if len(matches) > 1:
        raise ValueError("同类别存在多条规则，请先核对")
    old = matches[0] if matches else None
    prior = {k: old[k] for k in fields} if old else None
    marker = (
        "review_rule_create_" + hashlib.sha256(desired["kind"].encode()).hexdigest()
    )
    if prior != desired:
        if prior != p["previous"]:
            raise ValueError("回复规则已被修改，请重新核对后保存")
        if cfg.get("target"):
            tid = m.setting(db, "table_ids")["回复规则"]
            args = ["--record-id", old["id"]] if old else []
            if not old:
                if db.execute(
                    "SELECT 1 FROM settings WHERE key=?", (marker,)
                ).fetchone():
                    raise ValueError("创建模板的回执待核实")
                m.put(db, marker, True)
                db.commit()
            value = dict(
                zip(
                    ("类别", "关键词及同义词", "回复文案", "启用"),
                    [desired[k] for k in fields],
                )
            )
            tables.base(
                "record-upsert",
                "--base-token",
                cfg["base"],
                "--table-id",
                tid,
                *args,
                "--json",
                m.dump(value),
            )
            tables.sync_rules(db)
            if not any(
                all(r[k] == desired[k] for k in fields) for r in m.setting(db, "rules")
            ):
                raise ValueError("回复规则写入后回读不一致")
        else:
            if old:
                rules.remove(old)
            rules.append(
                dict(desired, id=old["id"] if old else marker, since=time.time())
            )
            m.put(db, "rules", rules)
    db.execute("DELETE FROM settings WHERE key=?", (marker,))
    return {"saved": True, "kind": desired["kind"]}


def notifications(db, cfg):
    rows = db.execute("""SELECT n.*,i.record_id FROM review_notices n JOIN review_items i USING(number)
             WHERE receipt IS NULL AND i.record_id!='' ORDER BY n.rowid""").fetchall()
    if not rows:
        return 0
    batch = rows[0]["batch"]
    if batch:
        chosen = [r for r in rows if r["batch"] == batch]
    else:
        chosen = [r for r in rows if not r["batch"]][:15]
        batch = hashlib.sha256(
            m.dump(
                [
                    cfg["base"],
                    cfg["table_id"],
                    cfg["target"]["chat_id"],
                    [r["issue"] for r in chosen],
                ]
            ).encode()
        ).hexdigest()[:48]
        db.executemany(
            "UPDATE review_notices SET batch=?,started=? WHERE issue=?",
            [(batch, time.time(), r["issue"]) for r in chosen],
        )
        db.commit()
    if chosen[0]["started"] and time.time() - chosen[0]["started"] > 3300:
        # Retain the ambiguous batch for reconciliation; don't block later notifications.
        db.execute("UPDATE review_notices SET receipt='待核实' WHERE batch=?", (batch,))
        db.commit()
        return len(chosen)
    lines = ["留言待处理 · " + m.setting(db, "account")]
    for r in chosen:
        label = "两版待选择" if "/conflict-" in r["issue"] else "新待办"
        lines.append(
            f"{label} #{r['number']}　https://www.feishu.cn/base/{cfg['base']}?table={cfg['table_id']}&record={r['record_id']}"
        )
    chat = cfg["target"]["chat_id"]
    receipt = result_data(
        cli(
            [
                "im",
                "+messages-send",
                "--as",
                "user",
                "--chat-id",
                chat,
                "--idempotency-key",
                batch,
                "--text",
                "\n".join(lines),
            ]
        )
    )
    if receipt.get("chat_id") != chat or not receipt.get("message_id", "").startswith(
        "om_"
    ):
        raise ValueError("待办提醒的私聊回执待核实")
    db.execute(
        "UPDATE review_notices SET receipt=? WHERE batch=?",
        (receipt["message_id"], batch),
    )
    db.commit()
    return len(chosen)


def sync(db, cfg, notify=True, only=None):
    if not cfg or not cfg.get("target"):
        return
    access(db, cfg)
    tid = cfg["table_id"]
    check_fields(cfg["base"], tid)
    remote = {}
    for rid, fields in tables.table_records(cfg["base"], tid):
        key = tables.plain(fields.get("业务键"))
        if key in remote:
            raise ValueError("飞书待办业务键重复")
        remote[key] = rid, fields
    rows = (
        [review.get(db, only)]
        if only is not None
        else db.execute(
            "SELECT * FROM review_items WHERE route='manual' ORDER BY number"
        ).fetchall()
    )
    errors = []
    for row in rows:
        try:
            sync_row(db, cfg, row, remote)
        except (ValueError, RuntimeError) as error:
            db.rollback()
            errors.append(f"#{row['number']} {error}")

    if notify:
        while notifications(db, cfg):
            pass
    if errors:
        raise ValueError("待核查：" + "；".join(errors))
