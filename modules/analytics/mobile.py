"""Read-only projection shared by the private preview and Feishu renderer."""

from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
import hashlib
import json
import re
import tempfile
import os

from core.storage import open_db, setting
from mediatool import classify, digest
from .tracking import ZONE, parse

INTENTS = (
    "教程需求",
    "模板需求",
    "资料索取",
    "商务合作",
    "使用反馈",
    "技术问题",
    "其他咨询",
)


def safe_text(value):
    text = " ".join(str(value or "").split())
    text = re.sub(
        r"https?://\S+|[\w.+-]+@[\w.-]+|@[^\s，。；、]+|(?<!\d)1[3-9]\d{9}(?!\d)",
        "〔已隐藏〕",
        text,
    )
    return text[:500]


def as_time(value):
    at = parse(value)
    if (
        at
        or not isinstance(value, str)
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
    ):
        return at
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def date_label(t):
    return t.isoformat(" ", timespec="seconds") if t else None


def analytics(db, now):
    today = now.date()
    days = {}
    rows = db.execute(
        "SELECT timestamp,total_fans FROM account_stats WHERE timestamp>=? ORDER BY timestamp",
        (str(today - timedelta(days=7)),),
    )
    for stamp, total in rows:
        at = parse(stamp)
        if at and at <= now:
            days[at.date()] = (at, total)
    fans = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        at, total = days.get(day, (None, None))
        prev = days.get(day - timedelta(days=1))
        fans.append(
            dict(
                date=str(day),
                time=date_label(at),
                total=total,
                delta=total - prev[1] if total is not None and prev else None,
            )
        )
    last_fan = db.execute(
        "SELECT timestamp,total_fans FROM account_stats WHERE timestamp<=? ORDER BY timestamp DESC LIMIT 1",
        (now.isoformat(" ", timespec="microseconds"),),
    ).fetchone()
    stamps = [
        r[0]
        for r in db.execute(
            """SELECT DISTINCT timestamp FROM video_stats
        WHERE julianday(timestamp) IS NOT NULL AND timestamp<=? ORDER BY timestamp DESC LIMIT 2""",
            (now.isoformat(" ", timespec="microseconds"),),
        )
    ]
    before = {}
    works = []
    for stamp in reversed(stamps):
        batch = list(
            db.execute(
                """SELECT rowid AS rid, work_key,title,publish_date,plays,likes,
            comments,shares,coalesce(finish_5s_rate,ctr) AS five FROM video_stats WHERE timestamp=?""",
                (stamp,),
            )
        )
        counts = Counter(r["work_key"] for r in batch)
        for r in batch:
            key = r["work_key"] if counts[r["work_key"]] == 1 else None
            plays = r["plays"]
            if stamp != stamps[0]:
                if key:
                    before[key] = plays
                continue
            previous = before.get(key)
            delta = (
                plays - previous if plays is not None and previous is not None else None
            )
            counts_known = all(
                r[f] is not None for f in ("likes", "comments", "shares")
            )
            rate = (
                round(100 * (r["likes"] + r["shares"] + r["comments"]) / plays, 2)
                if plays and counts_known
                else None
            )
            identity = key or f"snapshot:{stamp}:{r['rid']}"
            note = ""
            if not key:
                note = "身份待核对"
            elif len(stamps) < 2:
                note = "缺少前次快照"
            elif key not in before:
                older = db.execute(
                    "SELECT 1 FROM video_stats WHERE work_key=? AND timestamp<? LIMIT 1",
                    (key, stamp),
                ).fetchone()
                note = "上批未收录" if older else "新收录"
            elif delta is None:
                note = "缺少播放数"
            works.append(
                dict(
                    key=hashlib.sha256(identity.encode()).hexdigest(),
                    title=safe_text(r["title"]),
                    published=r["publish_date"],
                    plays=plays,
                    delta=delta,
                    rate=rate,
                    five=r["five"],
                    note=note,
                )
            )
    works.sort(
        key=lambda w: (as_time(w["published"]) or datetime.min, w["key"]), reverse=True
    )
    top = sorted(
        (w for w in works if w["delta"] is not None and w["delta"] > 0),
        key=lambda w: (-w["delta"], w["key"]),
    )[:5]
    return dict(
        fans=fans,
        last_fan=dict(time=last_fan[0], total=last_fan[1]) if last_fan else None,
        works=works,
        top=top,
        stamps=stamps,
    )


def in_groups(group, allowed, family):
    return group in allowed or bool(
        family and re.fullmatch(re.escape(family) + r"(?:[（(]\d+[)）]|\d+)?群?", group)
    )


def group_topics(db, now, allowed, family):
    # Stored reports have a calendar date, not an event timestamp.
    dates = {str(now.date()), str(now.date() - timedelta(days=1))}
    rows = []
    for key, body in db.execute("SELECT id,body FROM outbox WHERE tab='群聊摘要'"):
        p = json.loads(body)
        if p["日期"] in dates and in_groups(p["群"], allowed, family):
            rows.append(
                {
                    "key": key,
                    **{
                        k: safe_text(p.get(k))
                        for k in ("日期", "群", "话题", "摘要", "覆盖")
                    },
                }
            )
    return sorted(rows, key=lambda p: (p["日期"], p["群"], p["话题"]), reverse=True)


