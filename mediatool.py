"""Local CLI for the independent edition. No browser action on startup."""
from contextlib import closing
import argparse
import datetime as dt
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo
from core.storage import folder, open_db, dump, put, setting
from modules.group_digest import commands as group_reports
from modules.group_digest.summary import store

ZONE = ZoneInfo("Asia/Shanghai")
GREET = re.compile(
    r"(你好呀?|您好呀?|哈[喽啰罗]|嗨|hi|hello|halo|在吗|早上好|晚上好)[!！?？。~～\s]*",
    re.I,
)
ASK = re.compile(
    r"求|想要|需要|想看|哪里|在哪|怎么|发[给我一下份]|有没有|领取|可以.{0,6}给"
)
NEGATE = re.compile(r"不[想需要用]|别发|不要|不用|不必|不求")


def norm(s):
    return unicodedata.normalize("NFKC", s).strip().lower()


def classify(message, rules):
    msg = norm(message)
    if NEGATE.search(msg):
        return None
    greeting = bool(GREET.fullmatch(msg))
    hits = []
    for rule in rules:
        if not rule["enabled"]:
            continue
        if rule["kind"] == "问候":
            if greeting:
                hits.append(rule)
            continue
        words = [
            norm(w) for w in re.split(r"[，,、;；\n|]", rule["keywords"]) if w.strip()
        ]
        if any(w == msg or (w in msg and ASK.search(msg)) for w in words):
            hits.append(rule)
    return hits[0] if len(hits) == 1 else None


def connect(root, account):
    db = open_db(folder(root, account), "engagement")
    db.executescript("""
        create table if not exists settings(key text primary key,value text not null);
        create table if not exists replies(peer text,rule text,ticket text unique,status text,
            primary key(peer,rule));
        create table if not exists events(id text primary key,decision text not null);
        create table if not exists outbox(id text primary key,tab text,body text,state text);
    """)
    defaults = dict(
        account=account,
        profile="",
        groups=[],
        mode="shadow",
        verified=False,
        baseline=time.time(),
        salt=secrets.token_hex(32),
        rules=[],
        base="",
        cursor=0,
        private_verified=False,
        acl="",
        seed_pending=False,
        table_ids={},
        platform_authorized=False,
        group_family="",
        test_peer="",
        test_text="",
        lease=None,
    )
    with db:
        for k, v in defaults.items():
            db.execute("insert or ignore into settings values (?,?)", (k, dump(v)))
    if setting(db,"account") != account:
        raise ValueError("账号不一致")
    return db


def digest(db, *parts):
    return hmac.new(
        bytes.fromhex(setting(db, "salt")), dump(parts).encode(), hashlib.sha256
    ).hexdigest()


def enqueue(db, key, tab, fields):
    db.execute(
        """insert into outbox values (?,?,?,'new') on conflict(id) do update set
        state=case when body=excluded.body then state when state='uncertain' then state else 'new' end,
        body=excluded.body""",
        (key, tab, dump({"业务键": key, **fields})),
    )


