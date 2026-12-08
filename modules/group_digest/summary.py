"""One local summary per authorized group, day and topic."""
import datetime as dt
import re


def store(db, payload, account, groups, family, key_for, enqueue):
    group = payload["group"]
    matches = family and re.fullmatch(re.escape(family) + r"(?:[（(]\d+[)）]|\d+)?群?", group)
    if payload["account"] != account or not (group in groups or matches):
        raise ValueError("群未授权")
    date = dt.date.fromisoformat(payload["date"]).isoformat()
    fields = {k: payload[k].strip() for k in ("话题", "摘要", "证据", "覆盖", "选题与关键词")
              if isinstance(payload[k], str) and payload[k].strip()}
    if len(fields) != 5:
        raise ValueError("群摘要缺少必要字段")
    key = key_for(group, date, fields["话题"])
    enqueue(db, key, "群聊摘要", dict(fields, 群=group, 日期=date))
    return dict(saved=True, key=key)
