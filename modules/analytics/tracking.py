"""Account-scoped checkpoints. V3 percentile weights adapted from TzFilm-Douyin-Tool (MIT)."""

import hashlib
import re
from collections import Counter
from datetime import datetime
from statistics import median
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Shanghai")
TARGET_HOURS = 168
MIN_PEERS = 3


def now():
    return (
        datetime.now(ZONE).replace(tzinfo=None).isoformat(" ", timespec="microseconds")
    )


def parse(value):
    text = (
        str(value)
        .strip()
        .replace("年", "-")
        .replace("月", "-")
        .replace("日", " ")
        .replace("/", "-")
    )
    if not re.search(r"\d:\d\d", text):
        return None
    text = " ".join(text.split())
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                pass
        return None
    return t.astimezone(ZONE).replace(tzinfo=None) if t.tzinfo else t


def initialize(db):
    from .works import COLUMNS

    db.execute("CREATE TABLE IF NOT EXISTS video_stats(timestamp DATETIME,ctr REAL)")
    existing = {r[1] for r in db.execute("PRAGMA table_info(video_stats)")}
    cols = {k: v[1] for k, v in COLUMNS.items()}
    cols.update(video_id="TEXT", work_key="TEXT", identity_source="TEXT")
    for name, kind in cols.items():
        if name not in existing:
            db.execute(f"ALTER TABLE video_stats ADD COLUMN {name} {kind}")
    for sql in (
        "CREATE INDEX IF NOT EXISTS stats_time ON video_stats(timestamp)",
        "CREATE INDEX IF NOT EXISTS stats_work ON video_stats(work_key,timestamp)",
        """CREATE TABLE IF NOT EXISTS account_stats(
            timestamp TEXT PRIMARY KEY,total_fans INTEGER NOT NULL,today_new_fans INTEGER,source TEXT)""",
        """CREATE TABLE IF NOT EXISTS video_tracking_meta(
            work_key TEXT PRIMARY KEY,video_id TEXT,title TEXT,publish_date TEXT,tracking_started TEXT,
            baseline_plays INTEGER,tracking_active INTEGER,actual_7d INTEGER,actual_time TEXT)""",
        """CREATE TABLE IF NOT EXISTS video_tracking(
            work_key TEXT,checkpoint_time TEXT,hours_since_publish REAL,plays INTEGER,
            likes INTEGER,comments INTEGER,shares INTEGER,favorites INTEGER,ctr5s REAL,
            avg_duration_sec REAL,engagement_rate REAL,plays_per_hour REAL,cumulative_growth INTEGER,
            predicted_final_plays INTEGER,predicted_tier TEXT,confidence REAL,peer_count INTEGER,
            cohort_ratio REAL,calibration REAL,absolute_pct_error REAL,
            PRIMARY KEY(work_key,checkpoint_time))""",
        "CREATE INDEX IF NOT EXISTS age_idx ON video_tracking(hours_since_publish)",
        "CREATE INDEX IF NOT EXISTS actual_idx ON video_tracking_meta(actual_time)",
    ):
        db.execute(sql)


def record_fans(db, total, at, source):
    if type(total) is not int or total < 0:
        raise ValueError("只接受已核实的非负整数总粉丝数")
    last = db.execute("SELECT max(timestamp) FROM account_stats").fetchone()[0]
    if last and last >= at:
        raise ValueError("粉丝快照时间须递增")
    start = parse(at).date()
    prev = db.execute(
        "SELECT timestamp,total_fans FROM account_stats WHERE timestamp < ? ORDER BY timestamp DESC LIMIT 1",
        (str(start),),
    ).fetchone()
    if not prev or (start - parse(prev[0]).date()).days != 1:
        prev = db.execute(
            "SELECT timestamp,total_fans FROM account_stats WHERE timestamp >= ? ORDER BY timestamp LIMIT 1",
            (str(start),),
        ).fetchone()
    delta = total - prev[1] if prev else None
    db.execute("INSERT INTO account_stats VALUES(?,?,?,?)", (at, total, delta, source))
    return dict(total_fans=total, today_new_fans=delta)