def process(db, ev, reserve=False, test=False):
    if (
        ev["account"] != setting(db, "account")
        or ev["direction"] != "inbound"
        or ev["type"] != "dm"
    ):
        raise ValueError("身份、方向或会话类型不符")
    if not ev["peer_id"].strip() or not ev["message_id"].strip():
        raise ValueError("缺少稳定会话或消息标识")
    at = dt.datetime.fromisoformat(ev["time"])
    if not at.tzinfo or at.timestamp() > time.time() + 30:
        raise ValueError("时间不可靠")
    peer = digest(db, "person", ev["peer_id"])
    mid = digest(db, peer, ev["message_id"])
    if at.timestamp() < setting(db, "baseline"):
        return {"action": "historical"}
    old = db.execute("select decision from events where id=?", (mid,)).fetchone()
    if old:
        return {"action": "processed", "decision": old[0]}
    rules = [r for r in setting(db, "rules") if at.timestamp() >= r["since"]]
    rule = classify(ev["text"], rules)
    if not rule:
        topic = (
            "关键词重叠或需要人工判断"
            if ASK.search(ev["text"])
            else "普通咨询，内容待人工核对"
        )
        # Agent supplies an abstract intent label; only a bounded taxonomy leaves the device.
        label = ev.get("intent")
        if label in (
            "教程需求",
            "模板需求",
            "资料索取",
            "商务合作",
            "使用反馈",
            "技术问题",
            "其他咨询",
        ):
            topic = label
        enqueue(
            db,
            mid,
            "待处理私信",
            {
                "时间": at.astimezone(ZONE).isoformat(),
                "会话编号": peer[:16],
                "诉求摘要": topic,
                "处理状态": "待处理",
            },
        )
        db.execute("insert into events values (?,?)", (mid, "人工"))
        return {"action": "manual", "peer": peer[:16], "summary": topic}
    rid = "greeting" if rule["kind"] == "问候" else rule["id"]
    prior = db.execute(
        "select status from replies where peer=? and rule=?", (peer, rid)
    ).fetchone()
    if prior:
        return {"action": "skip", "status": prior[0]}
    result = {
        "action": "preview",
        "peer": peer[:16],
        "rule": rid,
        "reply": rule["reply"],
    }
    if reserve:
        raise ValueError("仅支持预览，发送需单条人工确认")
    return result


def status(db):
    return {
        k: setting(db, k)
        for k in (
            "account",
            "profile",
            "groups",
            "group_family",
            "platform_authorized",
            "mode",
            "verified",
            "baseline",
            "cursor",
            "private_verified",
        )
    } | {
        "scheduled_enabled": setting(db,"mode") == "scheduled",
        "rule_count": len(setting(db, "rules")),
        "outbox": dict(db.execute("select state,count(*) from outbox group by state")),
    }


def configure(db, p):
    groups = p["groups"]
    profile = p["profile"]
    if not isinstance(profile, str) or not profile.strip() or profile == "YOUR_EGO_PROFILE":
        raise ValueError("请填写专用浏览器配置名")
    if not isinstance(groups, list) or not all(isinstance(g, str) and g.strip() for g in groups):
        raise ValueError("群白名单无效")
    put(db, "profile", profile)
    put(db, "groups", list(dict.fromkeys(groups)))
    if "rules" in p:
        rules = []
        for i, row in enumerate(p["rules"]):
            if not all(isinstance(row[k], str) and row[k].strip() for k in ("kind","reply","keywords")):
                raise ValueError("本地规则需包含类别、文案和关键词")
            rules.append(dict(kind=row["kind"], reply=row["reply"], keywords=row["keywords"],
                              enabled=row.get("enabled", True) is True, id=f"local-{i}", since=time.time()))
        put(db, "rules", rules)


def group_db(home):
    archive = open_db(home, "group_digest")
    archive.execute("CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, tab TEXT, body TEXT, state TEXT)")
    return archive


def report_dashboard(home, days):
    from modules.analytics import tracking
    from modules.analytics.dashboard import export
    with closing(open_db(home, "analytics")) as analytics, analytics:
        tracking.initialize(analytics)
        tracking.expire(analytics, tracking.now())
        return export(analytics, home, days)


