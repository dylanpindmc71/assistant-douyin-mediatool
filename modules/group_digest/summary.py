"""One local summary per authorized group, day and topic."""
import datetime as dt
import re
import json


def names(values, label):
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(label + "应为非空文本组成的列表，可用空列表清除")
    return list(dict.fromkeys(v.strip() for v in values))


def store(db, payload, account, groups, family, key_for, enqueue, configured_focus):
    group = payload["group"]
    if payload["account"] != account or not authorized_group(group, groups, family):
        raise ValueError("群未授权")
    date = dt.date.fromisoformat(payload["date"]).isoformat()
    focus = names(payload.get("focus", configured_focus), "关注重点")
    if not focus:
        raise ValueError("请管理员指定本次或本账号的关注重点")
    fields = {k: payload[k].strip() for k in ("话题", "摘要", "证据", "覆盖")
              if isinstance(payload.get(k), str) and payload[k].strip()}
    if len(fields) != 4:
        raise ValueError("群摘要缺少必要字段")
    if payload.get("选题与关键词"):
        fields["选题与关键词"] = payload["选题与关键词"].strip()
    key = key_for(group, date, fields["话题"])
    if "详细内容" in payload:
        from .report import save_details
        save_details(db, key, fields, payload["详细内容"], focus)
    db.execute("CREATE TABLE IF NOT EXISTS group_report_scope(topic_key TEXT PRIMARY KEY, focus TEXT NOT NULL)")
    db.execute("INSERT OR REPLACE INTO group_report_scope VALUES(?,?)", (key, json.dumps(focus, ensure_ascii=False)))
    enqueue(db, key, "群聊摘要", dict(fields, 群=group, 日期=date))
    return dict(saved=True, key=key)


def authorized_group(group, groups, family):
    return group in groups or bool(family and re.fullmatch(re.escape(family) + r"(?:[（(]\d+[)）]|\d+)?群?", group))


def key_points(summary):
    # Older topic summaries are paragraphs. Preserve complete sentences and decimals.
    points = re.split(r"(?<=[。！？!?])(?=[^。！？!?])|(?<=[.])\s+(?=\D)|[\r\n]+", summary.strip())
    return list(dict.fromkeys(point.strip() for point in points if point.strip()))


def dashboard_rows(home):
    """Only expose archived summaries for this account's currently authorized groups."""
    import json
    from contextlib import closing
    from core.storage import open_db, setting

    if not (home / "group_digest.sqlite3").is_file() or not (home / "engagement.sqlite3").is_file():
        return []
    with closing(open_db(home, "engagement", readonly=True)) as settings:
        if setting(settings, "account") != home.name:
            raise ValueError("群摘要来源账号不符")
        groups, family = setting(settings, "groups"), setting(settings, "group_family")
    rows = []
    with closing(open_db(home, "group_digest", readonly=True)) as archive:
        if not archive.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='outbox'").fetchone():
            return []
        for (body,) in archive.execute("SELECT body FROM outbox WHERE tab='群聊摘要'"):
            report = json.loads(body)
            if authorized_group(report["群"], groups, family):
                rows.append({key: report[key] for key in ("日期", "群", "话题")} | {"要点": key_points(report.get("摘要") or "")})
    return sorted(rows, key=lambda row: (row["日期"], row["群"], row["话题"]), reverse=True)
