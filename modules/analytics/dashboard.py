"""Build a self-contained, network-disabled report, excluding private conversations."""

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from modules.group_digest.summary import dashboard_rows
from .tracking import now, parse

HERE = Path(__file__).resolve().parent


def benchmark(home):
    path = home / "benchmark.sqlite3"
    if not path.is_file():
        return []
    runs = []
    seen = set()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='benchmark_runs'"
        ).fetchone():
            return []
        db.execute("BEGIN")
        for run, target, collected, handle, name, reason, analysis in db.execute(
            "SELECT run,target,collected,handle,name,reason,analysis FROM benchmark_runs ORDER BY collected DESC"
        ):
            if not handle or target in seen:
                continue
            a = json.loads(analysis or "{}")
            profiles = a.get("top_videos_deconstruction.json", [])
            details = {
                str(v["video_id"]): v
                for v in profiles
                if isinstance(v, dict) and "video_id" in v
            }
            cards = []
            for (raw,) in db.execute(
                "SELECT body FROM benchmark_items WHERE run=?", (run,)
            ):
                v = json.loads(raw)
                detail = details.get(str(v["id"]), {})
                metrics = v.get("metrics") or {}
                cards.append(
                    dict(
                        title=v.get("title"),
                        kind=v.get("kind"),
                        date=v.get("published_at"),
                        plays=metrics.get("播放"),
                        likes=metrics.get("点赞"),
                        comments=metrics.get("评论"),
                        topic=detail.get("same_kind_topic"),
                        structure=detail.get("narrative_structure"),
                    )
                )
            if not cards:
                continue
            seen.add(target)

            def compact(obj):
                if isinstance(obj, dict):
                    return (
                        " · ".join(
                            str(obj[k])
                            for k in ("day", "title", "topic", "name", "hook", "goal")
                            if obj.get(k)
                        )
                        or json.dumps(obj, ensure_ascii=False)[:160]
                    )
                return str(obj)[:160]

            bank = a.get("topic_bank.json", [])
            if isinstance(bank, dict):
                bank = bank.get("topics", list(bank.values()))
            calendar = a.get("content_calendar.json", {})
            weeks = (
                calendar.get("weeks", []) if isinstance(calendar, dict) else calendar
            )
            plan = []
            for week in weeks if isinstance(weeks, list) else []:
                if isinstance(week, dict) and isinstance(week.get("videos"), list):
                    plan.extend(
                        f"第{week.get('week', '?')}周 · {compact(item)}"
                        for item in week["videos"]
                    )
                else:
                    plan.append(compact(week))
            runs.append(
                dict(
                    key=target.rsplit("/", 1)[-1],
                    name=name or handle,
                    time=parse(collected).isoformat(" "),
                    reason=reason,
                    cards=cards,
                    topics=[compact(x) for x in bank] if isinstance(bank, list) else [],
                    plan=plan,
                )
            )
    return runs


def dataset(db, home, days):
    def select(sql):
        return [dict(r) for r in db.execute(sql)]

    series = select("""SELECT timestamp AS time,count(*) AS works,sum(plays) AS plays,sum(likes) AS likes,
                       sum(comments) AS comments,sum(favorites) AS favorites,sum(shares) AS shares
                       FROM video_stats WHERE julianday(timestamp) IS NOT NULL GROUP BY timestamp ORDER BY timestamp""")
    works = select("""SELECT title,publish_date,genre,plays,likes,comments,shares,favorites,follower_gain,
                     finish_rate,coalesce(finish_5s_rate,ctr) AS five,cover_ctr,bounce_2s_rate,work_key,identity_source
                     FROM video_stats WHERE timestamp=(SELECT max(timestamp) FROM video_stats
                     WHERE julianday(timestamp) IS NOT NULL) ORDER BY plays DESC""")
    for item in works:
        date = parse(item["publish_date"])
        item["hour"] = date.hour if date else None
        item["weekday"] = date.weekday() if date else None
    fans = select(
        "SELECT timestamp AS time,total_fans,today_new_fans FROM account_stats ORDER BY timestamp"
    )
    tracking = select("""SELECT t.*,m.title,m.video_id,m.publish_date,m.tracking_active,m.actual_7d,m.actual_time
                         FROM video_tracking t JOIN video_tracking_meta m USING(work_key) ORDER BY checkpoint_time""")
    history = select("""SELECT work_key,timestamp AS time,plays FROM video_stats WHERE work_key IS NOT NULL
                      AND work_key IN (SELECT work_key FROM video_stats WHERE timestamp=(SELECT max(timestamp)
                      FROM video_stats WHERE julianday(timestamp) IS NOT NULL)) ORDER BY timestamp""")
    return dict(
        series=series,
        works=works,
        fans=fans,
        tracking=tracking,
        history=history,
        benchmarks=benchmark(home),
        group_summaries=dashboard_rows(home),
        created=now()[:16],
        days=days,
    )


def export(db, home, days=30):
    payload = dataset(db, home, days)
    text = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    lib = (HERE / "vendor/echarts.min.js").read_text()
    notices = "\n".join(
        (HERE / "vendor" / n).read_text()
        for n in ("NOTICE", "LICENSE", "licenses/LICENSE-d3")
    )
    content = (
        (HERE / "board.template")
        .read_text()
        .replace("/*ECHARTS*/", lib)
        .replace("/*BOARD*/", (HERE / "board.js").read_text())
        .replace("/*DATA*/", text)
    )
    from html import escape

    content = (
        content.removesuffix("</html>\n")
        + "<pre hidden>"
        + escape(notices)
        + "</pre></html>\n"
    )
    reports = home / "reports"
    reports.mkdir(mode=0o700, exist_ok=True)
    out = reports / "analytics.html"
    with tempfile.NamedTemporaryFile(
        mode="w", dir=reports, encoding="utf-8", delete=False
    ) as f:
        f.write(content)
    os.replace(f.name, out)
    return dict(
        path=str(out),
        snapshots=len(payload["series"]),
        works=len(payload["works"]),
        checkpoints=len(payload["tracking"]),
        benchmark_runs=len(payload["benchmarks"]),
        group_summaries=len(payload["group_summaries"]),
    )
