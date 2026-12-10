"""Feishu Base provisioning, rule import, and replay-safe publication."""

import json
import subprocess
import time

from core.storage import dump, put, setting

SCHEMAS = {
    "回复规则": ["类别", "关键词及同义词", "回复文案", "启用"],
    "待处理私信": ["业务键", "时间", "会话编号", "诉求摘要", "处理状态"],
    "群聊摘要": [
        "业务键",
        "群",
        "日期",
        "话题",
        "摘要",
        "证据",
        "覆盖",
        "选题与关键词",
    ],
}


def call_lark(domain, op, *args):
    call = subprocess.run(
        ["lark-cli", domain, "+" + op, "--as", "user", "--format", "json", *args],
        capture_output=True,
        text=True,
        timeout=40,
    )
    try:
        obj = json.loads(call.stdout or call.stderr)
    except ValueError:
        raise RuntimeError(f"飞书 {op} 无可验证 JSON 回执") from None
    if call.returncode or obj.get("ok") is False:
        raise RuntimeError(
            f"飞书 {op}: {obj.get('error', {}).get('message', '请求失败')}"
        )
    return obj.get("data", obj)


def base(op, *args):
    return call_lark("base", op, *args)


def privacy(db):
    return privacy_for_token(setting(db, "base"))


def privacy_for_token(token):
    args = ("--token", token, "--type", "bitable")
    settings = call_lark("drive", "permission-get-setting", *args)["permission_public"]
    if settings.get("link_share_entity") not in ("closed", "off", ""):
        raise ValueError("无法确认飞书链接分享已关闭")
    data = call_lark("drive", "member-list", *args)
    if data.get("has_more"):
        raise ValueError("未核验全部协作者")
    return sorted(
        (str(row["member_type"]), str(row["member_id"]), str(row["perm"]))
        for row in data["items"]
    )


def fields(tab):
    return dump(
        [
            {"name": k, "type": "checkbox" if k == "启用" else "text"}
            for k in SCHEMAS[tab]
        ]
    )


def setup(db):
    token = setting(db, "base")
    if not token:
        data = base(
            "base-create",
            "--name",
            "运营助手 · 私有工作表",
            "--time-zone",
            "Asia/Shanghai",
            "--table-name",
            "回复规则",
            "--fields",
            fields("回复规则"),
        )
        app = data.get("app", data.get("base", data))
        token = app.get("app_token") or app.get("base_token") or data.get("base_token")
        if not token:
            raise RuntimeError("已请求创建，回执缺少标识，请按专用标题核对后再重试")
        put(db, "base", token)
        db.commit()
    listed = base("table-list", "--base-token", token)
    tables = listed.get("tables", listed.get("items"))
    if not isinstance(tables, list):
        raise ValueError("无法识别飞书数据表目录")
    names = {t["name"] for t in tables}
    for name in SCHEMAS:
        if name not in names:
            base(
                "table-create",
                "--base-token",
                token,
                "--name",
                name,
                "--fields",
                fields(name),
            )
    confirmed = base("table-list", "--base-token", token)["tables"]
    ids = {
        row["name"]: row.get("id") or row["table_id"]
        for row in confirmed if row["name"] in SCHEMAS
    }
    if set(ids) != set(SCHEMAS):
        raise ValueError("建表回读不完整")
    put(db, "table_ids", ids)
    return {
        "base": token,
        "tables": list(SCHEMAS),
        "privacy": "请核对关闭链接分享及协作者",
    }


def records(db, tab, key=None):
    yield from table_records(setting(db, "base"), setting(db, "table_ids")[tab], key)


def table_records(token, table_id, key=None):
    offset = 0
    while True:
        args = [
            "--base-token",
            token,
            "--table-id",
            table_id,
            "--offset",
            str(offset),
            "--limit",
            "200",
        ]
        if key is not None:
            args += [
                "--filter-json",
                dump({"logic": "and", "conditions": [["业务键", "==", key]]}),
            ]
        data = base("record-list", *args)
        rows = data.get(
            "records", data.get("items", data.get("rows", data.get("data")))
        )
        if not isinstance(rows, list):
            raise ValueError("未识别飞书记录格式")
        for i, row in enumerate(rows):
            if isinstance(row, list):
                names = [
                    f["name"] if isinstance(f, dict) else f for f in data["fields"]
                ]
                yield data["record_id_list"][i], dict(zip(names, row, strict=True))
            else:
                yield row["record_id"], row["fields"]
        if not data.get("has_more") and len(rows) < 200:
            return
        if not rows:
            raise ValueError("分页进度异常")
        offset += len(rows)