def dispatch(a, home, db, groups, p):
    cmd = a.action
    if cmd == "configure":
        configure(db, p)
    elif cmd == "status":
        return status(db) | {"group_queue": dict(groups.execute("SELECT state,count(*) FROM outbox GROUP BY state"))}
    elif cmd == "begin-run":
        lease = setting(db, "lease")
        if lease and lease["until"] > time.time():
            raise ValueError("账号任务正在运行")
        lease = {"id": secrets.token_hex(16), "until": time.time()+900}
        put(db, "lease", lease)
        return lease
    elif cmd == "end-run":
        lease = setting(db, "lease")
        if not lease or lease["id"] != p["id"]:
            raise ValueError("任务锁不匹配")
        put(db, "lease", None)
    elif cmd == "pause":
        from modules.engagement.reply_once import event
        put(db, "mode", "shadow")
        put(db, "scheduled_policy", {})
        for row in db.execute("SELECT ticket FROM single_replies WHERE state='reserved'").fetchall():
            event(db, row[0], "cancelled", "pause")
        db.execute("UPDATE single_replies SET state='cancelled' WHERE state='reserved'")
    elif cmd == "group":
        with groups:
            return store(groups, p, a.account, setting(db,"groups"), setting(db,"group_family"),
                         lambda g,d,t: digest(db,g,d,norm(t)), enqueue, group_reports.config(db)["focus"])
    elif cmd == "preview":
        return process(db, p)
    elif cmd == "trends":
        with closing(open_db(home,"analytics")) as analytics:
            return {"snapshots": [dict(row) for row in analytics.execute(
                "SELECT timestamp,count(*) AS works,sum(plays) AS plays,sum(likes) AS likes,"
                "sum(comments) AS comments FROM video_stats GROUP BY timestamp ORDER BY timestamp DESC LIMIT 2")]}
    elif cmd in ("setup-base","private-verified","sync-rules","flush","flush-groups"):
        from integrations.feishu import tables
        if cmd == "setup-base":
            return tables.setup(db)
        if cmd == "private-verified":
            if not (p["base"] and p["base"] == setting(db,"base") and p["link_access"] == "closed"
                    and p["collaborators_checked"] is True):
                raise ValueError("须核对当前 Base 的分享权限和协作者")
            put(db, "acl", dump(tables.privacy(db)))
            put(db, "private_verified", True)
        elif cmd == "sync-rules":
            if not setting(db,"private_verified") or dump(tables.privacy(db)) != setting(db,"acl"):
                raise ValueError("需重新核验飞书权限")
            return tables.sync_rules(db)
        else:
            return tables.flush(db, groups if cmd == "flush-groups" else db)
    else:
        raise ValueError("未知动作")
    return {"ok": True}