def video_id(cells):
    ids = set()
    for key in (
        "作品id",
        "视频id",
        "item_id",
        "aweme_id",
        "作品编号",
        "作品链接",
        "视频链接",
    ):
        val = cells.get(key)
        if val is None or isinstance(val, float):
            continue
        if isinstance(val, int) and val >= 10**15:  # Excel may round long numbers.
            continue
        match = re.fullmatch(
            r"(?:https://(?:www\.)?douyin\.com/(?:video|note)/)?([1-9]\d{0,29})/?(?:[?#].*)?",
            str(val).strip(),
        )
        if match:
            ids.add(match[1])
    if len(ids) > 1:
        raise ValueError("作品 ID 与链接不一致")
    return next(iter(ids), None)


def identify(rows):
    for v in rows:
        pub = parse(v["publish_date"])
        if v.get("video_id"):
            key, source = "id:" + v["video_id"], "platform"
        elif pub:
            basis = pub.isoformat() + "\n" + v["title"]
            key, source = (
                "local:" + hashlib.sha256(basis.encode()).hexdigest(),
                "title_time",
            )
        else:
            key, source = None, "unknown"
        v.update(work_key=key, identity_source=source)
    counts = Counter(v["work_key"] for v in rows)
    for v in rows:
        if v["work_key"] and counts[v["work_key"]] > 1:
            if v.get("video_id"):
                raise ValueError("同一批次出现重复作品 ID")
            v.update(work_key=None, identity_source="ambiguous")


def modifier(value, peers, weights):
    data = [p for p in peers if p is not None]
    if value is None or len(data) < 2:
        return 1
    rank = sum((v < value) + 0.5 * (v == value) for v in data) / len(data)
    return weights[min(4, int(rank * 5))]


def tier(plays):
    for n, name in [
        (100000, "10万以上"),
        (50000, "5–10万"),
        (20000, "2–5万"),
        (10000, "1–2万"),
    ]:
        if plays >= n:
            return name
    return "不足1万"


def forecast(db, key, at, hours, plays, quality):
    window = min(1.0, max(0.25, hours * 0.15))
    # Only observations available *before* this checkpoint. One nearest match per work.
    candidates = db.execute(
        """
        SELECT t.work_key,t.plays,m.actual_7d,t.ctr5s,t.engagement_rate,t.avg_duration_sec,
               t.predicted_final_plays,t.calibration
        FROM video_tracking t JOIN video_tracking_meta m USING(work_key)
        WHERE t.work_key<>? AND m.actual_time<? AND t.checkpoint_time<? AND t.plays>0
          AND m.actual_7d>=t.plays AND t.hours_since_publish BETWEEN ? AND ?
        ORDER BY abs(t.hours_since_publish-?),t.checkpoint_time""",
        (key, at, at, hours - window, hours + window, hours),
    )
    chosen = {}
    for row in candidates:
        chosen.setdefault(row[0], row)
    peers = list(chosen.values())
    if len(peers) < MIN_PEERS or plays <= 0:
        return None, None, None, len(peers), None, None
    ratio = median(p[2] / p[1] for p in peers)
    adjustments = [p[2] * p[7] / p[6] for p in peers if p[6] and p[7]]
    calibration = (
        max(0.75, min(1.25, median(adjustments))) if len(adjustments) >= 3 else 1.0
    )
    factor = ratio * calibration
    for i, value in enumerate(quality):
        weights = (0.75, 0.9, 1, 1.1, 1.2) if i == 2 else (0.65, 0.85, 1, 1.1, 1.25)
        factor *= modifier(value, [p[3 + i] for p in peers], weights)
    estimate = max(plays, round(plays * factor))
    base = next(
        score
        for cutoff, score in [
            (2, 0.25),
            (4, 0.4),
            (8, 0.55),
            (12, 0.7),
            (24, 0.8),
            (25, 0.9),
        ]
        if hours < cutoff
    )
    confidence = min(0.92, base + min(0.1, len(peers) * 0.02))
    return (
        estimate,
        tier(estimate),
        round(confidence, 2),
        len(peers),
        ratio,
        calibration,
    )