def plain(cell):
    if isinstance(cell, str):
        return cell.strip()
    if isinstance(cell, list):
        return "".join(s["text"] for s in cell).strip()
    return ""


def sync_rules(db):
    if not setting(db, "base"):
        raise ValueError("尚未连接专用飞书 Base")
    rules = []
    old = {r["id"]: r for r in setting(db, "rules")}
    for rid, f in records(db, "回复规则"):
        kind = plain(f.get("类别"))
        reply = plain(f.get("回复文案"))
        enabled = f.get("启用") is True
        keywords = plain(f.get("关键词及同义词"))
        if enabled and (not kind or not reply or (kind != "问候" and not keywords)):
            raise ValueError("启用规则缺少类别、关键词或文案")
        rule = dict(id=rid, kind=kind, reply=reply, enabled=enabled, keywords=keywords)
        before = old.get(rid, {})
        # New wording/keywords apply to messages arriving after this revision.
        unchanged = all(before.get(k) == v for k, v in rule.items())
        rule["since"] = before["since"] if unchanged else time.time()
        rules.append(rule)
    put(db, "rules", rules)
    return {"rules": len(rules)}


def flush(db, queue=None):
    queue = db if queue is None else queue
    if not setting(db, "private_verified"):
        raise ValueError("先核验飞书私有分享范围")
    if dump(privacy(db)) != setting(db, "acl"):
        raise ValueError("飞书协作范围已变更，请重新核验")
    total = 0
    for item in queue.execute(
        "select * from outbox where state!='done' order by rowid"
    ).fetchall():
        tab = item["tab"]
        matches = list(records(db, tab, item["id"]))
        if len(matches) > 1:
            raise ValueError("存在重复业务键，待人工核对")
        if not matches and item["state"] == "uncertain":
            raise ValueError("上一笔飞书写入回执不明，待核对")
        queue.execute("update outbox set state='uncertain' where id=?", (item["id"],))
        queue.commit()
        args = ["--record-id", matches[0][0]] if matches else []
        if matches and tab == "待处理私信":
            pass  # Preserve the operator's handling status after an ambiguous create.
        else:
            result = base(
                "record-upsert",
                "--base-token",
                setting(db, "base"),
                "--table-id",
                setting(db, "table_ids")[tab],
                "--json",
                item["body"],
                *args,
            )
            if result.get("ignored_fields") or not any(result.get(k) for k in ("record", "record_id", "updated", "created")):
                raise ValueError("写入回执不明确，先核对业务键")
        queue.execute("update outbox set state='done' where id=?", (item["id"],))
        queue.commit()
        total += 1
    return {"synced": total}


def inventory(op, token, *args):
    is_cursor = op.startswith("dashboard")
    cursor = None
    offset = 0
    visited = set()
    key = {
        "table-list": "tables",
        "field-list": "fields",
        "dashboard-list": "dashboards",
        "dashboard-block-list": "blocks",
    }[op]
    while True:
        paging = (
            ["--page-size", "100"]
            if is_cursor
            else ["--limit", "100", "--offset", str(offset)]
        )
        if cursor:
            paging += ["--page-token", cursor]
        data = base(op, "--base-token", token, *args, *paging)
        rows = data.get(key, data.get("items"))
        if not isinstance(rows, list):
            raise ValueError("无法核验飞书目录：" + op)
        yield from rows
        if not data.get("has_more") and (is_cursor or len(rows) < 100):
            break
        if not rows:
            raise ValueError("飞书目录分页无进展")
        if is_cursor:
            cursor = data.get("page_token") or data.get("next_page_token")
            if not cursor or cursor in visited:
                raise ValueError("飞书分页标记异常")
            visited.add(cursor)
        offset += len(rows)
