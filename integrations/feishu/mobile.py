"""Dedicated Base, explicit binding, incremental records and native dashboard blocks."""

import fcntl
import hashlib
import json
import os
import re
from contextlib import closing, contextmanager

from core.storage import open_db, setting
from integrations.feishu import tables
from integrations.feishu.tables import inventory
from modules.analytics.mobile import as_time, atomic_text

FANS = "粉丝快照"
WORKS = "作品表现"
NEWS = "运营动态"
BOARD = "手机运营工作台"
SCHEMAS = {
    NEWS: {
        "业务键": "text",
        "类别": "text",
        "来源": "text",
        "主题": "text",
        "摘要": "text",
        "时间": "text",
        "覆盖": "text",
        "私信": "number",
        "评论": "number",
        "有回复回执": "number",
        "本期": "checkbox",
    },
    FANS: {
        "业务键": "text",
        "日期": "text",
        "粉丝总数": "number",
        "较昨日净增": "number",
        "采集时间": "text",
        "本期": "checkbox",
    },
    WORKS: {
        "业务键": "text",
        "作品": "text",
        "发布时间": "text",
        "累计播放": "number",
        "新增播放": "number",
        "互动率（%）": "number",
        "5秒完播率（%）": "number",
        "比较说明": "text",
        "榜单标签": "text",
        "快照时间": "text",
        "本期": "checkbox",
    },
}


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def base_title(account):
    return "抖音运营数据中心 · " + account


def short_title(value, limit):
    value = " ".join((value or "").split())
    # Remove trailing topic tags, keeping an initial hashtag when it is the title.
    title = re.sub(r"(?:\s+[#＃][^\s#＃]+)+$", "", value) or "无标题"
    return title if len(title) <= limit else title[: limit - 1] + "…"


def mobile_date(value, fallback="未知"):
    at = as_time(value)
    if at is None:
        return fallback
    return at.strftime("%m/%d" if len(str(value).strip()) == 10 else "%m/%d %H:%M")


def materialize(data):
    fans = [
        {
            "业务键": "day:" + r["date"],
            "日期": r["date"],
            "粉丝总数": r["total"],
            "较昨日净增": r["delta"],
            "采集时间": r["time"],
            "本期": True,
        }
        for r in data["fans"]
    ]
    ranks = {
        w["key"]: f"{i:02} · {short_title(w['title'], 10)}"
        for i, w in enumerate(data["top"], 1)
    }
    works = [
        {
            "业务键": "work:" + w["key"],
            "作品": w["title"],
            "发布时间": w["published"],
            "累计播放": w["plays"],
            "新增播放": w["delta"],
            "互动率（%）": w["rate"],
            "5秒完播率（%）": w["five"],
            "比较说明": w["note"] or None,
            "榜单标签": ranks.get(w["key"]),
            "快照时间": data["stamps"][0],
            "本期": True,
        }
        for w in data["works"]
    ]
    news = []

    def append(
        parts,
        kind,
        source,
        subject,
        summary,
        stamp,
        coverage=None,
        dm=None,
        comment=None,
        replied=None,
    ):
        news.append(
            {
                "业务键": "news:" + signature(parts),
                "类别": kind,
                "来源": source,
                "主题": subject,
                "摘要": summary,
                "时间": stamp,
                "覆盖": coverage,
                "私信": dm,
                "评论": comment,
                "有回复回执": replied,
                "本期": True,
            }
        )

    for g in data["groups"]:
        append(
            ["group", g["key"]],
            "群聊",
            g["群"],
            g["话题"],
            g["摘要"],
            g["日期"],
            g["覆盖"],
        )
    for g in data["gaps"]:
        append(
            ["gap", g["label"]],
            "模板提醒",
            None,
            g["label"],
            None,
            g["last"],
            dm=g["dm"],
            comment=g["comment"],
            replied=g["replied"],
        )
    for b in data["benchmarks"]:
        append(
            ["benchmark", b["key"]],
            "对标作品",
            b["account"],
            b["title"],
            None,
            b["published"],
            "采集 " + b["collected"],
        )
    return {FANS: fans, WORKS: works, NEWS: news}