def intent_label(p):
    if p.get("intent") in INTENTS:
        return p["intent"]
    text = p["original_text"]
    for pattern, label in (
        (r"分镜.*模板|模板.*分镜", "分镜模板需求"),
        (r"字幕.*(错位|对齐)", "字幕对齐问题"),
        (r"(安卓|手机).*导出|导出.*(安卓|手机)", "移动端导出问题"),
        (r"模板", "模板需求"),
        (r"资料|素材", "资料索取"),
        (r"教程", "教程需求"),
        (r"合作|报价", "商务合作"),
    ):
        if re.search(pattern, text):
            return label
    return "其他咨询"


def gaps(db, now):
    start = now - timedelta(days=1)
    rules = setting(db, "rules")
    manual = {}
    for key, body in db.execute("SELECT id,body FROM outbox WHERE tab='待处理私信'"):
        record = json.loads(body)
        at = parse(record["时间"])
        if at and start <= at <= now:
            manual[key] = (at, record.get("诉求摘要"))
    buckets = {}

    def add(label, channel, at, replied):
        item = buckets.setdefault(
            label, dict(label=label, dm=0, comment=0, replied=0, last="")
        )
        item[channel] += 1
        item["replied"] += int(replied)
        item["last"] = max(item["last"], date_label(at))

    account = setting(db, "account")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='interactions'").fetchone():
        # Source time can precede archiving. Filter the receipt time too inside the loop.
        has_review = db.execute("SELECT 1 FROM sqlite_master WHERE name='review_items'").fetchone()
        join = "LEFT JOIN review_items q ON q.source=i.id" if has_review else ""
        route_col = "q.route" if has_review else "NULL"
        for body, state, route in db.execute(
            f"""SELECT i.body,r.state,{route_col} FROM interactions i
            LEFT JOIN single_replies r ON r.ticket=i.ticket {join} WHERE i.created>=?""",
            (start.replace(tzinfo=ZONE).timestamp() - 60,),
        ):
            p = json.loads(body)
            at = parse(p.get("source_time"))
            if (
                p.get("account") != account
                or p.get("test")
                or p.get("direction") != "inbound"
                or p.get("channel") not in ("dm", "comment")
                or not at
                or not start <= at <= now
            ):
                continue
            original_decision = None
            if p["channel"] == "dm":
                event_id = digest(
                    db, digest(db, "person", p["peer_id"]), p["target_id"]
                )
                original_decision = manual.pop(event_id, None)
            enabled = [
                r
                for r in rules
                if r["enabled"] and r["since"] <= at.replace(tzinfo=ZONE).timestamp()
            ]
            if route in ("default", "template", "skip"):
                continue
            if route == "manual":
                label = intent_label(p)
            elif original_decision:
                intent = original_decision[1]
                label = intent if intent in INTENTS else intent_label(p)
            elif not enabled:
                label = "待判定（缺少适用模板）"
            elif classify(p["original_text"], enabled):
                continue
            else:
                label = intent_label(p)
            add(label, p["channel"], at, state in ("visible", "delivered"))
    for at, label in manual.values():
        add(label if label in INTENTS else "其他咨询", "dm", at, False)
    return sorted(buckets.values(), key=lambda p: (-p["dm"] - p["comment"], p["label"]))


def benchmarks(db):
    latest = {}
    for (
        target,
        handle,
        name,
        collected,
        body,
    ) in db.execute("""SELECT r.target,r.handle,r.name,r.collected,i.body
            FROM benchmark_runs r JOIN benchmark_items i ON i.run=r.run WHERE r.handle IS NOT NULL
            ORDER BY r.collected DESC"""):
        card = json.loads(body)
        pub = as_time(card.get("published_at"))
        priority = (pub or datetime.min, str(collected))
        if handle and (target not in latest or priority > latest[target][0]):
            latest[target] = (
                priority,
                dict(
                    key=hashlib.sha256(target.encode()).hexdigest(),
                    account=safe_text(name or handle),
                    title=safe_text(card.get("title")),
                    published=card.get("published_at") if pub else None,
                    collected=collected,
                ),
            )
    return [
        item for _, item in sorted(latest.values(), key=lambda p: p[0], reverse=True)
    ]


def build(home, now=None):
    now = now or datetime.now(ZONE).replace(tzinfo=None)
    result = dict(account=home.name, generated=date_label(now))
    for name in ("engagement", "analytics", "group_digest", "benchmark"):
        with closing(open_db(home, name, readonly=True)) as db:
            db.execute("BEGIN")
            if name == "engagement":
                if setting(db, "account") != home.name:
                    raise ValueError("来源账号不符")
                allowed, family = setting(db, "groups"), setting(db, "group_family")
                result["gaps"] = gaps(db, now)
            elif name == "analytics":
                result.update(analytics(db, now))
            elif name == "group_digest":
                result["groups"] = group_topics(db, now, allowed, family)
            else:
                result["benchmarks"] = benchmarks(db)
    latest = parse(result["stamps"][0]) if result["stamps"] else None
    result["stale"] = not latest or now - latest > timedelta(days=1)
    return result


def atomic_text(path, text):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as file:
        try:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            os.unlink(file.name)
            raise
    os.replace(file.name, path)