def main():
    from modules.engagement.reply_once import schema
    from modules.benchmark.batch import init
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account")
    parser.add_argument("--data-root",type=Path)
    parser.add_argument("--space-id",type=int)
    parser.add_argument("--days",type=int,choices=(0,7,30,90),default=30)
    parser.add_argument("action", choices=("group-report-plan group-report-config group-report-status group-report-cycle group-report-word group-report-send mobile-card mobile-serve mobile-dashboard mobile-sync mobile-create mobile-bind mobile-disable mobile-status mobile-cycle mobile-bind-chat cli-check cli-connect cli-status cli-disconnect status configure works trends fans tracking backtest dashboard preview begin-run end-run pause "
                        "group setup-base private-verified sync-rules flush flush-groups").split())
    parser.add_argument("--collect", action="store_true", help="mobile-cycle 先采集新作品")
    parser.add_argument("--push-card", action="store_true", help="定时采集成功后发送已绑定的私聊卡片，或恢复待推送批次")
    parser.add_argument("--daily", action="store_true", help="按北京时间合并同一天的定时采集推送")
    parser.add_argument("--date", type=dt.date.fromisoformat)
    parser.add_argument("--group", action="append", help="按需导出的授权群，可重复")
    parser.add_argument("--focus", action="append", help="本次归档使用的关注重点，可重复")
    a = parser.parse_args()
    if (a.group or a.focus) and a.action not in ("group-report-word", "group-report-send"):
        parser.error("--group 和 --focus 仅用于按需导出或投递群日报")
    if a.date and a.action not in ("group-report-status","group-report-cycle","group-report-word","group-report-send"):
        parser.error("--date 仅用于按日期处理群日报")
    if a.daily and not (a.action == "mobile-cycle" and a.collect and a.push_card):
        parser.error("--daily 需要 mobile-cycle --collect --push-card")
    if a.push_card and a.action != "mobile-cycle":
        parser.error("--push-card 仅用于 mobile-cycle")
    if a.collect and a.action != "mobile-cycle":
        parser.error("--collect 仅用于 mobile-cycle")
    if a.space_id is not None and a.action not in ("works", "mobile-cycle"):
        parser.error("--space-id 仅适用于 works 或 mobile-cycle")
    if a.action == "cli-check":
        from integrations.douyin_cli.adapter import locate, probe
        print(dump(probe(locate())))
        return 0
    if not a.account or a.data_root is None:
        parser.error("请指定 --account 和 --data-root")
    home = folder(a.data_root, a.account)
    if a.action == "mobile-serve":
        try:
            from integrations.feishu.mobile_web import serve
            serve(home)
        except ModuleNotFoundError as error:
            if error.name not in ("flask", "waitress"):
                raise
            parser.error("私有网页版需要在当前环境安装 requirements-mobile-web.txt")
        return 0
    if a.action.startswith("mobile-"):
        from modules.analytics.mobile_commands import dispatch as mobile_dispatch
        print(dump(mobile_dispatch(a, home)))
        return 0
    with (home/"operations.lock").open("a") as lock, closing(connect(a.data_root,a.account)) as db:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if a.action in ("cli-connect", "cli-status", "cli-disconnect"):
            from integrations.douyin_cli.adapter import manage
            payload = json.load(sys.stdin) if a.action == "cli-connect" else None
            with db:
                result = manage(db, a.action, payload)
            print(dump(result))
            return 0
        schema(db)
        if a.action.startswith("group-report-"):
            with db:
                if a.action == "group-report-config":
                    result = group_reports.configure(db, home, json.load(sys.stdin))
                elif a.action == "group-report-plan":
                    result = group_reports.schedule_plan(home, a.data_root, db, Path(__file__).resolve())
                else:
                    with closing(group_db(home)) as archive, archive:
                        result = group_reports.run(a.action, db, archive, home, a.date,
                                                   lambda: report_dashboard(home, a.days), a.group, a.focus)
            print(dump(result))
            return 0
        if a.action == "works":
            from modules.analytics.works import run
            if not setting(db,"profile"):
                raise ValueError("请先 configure")
            return run(a.account, setting(db,"profile"), home, a.space_id)
        if a.action in ("configure","trends","fans","tracking","backtest","dashboard"):
            from modules.analytics import tracking
            with closing(open_db(home,"analytics")) as analytics, analytics:
                analytics.execute("BEGIN IMMEDIATE")
                tracking.initialize(analytics)
                if a.action == "backtest":
                    print(dump(tracking.backtest(analytics)))
                    return 0
                if a.action == "fans":
                    payload=json.load(sys.stdin)
                    if payload.get("account") != a.account or payload.get("identity_checked") is not True:
                        raise ValueError("先核对本人账号和粉丝总数")
                    print(dump(tracking.record_fans(analytics,payload["total_fans"],tracking.now(),"verified")))
                    return 0
                if a.action in ("tracking","dashboard"):
                    tracking.expire(analytics,tracking.now())
                    if a.action == "tracking":
                        print(dump(tracking.summary(analytics)))
                    else:
                        from modules.analytics.dashboard import export
                        print(dump(export(analytics,home,a.days)))
                    return 0
            if a.action == "configure":
                with closing(open_db(home,"benchmark")) as benchmark:
                    init(benchmark)
        p = json.load(sys.stdin) if a.action in ("configure","end-run","group","preview","private-verified") else {}
        with closing(group_db(home)) as groups, db:
            db.execute("BEGIN IMMEDIATE")
            result = dispatch(a,home,db,groups,p)
        print(dump(result))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error, OSError) as exc:
        sys.exit(str(exc))