def checkpoint(db, v, at):
    pub, key, plays = parse(v["publish_date"]), v["work_key"], v.get("plays")
    if not key or pub is None or plays is None or plays < 0:
        return
    hours = (parse(at) - pub).total_seconds() / 3600
    if hours < 0:
        return
    meta = db.execute(
        "SELECT publish_date,baseline_plays,tracking_active,actual_time FROM video_tracking_meta WHERE work_key=?",
        (key,),
    ).fetchone()
    if not meta and hours > 24:
        return
    if meta and parse(meta[0]) != pub:
        return
    if not meta:
        db.execute(
            "INSERT INTO video_tracking_meta VALUES(?,?,?,?,?,?,1,NULL,NULL)",
            (key, v.get("video_id"), v["title"], pub.isoformat(" "), at, plays),
        )
    else:
        db.execute(
            "UPDATE video_tracking_meta SET title=? WHERE work_key=?", (v["title"], key)
        )
        if TARGET_HOURS <= hours < TARGET_HOURS + 24 and not meta[3]:
            db.execute(
                "UPDATE video_tracking_meta SET actual_7d=?,actual_time=? WHERE work_key=?",
                (plays, at, key),
            )
            db.execute(
                """UPDATE video_tracking SET absolute_pct_error=100.0*abs(predicted_final_plays-?)/nullif(?,0)
                          WHERE work_key=?""",
                (plays, plays, key),
            )
        if not meta[2] or hours > 24:
            return
    prev = db.execute(
        "SELECT checkpoint_time,plays FROM video_tracking WHERE work_key=? ORDER BY checkpoint_time DESC LIMIT 1",
        (key,),
    ).fetchone()
    if prev and prev[0] >= at:
        return
    speed = (
        (plays - prev[1]) * 3600 / (parse(at) - parse(prev[0])).total_seconds()
        if prev
        else None
    )
    counts = [v.get(k) for k in ("likes", "comments", "shares")]
    engagement = 100 * sum(counts) / plays if plays and None not in counts else None
    quality = (v.get("finish_5s_rate"), engagement, v.get("avg_duration_sec"))
    result = forecast(db, key, at, hours, plays, quality)
    db.execute(
        "INSERT INTO video_tracking VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
        (
            key,
            at,
            hours,
            plays,
            *counts,
            v.get("favorites"),
            quality[0],
            quality[2],
            engagement,
            speed,
            plays - meta[1] if meta else 0,
            *result,
        ),
    )


def expire(db, at):
    db.execute(
        """UPDATE video_tracking_meta SET tracking_active=0
                  WHERE tracking_active=1 AND julianday(?)-julianday(publish_date)>=1""",
        (at,),
    )


def summary(db):
    result = db.execute("""SELECT count(DISTINCT work_key),count(*),avg(absolute_pct_error)
                           FROM video_tracking WHERE absolute_pct_error IS NOT NULL""").fetchone()
    latest = db.execute("""SELECT m.title,m.video_id,m.tracking_active,m.actual_7d,t.* FROM video_tracking t
                           JOIN video_tracking_meta m USING(work_key) WHERE checkpoint_time=(
                           SELECT max(checkpoint_time) FROM video_tracking WHERE work_key=t.work_key)
                           ORDER BY checkpoint_time DESC LIMIT 100""")
    return dict(
        evaluated_works=result[0],
        evaluated_points=result[1],
        mape=result[2],
        latest=[dict(r) for r in latest],
    )


def backtest(source):
    """Walk snapshots forward in memory without editing historical or live observations."""
    import sqlite3
    from contextlib import closing
    from itertools import groupby

    with closing(sqlite3.connect(":memory:")) as sim:
        sim.row_factory = sqlite3.Row
        initialize(sim)
        query = source.execute("""SELECT * FROM video_stats
                                  WHERE julianday(timestamp) IS NOT NULL ORDER BY timestamp,rowid""")
        batches = 0
        for stamp, batch in groupby(query, lambda r: r["timestamp"]):
            if parse(stamp) is None:
                continue
            rows = [dict(r) for r in batch if r["title"] and r["publish_date"]]
            identify(rows)
            for row in rows:
                if row["finish_5s_rate"] is None:
                    row["finish_5s_rate"] = row["ctr"]
                checkpoint(sim, row, stamp)
            expire(sim, stamp)
            batches += 1
        scored = summary(sim)
        scored.pop("latest")
        bins = sim.execute("""SELECT CASE WHEN hours_since_publish<2 THEN '0–2h'
                       WHEN hours_since_publish<6 THEN '2–6h'
                       WHEN hours_since_publish<12 THEN '6–12h' ELSE '12–24h' END AS period,
                       count(*) AS points,avg(absolute_pct_error) AS mape
                       FROM video_tracking WHERE absolute_pct_error IS NOT NULL
                       GROUP BY period ORDER BY min(hours_since_publish)""")
        return dict(snapshots=batches, periods=[dict(r) for r in bins], **scored)
