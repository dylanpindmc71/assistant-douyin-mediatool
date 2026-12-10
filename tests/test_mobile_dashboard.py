import base64
import datetime as dt
import hashlib
import json
from io import BytesIO
from importlib.util import find_spec
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import mediatool as m
from core.storage import open_db
from modules.analytics import mobile, mobile_view, mobile_commands as commands, tracking
from modules.benchmark import batch
from modules.engagement import engagement
from integrations.feishu import mobile as cloud, tables


class FakeBase:
    """In-memory transport for the same shortcuts the dedicated publisher uses."""

    def __init__(self, name):
        self.title = name
        self.schemas = {}
        self.rows = {}
        self.dashboards = {}
        self.blocks = {}
        self.calls = []
        self.lost = False

    def call(self, op, *args):
        self.calls.append(op)
        arg = dict(zip(args[::2], args[1::2], strict=True))
        name = arg.get("--name")
        table = arg.get("--table-id")
        if op == "base-get":
            return {"base": {"name": self.title}}
        if op == "table-list":
            return {"tables": [{"table_id": n, "name": n} for n in self.schemas]}
        if op == "table-create":
            self.schemas[name] = json.loads(arg["--fields"])
            self.rows[name] = {}
            return {"table_id": name}
        if op == "field-list":
            return {"fields": self.schemas[table]}
        if op == "record-list":
            rows = list(self.rows[table].items())
            offset, limit = int(arg["--offset"]), int(arg["--limit"])
            return {
                "records": [
                    {"record_id": k, "fields": v}
                    for k, v in rows[offset : offset + limit]
                ],
                "has_more": len(rows) > offset + limit,
            }
        if op == "record-upsert":
            fields = json.loads(arg["--json"])
            rid = arg.get("--record-id") or "rec" + str(len(self.rows[table]) + 1)
            self.rows[table].setdefault(rid, {}).update(fields)
            if self.lost:
                self.lost = False
                raise RuntimeError("lost ack")
            return {"record_id": rid}
        if op == "dashboard-list":
            return {"dashboards": list(self.dashboards.values())}
        if op == "dashboard-create":
            self.dashboards[name] = {"name": name, "dashboard_id": "dash"}
            return self.dashboards[name]
        if op == "dashboard-block-list":
            return {"blocks": list(self.blocks.values())}
        if op == "dashboard-block-create":
            self.blocks[name] = {
                "block_id": name,
                "name": name,
                "type": arg["--type"],
                "data_config": json.loads(arg["--data-config"]),
            }
            return self.blocks[name]
        if op == "dashboard-block-get":
            return self.blocks[arg["--block-id"]]
        if op == "dashboard-block-update":
            self.blocks[arg["--block-id"]]["data_config"] = json.loads(
                arg["--data-config"]
            )
            return {"updated": True}
        raise AssertionError(op)