def display(n, plus=False):
    if n is None:
        return "—"
    return format(n, ("+," if plus and n else ","))


def textblock(title, lines, empty):
    # The native text component is a compact mobile summary. Full work details live in Base.
    body = "  \n".join(lines) or empty
    return title, "text", {"text": f"**{title}**  \n{body}"}


def blocks(data):
    day = data["fans"][-1]
    last = data["last_fan"] or {}
    stamps = " → ".join(mobile_date(s) for s in reversed(data["stamps"]))
    if data["stale"] and stamps:
        stamps += "（超过 24 小时未更新）"
    yield textblock(
        "粉丝概览",
        [
            f"最近核验粉丝 **{display(last.get('total'))}**　今日较昨日 **{display(day['delta'], True)}**",
            "日期　粉丝　净增",
            *[
                f"{mobile_date(r['date'])}　{display(r['total'])}　{display(r['delta'], True)}"
                for r in reversed(data["fans"])
            ],
            "核验 " + mobile_date(last.get("time"), "暂无") + "（北京时间）",
            "作品采集 " + (stamps or "暂无作品快照"),
        ],
        "",
    )
    yield (
        "近 7 天粉丝趋势",
        "line",
        dict(
            table_name=FANS,
            series=[dict(field_name="粉丝总数", rollup="MAX")],
            group_by=[
                dict(
                    field_name="日期",
                    mode="integrated",
                    sort=dict(type="group", order="asc"),
                )
            ],
            filter=dict(
                conjunction="and",
                conditions=[
                    dict(field_name="本期", operator="is", value=True),
                    dict(field_name="粉丝总数", operator="isNotEmpty"),
                ],
            ),
        ),
    )
    yield (
        "作品播放增长 Top 5",
        "bar",
        dict(
            table_name=WORKS,
            series=[dict(field_name="新增播放", rollup="MAX")],
            group_by=[
                dict(
                    field_name="榜单标签",
                    mode="integrated",
                    sort=dict(type="value", order="desc"),
                )
            ],
            filter=dict(
                conjunction="and",
                conditions=[
                    dict(field_name="本期", operator="is", value=True),
                    dict(field_name="榜单标签", operator="isNotEmpty"),
                ],
            ),
        ),
    )
    yield textblock(
        "最新作品表现",
        [
            f"{mobile_date(w['published'], '发布日期未知')} · {short_title(w['title'], 24)}"
            f"  \n播放 {display(w['plays'])}　"
            + (w["note"] or "新增 " + display(w["delta"], True))
            for w in data["works"][:10]
        ],
        "暂无作品快照",
    )
    yield textblock(
        "群聊讨论重点 · 今昨日报",
        [
            f"{mobile_date(p['日期'])} · {p['群']} · {p['话题']}\n{p['摘要']}（覆盖：{p['覆盖']}）"
            for p in data["groups"][:12]
        ],
        "今昨暂无已归档摘要",
    )
    yield textblock(
        "模板缺口与待判定 · 24 小时",
        [
            f"{p['label']} · 私信 {p['dm']} / 评论 {p['comment']} · 有回复回执 {p['replied']} · 最近 {mobile_date(p['last'])}"
            for p in data["gaps"]
        ],
        "近 24 小时暂无已归档提醒",
    )
    yield textblock(
        "对标账号最新作品主题",
        [
            f"{p['account']} · {short_title(p['title'], 32)}  \n"
            + (
                f"发布 {mobile_date(p['published'])}"
                if p["published"]
                else "发布日期未知"
            )
            + f" · 采集 {mobile_date(p['collected'])}"
            for p in data["benchmarks"][:15]
        ],
        "暂无已归档作品",
    )


@contextmanager
def locked(home):
    directory = home
    path = directory / "mobile-feishu.json"
    if path.is_symlink() or (path.exists() and path.stat().st_nlink != 1):
        raise ValueError("拒绝链接配置")
    fd = os.open(
        directory / "mobile-feishu.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(path.read_text()) if path.exists() else {}
        if state and state.get("account") != home.name:
            raise ValueError("看板绑定的账号不符")
        yield state, lambda: atomic_text(path, dump(state))


def create(home, state, save):
    """Provision an empty dedicated Base. Binding and uploading are separate commands."""
    if state.get("token") or state.get("created_token"):
        return {
            "base_token": state.get("token") or state["created_token"],
            "enabled": bool(state.get("enabled")),
        }
    if state.get("creating"):
        raise ValueError(
            "之前建库的结果未知，请按专用标题查找，再用 mobile-bind 核对绑定"
        )
    state["creating"] = True
    save()
    data = tables.base(
        "base-create",
        "--name",
        base_title(home.name),
        "--time-zone",
        "Asia/Shanghai",
        "--table-name",
        FANS,
        "--fields",
        dump([{"name": k, "type": v} for k, v in SCHEMAS[FANS].items()]),
    )
    app = data.get("app", data.get("base", data))
    token = app.get("app_token") or app.get("base_token") or data.get("base_token")
    if not token:
        raise ValueError("建库回执缺少标识，请按标题查找专用 Base")
    state["created_token"] = token
    state.pop("creating")
    save()
    return {"base_token": token, "enabled": False}


def bind(home, state, save, payload):
    token = payload["base_token"]
    if not isinstance(token, str) or not token.isalnum() or not token:
        raise ValueError("需要已解析的专用 Base token")
    with closing(open_db(home, "engagement", readonly=True)) as db:
        if token == setting(db, "base"):
            raise ValueError("请选择独立看板 Base")
    if (state.get("token") or state.get("created_token") or token) != token:
        raise ValueError("本账号已绑定另一看板")
    result = tables.base("base-get", "--base-token", token)
    base = result.get("base", result.get("app", result))
    if base.get("name") != base_title(home.name):
        raise ValueError("专用 Base 名称与本地账号不符")
    acl = [list(row) for row in tables.privacy_for_token(token)]
    if (
        payload.get("collaborators_checked") is not True
        or sorted(payload["members"]) != acl
    ):
        raise ValueError("专用 Base 协作者与已确认的清单不符")
    state.pop("creating", None)
    state.update(account=home.name, token=token, acl=acl, enabled=True)
    save()
    return {"enabled": True, "account": home.name}


def signature(obj):
    return hashlib.sha256(dump(obj).encode()).hexdigest()


def ensure(state, save, key, found, create):
    # Persist intent before any non-idempotent create. An ambiguous result needs readback.
    if len(found) > 1:
        raise ValueError("重复飞书资源：" + key)
    pending = state.setdefault("pending", [])
    if found:
        if key in pending:
            pending.remove(key)
            save()
        return
    if key in pending:
        raise ValueError("上次创建回执不明，先按业务键核对：" + key)
    pending.append(key)
    save()
    create()
    # The caller verifies post-create visibility before clearing the intent.


def resource(state, save, key, name, id_key, listing, create):
    def lookup():
        return [row for row in listing() if row["name"] == name]

    found = lookup()
    ensure(state, save, key, found, create)
    if not found:
        found = lookup()
        if len(found) != 1:
            raise ValueError("创建后未获得唯一资源：" + name)
        ensure(state, save, key, found, create)
    return found[0].get(id_key) or found[0]["id"]


def sync_rows(state, save, name, tid, rows):
    token = state["token"]
    args = ("--base-token", token, "--table-id", tid)
    actual = {
        f["name"]: f["type"] for f in inventory("field-list", token, "--table-id", tid)
    }
    if any(actual.get(k) != t for k, t in SCHEMAS[name].items()):
        raise ValueError("飞书表字段类型不匹配：" + name)
    remote = {}
    for rid, fields in tables.table_records(token, tid):
        key = tables.plain(fields.get("业务键"))
        if key and key in remote:
            raise ValueError("重复业务键：" + name)
        if key:
            remote[key] = (rid, fields)
    wanted = {r["业务键"]: r for r in rows}
    if len(wanted) != len(rows):
        raise ValueError("本地看板记录存在重复业务键")
    prefix = {FANS: "day:", WORKS: "work:", NEWS: "news:"}[name]
    # Recover ambiguous creates even when their row aged out of the current window.
    for mark in list(state.get("pending", [])):
        if mark.startswith(tid + "/") and mark[len(tid) + 1 :] in remote:
            state["pending"].remove(mark)
            save()
    for key, (_, fields) in remote.items():
        if key.startswith(prefix) and key not in wanted and fields.get("本期") is True:
            wanted[key] = {"业务键": key, "本期": False}
    count = 0
    for key, fields in wanted.items():
        previous = remote.get(key)
        mark = tid + "/" + key

        def write(record_id=None):
            opts = ["--record-id", record_id] if record_id else []
            resp = tables.base("record-upsert", *args, *opts, "--json", dump(fields))
            if resp.get("ignored_fields") or not any(
                resp.get(k) for k in ("record", "record_id", "created", "updated")
            ):
                raise ValueError("写入回执不明")

        if previous:
            rid, old = previous

            def equal(k, v):
                if SCHEMAS[name][k] == "text":
                    return tables.plain(old.get(k)) == str(v or "")
                return old.get(k) == v

            if all(equal(k, v) for k, v in fields.items()):
                continue
            write(rid)
        else:
            ensure(state, save, mark, [], write)
            state["pending"].remove(mark)
            save()
        count += 1
    return count


def publish(home, state, save, data):
    if not state.get("enabled"):
        raise ValueError("手机看板飞书同步未启用")
    token = state["token"]
    if [list(row) for row in tables.privacy_for_token(token)] != state["acl"]:
        raise ValueError("专用 Base 权限已变更")
    args = ("--base-token", token)
    changed = 0
    for name, rows in materialize(data).items():
        schema = [{"name": k, "type": v} for k, v in SCHEMAS[name].items()]
        tid = resource(
            state,
            save,
            "table/" + name,
            name,
            "table_id",
            lambda: inventory("table-list", token),
            lambda: tables.base(
                "table-create", *args, "--name", name, "--fields", dump(schema)
            ),
        )
        changed += sync_rows(state, save, name, tid, rows)
    bid = resource(
        state,
        save,
        "dashboard/" + BOARD,
        BOARD,
        "dashboard_id",
        lambda: inventory("dashboard-list", token),
        lambda: tables.base("dashboard-create", *args, "--name", BOARD),
    )
    dash = ("--dashboard-id", bid)
    edited = 0
    for title, kind, config in blocks(data):
        key = bid + "/" + title

        def lookup():
            return list(inventory("dashboard-block-list", token, *dash))

        found = [b for b in lookup() if b["name"] == title]

        def create():
            return tables.base(
                "dashboard-block-create",
                *args,
                *dash,
                "--name",
                title,
                "--type",
                kind,
                "--data-config",
                dump(config),
            )

        ensure(state, save, key, found, create)
        if not found:
            found = [b for b in lookup() if b["name"] == title]
            if len(found) != 1:
                raise ValueError("未核实新组件：" + title)
            ensure(state, save, key, found, create)
            edited += 1
        item = found[0]
        if item.get("type") != kind:
            raise ValueError("同名组件类型不符：" + title)
        block = item.get("block_id") or item["id"]
        # Respect operator styling. Only our dynamic text needs updates.
        cache = state.setdefault("text_hash", {})
        if kind == "text" and cache.get(block) != signature(config):
            opts = (*args, *dash, "--block-id", block)
            detail = tables.base("dashboard-block-get", *opts)
            current = detail.get("block", detail)["data_config"]
            if current.get("text") != config["text"]:
                tables.base(
                    "dashboard-block-update", *opts, "--data-config", dump(config)
                )
                edited += 1
            cache[block] = signature(config)
            save()
    state["last_success"] = data["generated"]
    save()
    return dict(
        dashboard_id=bid,
        changed_records=changed,
        changed_blocks=edited,
        last_success=state["last_success"],
    )