class Mobile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = m.folder(self.root, "fixture")
        self.now = dt.datetime(2026, 9, 10, 12)
        with closing(m.connect(self.root, self.home.name)) as db, db:
            m.put(db, "profile", "test")
            m.put(db, "groups", ["群A"])
            m.put(db, "baseline", 0)
            m.put(
                db,
                "rules",
                [
                    dict(
                        kind="问候",
                        enabled=True,
                        since=0,
                        id="r",
                        keywords="",
                        reply="hi",
                    )
                ],
            )
            engagement.schema(db)
        with closing(open_db(self.home, "analytics")) as db, db:
            tracking.initialize(db)
            for day, hour, n in [
                (3, 7, 94),
                (4, 9, 96),
                (8, 11, 99),
                (9, 9, 101),
                (9, 12, 100),
                (10, 9, 110),
            ]:
                tracking.record_fans(
                    db, n, f"2026-09-{day:02} {hour:02}:00:00", "verified"
                )
            for day, entries in [
                (8, [("a", "示例", 100), ("old", "重现", 32)]),
                (9, [("a", "示例", 108), ("b", "另一个", 120)]),
                (
                    10,
                    [
                        ("a", "示例", 130),
                        ("b", "另一个", 116),
                        ("old", "重现", 51),
                        (None, "<script>unsafe()</script>", 99999),
                    ],
                ),
            ]:
                for key, title, plays in entries:
                    db.execute(
                        "INSERT INTO video_stats(timestamp,work_key,title,plays,publish_date,likes,comments,shares,ctr) VALUES(?,?,?,?,?,?,?,?,?)",
                        (
                            f"2026-09-{day:02} 08:00:00",
                            key,
                            title,
                            plays,
                            "2026-09-01",
                            2,
                            1,
                            0,
                            50,
                        ),
                    )
        with closing(m.open_db(self.home, "group_digest")) as db, db:
            db.execute("CREATE TABLE outbox(id TEXT PRIMARY KEY, tab TEXT, body TEXT, state TEXT)")
            for i, g in enumerate(("群A", "越界群")):
                m.enqueue(
                    db,
                    str(i),
                    "群聊摘要",
                    {
                        "群": g,
                        "日期": "2026-09-10",
                        "话题": "工具",
                        "摘要": "操作经验 @Member https://example.org",
                        "覆盖": "部分",
                        "证据": "PRIVATE EVIDENCE",
                    },
                )
        with closing(open_db(self.home, "benchmark")) as db, db:
            batch.init(db)
            for i, pub in enumerate(("2026-09-08", None, "2026-09-07")):
                db.execute(
                    "INSERT INTO benchmark_runs VALUES(?,?,?,?,?,?,?,?)",
                    (
                        str(i),
                        "https://example.org/test",
                        f"2026-09-{i + 8:02}T09:00:00+08:00",
                        "handle",
                        "公开账号",
                        "end",
                        10,
                        None,
                    ),
                )
                db.execute(
                    "INSERT INTO benchmark_items VALUES(?,?,?)",
                    (
                        str(i),
                        str(i),
                        json.dumps(
                            dict(
                                id=str(i),
                                kind="video",
                                title=f"主题{i}",
                                published_at=pub,
                            ),
                            ensure_ascii=False,
                        ),
                    ),
                )
        self.api = FakeBase(cloud.base_title(self.home.name))

    def project(self):
        return mobile.build(self.home, self.now)

    @unittest.skipUnless(
        find_spec("PIL") and sys.platform == "darwin",
        "本机卡片出图需要 macOS 和 Pillow",
    )
    def test_mobile_card_package(self):
        from integrations.feishu.mobile_card import compose, export
        from PIL import Image

        data = self.project()
        with patch.object(tables, "base", side_effect=AssertionError):
            run = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(commands.ENTRY),
                    "--data-root",
                    str(self.root),
                    "--account",
                    self.home.name,
                    "mobile-card",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
        destination = Path(json.loads(run.stdout)["path"])
        self.assertEqual(
            {p.name for p in destination.iterdir()},
            {"card.json", "fans.png", "rank.png"},
        )
        rendered = compose(data)
        elements = rendered["body"]["elements"][0]["columns"][0]["elements"]
        self.assertEqual(
            [element["expanded"] for element in elements[-2:]], [False, False]
        )
        self.assertEqual(elements[2]["img_key"], "{{fans_image_key}}")
        self.assertEqual(len(elements[-2]["elements"]), len(data["works"]))
        detail = json.dumps(elements[-2], ensure_ascii=False)
        for token in (
            "cus-accent",
            "cus-pink",
            "cus-purple",
            "cus-blue",
            "&lt;script&gt;",
        ):
            self.assertIn(token, detail)
        data.update(
            top=[],
            works=[],
            groups=[],
            gaps=[],
            benchmarks=[],
            last_fan=None,
            stamps=[],
        )
        for row in data["fans"]:
            row["total"] = row["delta"] = None
        empty = Path(export(self.home, data)["path"])
        self.assertNotEqual(empty, destination)
        self.assertIn("暂无作品快照", (empty / "card.json").read_text())
        for name in ("fans.png", "rank.png"):
            with Image.open(empty / name) as image:
                image.verify()

    def test_phone_chart_labels_preserve_source_titles(self):
        data = self.project()
        ranked = data["top"][0]
        original = "小镇建筑游览指南 " + "步行路线" * 8 + " #建筑 #城市"
        ranked["title"] = original
        row = next(
            r
            for r in cloud.materialize(data)[cloud.WORKS]
            if r["业务键"] == "work:" + ranked["key"]
        )
        self.assertEqual(row["作品"], original)
        self.assertLessEqual(len(row["榜单标签"]), len("01 · ") + 10)
        self.assertTrue(row["榜单标签"].endswith("…"))
        self.assertEqual(
            cloud.short_title("第一次试种，第二次开花 #花园", 32),
            "第一次试种，第二次开花",
        )
        self.assertEqual(cloud.short_title("#示例 #攻略", 10), "#示例")
        self.assertEqual(cloud.short_title("", 10), "无标题")

    def test_native_phone_copy_with_unknowns_and_local_time(self):
        data = self.project()
        data["groups"] = []
        data["benchmarks"][0].update(
            published=None, collected="2026-12-08T02:59:07.435020+00:00"
        )
        content = {
            title: config["text"]
            for title, kind, config in cloud.blocks(data)
            if kind == "text"
        }
        overview = content["粉丝概览"]
        self.assertIn("日期　粉丝　净增", overview)
        for row in data["fans"]:
            self.assertIn(cloud.mobile_date(row["date"]) + "　", overview)
        self.assertNotIn("\n\n", overview)
        self.assertIn("—", overview)
        self.assertIn("**群聊讨论重点 · 今昨日报**", content["群聊讨论重点 · 今昨日报"])
        benchmark = content["对标账号最新作品主题"]
        self.assertIn("发布日期未知 · 采集 12/08 10:59", benchmark)
        self.assertNotIn("435020", benchmark)
        self.assertEqual(cloud.mobile_date("2026-12-08"), "12/08")

    def private_app(self):
        from integrations.feishu.mobile_web import create_app

        return create_app(
            self.home,
            {
                "MOBILE_WEB_ORIGIN": "https://board.test",
                "MOBILE_WEB_APP_ID": "cli_fixture",
                "MOBILE_WEB_APP_SECRET": "fixture-secret",
                "MOBILE_WEB_TENANT_KEY": "tenant",
                "MOBILE_WEB_OPEN_ID": "ou_fixture",
            },
        )

    @unittest.skipUnless(find_spec("flask"), "需要私有网页版可选依赖")
    def test_web_auth_and_live_database(self):
        from integrations.feishu import mobile_web as web

        client = self.private_app().test_client()
        origin = "https://board.test"
        with patch.object(web, "build", side_effect=AssertionError):
            entry = client.get("/", base_url=origin)
        self.assertEqual(entry.status_code, 302)
        self.assertEqual(entry.location.split("?")[0], web.AUTHORIZE)
        params = parse_qs(urlsplit(entry.location).query)
        self.assertEqual(params["redirect_uri"], [origin + web.CALLBACK])
        self.assertNotIn("fixture-secret", entry.location)
        self.assertIn("Secure", entry.headers["Set-Cookie"])
        self.assertIn("HttpOnly", entry.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax", entry.headers["Set-Cookie"])
        query = {"code": "fixture-code", "state": params["state"][0]}
        with patch.object(web, "build_opener") as opener:
            send = opener.return_value.open
            send.side_effect = [
                BytesIO(b'{"access_token":"fixture-access"}'),
                BytesIO(
                    b'{"code":0,"data":{"open_id":"ou_fixture","tenant_key":"tenant"}}'
                ),
            ]
            completed = client.get(web.CALLBACK, query_string=query, base_url=origin)
            token_request, user_request = [call.args[0] for call in send.call_args_list]
            self.assertEqual(token_request.full_url, web.TOKEN)
            payload = json.loads(token_request.data)
            challenge = base64.urlsafe_b64encode(
                hashlib.sha256(payload["code_verifier"].encode()).digest()
            )
            self.assertEqual(params["code_challenge"], [challenge.decode().rstrip("=")])
            self.assertEqual(
                user_request.get_header("Authorization"), "Bearer fixture-access"
            )
            self.assertEqual(user_request.full_url, web.USER_INFO)
        self.assertEqual(completed.location, "/")
        self.assertNotIn("fixture-access", completed.headers["Set-Cookie"])
        with patch.object(
            web, "build", side_effect=lambda home: mobile.build(home, self.now)
        ):
            page = client.get("/", base_url=origin)
            self.assertEqual(
                page.get_data(as_text=True), mobile_view.render(self.project())
            )
            self.assertIn("no-store", page.headers["Cache-Control"])
            with closing(open_db(self.home, "analytics")) as db, db:
                tracking.record_fans(db, 126, "2026-09-10 11:59:00", "verified")
            self.assertIn(
                'class="large">126<',
                client.get("/", base_url=origin).get_data(as_text=True),
            )
        self.assertEqual(
            client.get(web.CALLBACK, query_string=query, base_url=origin).status_code,
            403,
        )

    @unittest.skipUnless(find_spec("flask"), "需要私有网页版可选依赖")
    def test_web_denies_foreign_identity_state_and_unavailable_provider(self):
        from integrations.feishu import mobile_web as web

        client = self.private_app().test_client()
        origin = "https://board.test"

        def begin():
            return parse_qs(urlsplit(client.get("/", base_url=origin).location).query)[
                "state"
            ][0]

        def finish(state):
            return client.get(
                web.CALLBACK,
                query_string={"code": "fixture", "state": state},
                base_url=origin,
            )

        with patch.object(web, "build", side_effect=AssertionError):
            for identity in [("other", "ou_fixture"), ("tenant", "ou_other")]:
                with patch.object(web, "identify", return_value=identity):
                    self.assertEqual(finish(begin()).status_code, 403)
                    self.assertEqual(client.get("/", base_url=origin).status_code, 302)
            with patch.object(web, "identify", side_effect=AssertionError):
                begin()
                self.assertEqual(finish("unrelated").status_code, 403)
                with patch.object(web.time, "time", return_value=1000):
                    old = begin()
                self.assertEqual(finish(old).status_code, 403)
            with patch.object(web, "identify", side_effect=OSError("private error")):
                failed = finish(begin())
                self.assertEqual(failed.status_code, 502)
                self.assertNotIn("private error", failed.get_data(as_text=True))
            self.assertEqual(
                client.get("/reports/mobile.html", base_url=origin).status_code, 404
            )
            self.assertEqual(
                client.get("/", base_url="https://other.test").status_code, 400
            )

    def test_metrics_privacy_and_render(self):
        before = {
            p: hashlib.sha256(p.read_bytes()).digest()
            for p in self.home.rglob("*.sqlite3")
        }
        data = self.project()
        self.assertEqual(len(data["fans"]), 7)
        self.assertEqual(data["fans"][-1]["delta"], 10)
        self.assertEqual(data["fans"][0]["delta"], 2)
        self.assertIsNone(data["fans"][1]["total"])
        self.assertIsNone(data["fans"][4]["delta"])
        self.assertEqual([w["delta"] for w in data["top"]], [22])
        self.assertIsNone(
            next(w for w in data["works"] if w["title"] == "重现")["delta"]
        )
        self.assertEqual(data["benchmarks"][0]["title"], "主题0")
        path = Path(mobile_view.export(self.home, data)["path"])
        text = path.read_text()
        self.assertEqual([p["群"] for p in data["groups"]], ["群A"])
        for excluded in (
            "PRIVATE EVIDENCE",
            "<script>unsafe()",
            "example.org",
            "@Member",
            "模拟数据",
        ):
            self.assertNotIn(excluded, text)
        self.assertIn("&lt;script&gt;", text)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            before, {p: hashlib.sha256(p.read_bytes()).digest() for p in before}
        )

    def test_gap_coverage(self):
        with closing(m.connect(self.root, "fixture")) as db, db:
            for i, (channel, body) in enumerate(
                [
                    ("comment", "求分镜模板 13800000000"),
                    ("dm", "你好"),
                    ("dm", "安卓导出在哪里"),
                ]
            ):
                payload = dict(
                    account="fixture",
                    profile="test",
                    channel=channel,
                    target_id=str(i),
                    peer_id="private-person",
                    video_id="123",
                    direction="inbound", inbound_checked=True,
                    nickname="PRIVATE",
                    original_text=body,
                    text="reply",
                    source_time="2026-09-10T08:00:00+08:00",
                )
                with patch(
                    "time.time",
                    return_value=self.now.replace(tzinfo=tracking.ZONE).timestamp(),
                ):
                    engagement.archive(db, payload)
                if i == 2:
                    m.process(
                        db,
                        payload
                        | dict(
                            type="dm",
                            message_id=str(i),
                            time=payload["source_time"],
                            text=body,
                        ),
                    )
        gaps = self.project()["gaps"]
        self.assertEqual(sum(r["dm"] + r["comment"] for r in gaps), 2)
        self.assertEqual({r["label"] for r in gaps}, {"分镜模板需求", "移动端导出问题"})
        self.assertNotIn("13800000000", str(gaps))
        with closing(m.connect(self.root, "fixture")) as db, db:
            m.put(db, "rules", [])
        self.assertTrue(any("待判定" in r["label"] for r in self.project()["gaps"]))

    def remote(self):
        self.enterContext(patch.object(tables, "base", side_effect=self.api.call))
        self.enterContext(patch.object(tables, "privacy_for_token", return_value=[]))
        state = {}
        self.bind(state)
        return state

    def bind(self, state):
        cloud.bind(
            self.home,
            state,
            lambda: None,
            dict(base_token="fixtureToken", members=[], collaborators_checked=True),
        )

    def test_repeat_publish_and_rollover(self):
        state = self.remote()
        data = self.project()
        first = cloud.publish(self.home, state, lambda: None, data)
        self.assertEqual(
            first["changed_records"], sum(map(len, cloud.materialize(data).values()))
        )
        self.assertEqual([b["type"] for b in self.api.blocks.values()].count("line"), 1)
        self.assertEqual([b["type"] for b in self.api.blocks.values()].count("bar"), 1)
        self.assertEqual(len(self.api.blocks), 7)
        again = cloud.publish(self.home, state, lambda: None, data)
        self.assertEqual((again["changed_blocks"], again["changed_records"]), (0, 0))
        later = mobile.build(self.home, self.now + dt.timedelta(days=3))
        self.assertTrue(later["stale"])
        cloud.publish(self.home, state, lambda: None, later)
        self.assertTrue(any(not r["本期"] for r in self.api.rows[cloud.FANS].values()))
        self.assertTrue(any(not r["本期"] for r in self.api.rows[cloud.NEWS].values()))
        self.assertIn(
            "超过 24 小时", self.api.blocks["粉丝概览"]["data_config"]["text"]
        )

    def test_ambiguous_create_restarts_from_durable_state(self):
        self.remote()
        with cloud.locked(self.home) as (state, save):
            self.bind(state)
            self.api.lost = True
            with self.assertRaises(RuntimeError):
                cloud.publish(self.home, state, save, self.project())
        with cloud.locked(self.home) as (state, save):
            self.assertTrue(state["pending"])
            cloud.publish(self.home, state, save, self.project())
            self.assertEqual(len(self.api.rows[cloud.FANS]), 7)
            self.assertEqual(state["pending"], [])

    def test_guard_before_all_writes(self):
        state = self.remote()
        data = self.project()
        self.api.calls.clear()
        for change in (dict(acl=[["bad"]]), dict(enabled=False)):
            with self.assertRaises(ValueError):
                cloud.publish(self.home, state | change, lambda: None, data)
        self.assertFalse(self.api.calls)
        state["pending"] = ["table/" + cloud.FANS]
        with self.assertRaisesRegex(ValueError, "回执不明"):
            cloud.publish(self.home, state, lambda: None, data)
        self.assertNotIn("table-create", self.api.calls)

    def test_create_then_bind_and_stop(self):
        state = {"account": "fixture"}
        with patch.object(
            tables, "base", return_value={"base": {"base_token": "fixtureToken"}}
        ) as call:
            self.assertFalse(cloud.create(self.home, state, lambda: None)["enabled"])
            self.assertEqual(
                cloud.create(self.home, state, lambda: None)["base_token"],
                "fixtureToken",
            )
            self.assertEqual(call.call_count, 1)
        with (
            patch.object(tables, "base", side_effect=self.api.call),
            patch.object(tables, "privacy_for_token", return_value=[]),
        ):
            self.bind(state)
        self.assertTrue(state["enabled"])
        with cloud.locked(self.home) as (stored, save):
            stored.update(state)
            save()
        commands.dispatch(SimpleNamespace(action="mobile-disable"), self.home)
        result = commands.dispatch(SimpleNamespace(action="mobile-status"), self.home)
        self.assertFalse(result["enabled"])

    def test_schema_and_duplicate_records_fail_closed(self):
        state = self.remote()
        data = self.project()
        cloud.publish(self.home, state, lambda: None, data)
        records = self.api.rows[cloud.FANS]
        records["duplicate"] = dict(next(iter(records.values())))
        self.api.calls.clear()
        with self.assertRaisesRegex(ValueError, "重复业务键"):
            cloud.publish(self.home, state, lambda: None, data)
        self.assertNotIn("record-upsert", self.api.calls)
        del records["duplicate"]
        self.api.schemas[cloud.FANS][2]["type"] = "text"
        with self.assertRaisesRegex(ValueError, "字段类型"):
            cloud.publish(self.home, state, lambda: None, data)

    def test_known_write_failure_leaves_local_report(self):
        self.remote()
        with cloud.locked(self.home) as (state, save):
            self.bind(state)
            save()
        args = SimpleNamespace(
            action="mobile-cycle", collect=False, space_id=None, days=30
        )
        with patch.object(cloud, "publish", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                commands.dispatch(args, self.home)
        for file in ("analytics.html", "mobile.html"):
            self.assertTrue((self.home / "reports" / file).is_file())
        status = commands.dispatch(SimpleNamespace(action="mobile-status"), self.home)
        self.assertEqual(status["last_error"]["kind"], "RuntimeError")
        self.assertIsNone(status["last_success"])

    def test_cli_cycle_offline_and_missing_source(self):
        def run(cmd):
            return subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(commands.ENTRY),
                    "--account",
                    "fixture",
                    "--data-root",
                    str(self.root),
                    cmd,
                ],
                text=True,
                capture_output=True,
                env={**os.environ, "PATH": str(self.root)},
            )

        result = run("mobile-cycle")
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertFalse(output["feishu"]["enabled"])
        for k in ("desktop", "mobile"):
            self.assertTrue(Path(output[k]["path"]).exists())
        self.assertFalse(json.loads(run("mobile-status").stdout)["enabled"])
        self.assertNotEqual(run("mobile-sync").returncode, 0)
        source = self.home / "benchmark.sqlite3"
        source.rename(self.home / "saved.sqlite3")
        self.assertNotEqual(run("mobile-dashboard").returncode, 0)
        self.assertFalse(source.exists())

    @unittest.skipUnless(find_spec("PIL") and sys.platform == "darwin", "本机出图需要 macOS 和 Pillow")
    def test_collection_card_retry(self):
        from integrations.feishu import card_delivery

        stamp = "2026-09-10 08:00:00"
        args = SimpleNamespace(action="mobile-cycle", collect=True, push_card=True, space_id=None, days=30)
        target = dict(chat_id="oc_fixture", app_id="cli_fixture", open_id="ou_fixture")
        with cloud.locked(self.home) as (state, save):
            state.update(account=self.home.name, card_target=target)
            save()
        captures, uploads, keys = [], [], []

        def collect(home, action, *options):
            if action == "works":
                captures.append(action)
            record = dict(account=home.name, works=4, captured_at=stamp) if action == "works" else {}
            return SimpleNamespace(returncode=0, stdout=json.dumps(record))

        def transport(args, directory=None):
            if args[0] == "auth":
                return dict(brand="feishu", verified=True, identity="user", appId=target["app_id"],
                            identities={"user": {"openId": target["open_id"]}})
            if args[1] == "images":
                name = args[-1].removeprefix("image=")
                self.assertTrue((directory / name).is_file())
                uploads.append(name)
                data = {"image_key": "img_" + name}
            else:
                self.assertEqual(args[args.index("--chat-id")+1], target["chat_id"])
                body = args[args.index("--content")+1]
                self.assertIn("img_rank.png", body)
                self.assertIn("img_fans.png", body)
                self.assertNotIn("PRIVATE EVIDENCE", body)
                keys.append(args[args.index("--idempotency-key")+1])
                if len(keys) == 1:
                    raise RuntimeError("lost ack")
                data = dict(chat_id=target["chat_id"], message_id="om_fixture")
            return dict(ok=True, identity="user", data=data)

        with patch.object(commands, "invoke", side_effect=collect), patch.object(card_delivery, "cli", side_effect=transport):
            with self.assertRaisesRegex(RuntimeError, "lost ack"):
                commands.dispatch(args, self.home)
            args.collect = False
            self.assertEqual(commands.dispatch(args, self.home)["card"]["message_id"], "om_fixture")
            self.assertEqual(commands.dispatch(args, self.home)["card"], "没有待推送批次")
            args.collect = True
            self.assertEqual(commands.dispatch(args, self.home)["card"]["batch"], stamp)
        self.assertEqual(len(captures), 2)
        self.assertEqual(uploads, ["fans.png", "rank.png"])
        self.assertEqual(len(keys), 2)
        self.assertEqual(keys[0], keys[1])

    def test_daily_retry_recovers_original_batch_without_recapture(self):
        from integrations.feishu import card_delivery
        from modules.analytics.tracking import ZONE

        day = dt.datetime.now(ZONE).date().isoformat()
        args = SimpleNamespace(collect=True, push_card=True, daily=True, space_id=None, days=30)
        target = dict(chat_id="oc_fixture", app_id="cli_fixture", open_id="ou_fixture")
        state = {"card_target": target, "enabled": True}
        stamp = "2026-09-10 08:00:00"
        def invoke(home, action, *options):
            record = dict(account=home.name, works=4, captured_at=stamp)
            return SimpleNamespace(returncode=0, stdout=json.dumps(record if action == "works" else {}))

        with patch.object(commands, "invoke", side_effect=invoke) as invoke_call, patch.object(cloud, "publish", side_effect=AssertionError):
            with patch.object(card_delivery, "verify", side_effect=RuntimeError("offline")):
                with self.assertRaisesRegex(RuntimeError, "offline"):
                    commands.cycle(args, self.home, state, lambda: None)
            self.assertEqual(state["card_pending"]["schedule_day"], day)
            state["card_pending"]["sending_since"] = 1
            with self.assertRaisesRegex(ValueError, "回执待核实"):
                commands.cycle(args, self.home, state, lambda: None)
            del state["card_pending"]["sending_since"]
            state["card_pending"]["package"] = "fixture-package"
            directory = self.home / "reports" / "feishu-card" / "fixture-package"
            directory.mkdir(parents=True)
            from integrations.feishu.mobile_card import compose
            (directory / "card.json").write_text(json.dumps(compose(self.project())))
            state["card_pending"]["images"] = {"rank":"img_rank", "fans":"img_fans"}
            response = dict(ok=True, identity="user", data=dict(chat_id=target["chat_id"], message_id="om_fixture"))
            with patch.object(card_delivery, "verify"), patch.object(card_delivery, "cli", return_value=response) as send:
                self.assertTrue(commands.cycle(args, self.home, state, lambda: None)["resumed"])
                self.assertTrue(commands.cycle(args, self.home, state, lambda: None)["already_completed"])
                self.assertEqual(send.call_count, 1)
            self.assertEqual([c.args[1] for c in invoke_call.call_args_list], ["works", "dashboard"])

    def test_push_rejects_unverified_capture_and_binding(self):
        from integrations.feishu import card_delivery

        args = SimpleNamespace(collect=True, push_card=True, space_id=None, days=30)
        target = dict(chat_id="oc_fixture", app_id="cli_fixture", open_id="ou_fixture")
        state = {"card_target": target}
        bad = SimpleNamespace(returncode=0, stdout=json.dumps({"account":"other", "works":4, "captured_at":"2026-09-10 08:00:00"}))
        with patch.object(commands, "invoke", return_value=bad), patch.object(card_delivery, "cli", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "账号"):
                commands.cycle(args, self.home, state, lambda: None)
            self.assertNotIn("card_pending", state)
        state["card_pending"] = dict(batch="2026-09-10 08:00:00", chat_id=target["chat_id"])
        with patch.object(card_delivery, "cli", return_value={}) as cli:
            with self.assertRaisesRegex(ValueError, "登录身份不符"):
                commands.cycle(args, self.home, state, lambda: None)
            self.assertEqual(cli.call_count, 1)

    def test_handoff_prevents_second_capture(self):
        state = {}
        args = SimpleNamespace(collect=True, space_id=None, days=30)
        with patch.object(
            commands,
            "invoke",
            return_value=SimpleNamespace(returncode=1, stderr="DOUYIN_SPACE 97"),
        ) as invoke:
            with self.assertRaisesRegex(ValueError, "97"):
                commands.cycle(args, self.home, state, lambda: None)
            with self.assertRaisesRegex(ValueError, "97"):
                commands.cycle(args, self.home, state, lambda: None)
            self.assertEqual(invoke.call_count, 1)
