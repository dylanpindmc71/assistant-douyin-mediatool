"""Single-account mobile dashboard behind Feishu OAuth and a TLS reverse proxy."""

import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import timedelta
from http.client import HTTPException
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from flask import Flask, Response, redirect, request, session

from modules.analytics.mobile import build
from modules.analytics.mobile_view import render

AUTHORIZE = "https://accounts.feishu.cn/open-apis/authen/v1/authorize"
TOKEN = "https://open.feishu.cn/open-apis/authen/v2/oauth/token"
USER_INFO = "https://open.feishu.cn/open-apis/authen/v1/user_info"
CALLBACK = "/oauth/callback"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def identify(client_id, secret, callback_url, code, verifier):
    opener = build_opener(NoRedirect())
    payload = dict(
        grant_type="authorization_code",
        client_id=client_id,
        client_secret=secret,
        redirect_uri=callback_url,
        code=code,
        code_verifier=verifier,
    )
    token_request = Request(
        TOKEN,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with opener.open(token_request, timeout=8) as response:
        token = json.load(response)["access_token"]
    if not isinstance(token, str) or not token:
        raise ValueError("飞书授权未成功")
    info_request = Request(USER_INFO, headers={"Authorization": "Bearer " + token})
    with opener.open(info_request, timeout=8) as response:
        result = json.load(response)
    if result.get("code") != 0:
        raise ValueError("飞书身份未核验")
    return result["data"]["tenant_key"], result["data"]["open_id"]


def create_app(home, env):
    names = ("ORIGIN", "APP_ID", "APP_SECRET", "TENANT_KEY", "OPEN_ID")
    values = [env.get("MOBILE_WEB_" + name, "").strip() for name in names]
    missing = [name for name, value in zip(names, values) if not value]
    if missing:
        raise ValueError("缺少 MOBILE_WEB_ 配置：" + "、".join(missing))
    origin, client_id, secret, tenant, viewer = values
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/?", origin):
        raise ValueError("入口需要独立 HTTPS 域名")
    if not client_id.startswith("cli_") or not viewer.startswith("ou_"):
        raise ValueError("请核对同一应用下的 App ID 和获准用户 Open ID")
    callback_url = origin.rstrip("/") + CALLBACK
    app = Flask(__name__, static_folder=None)
    app.config.update(
        SECRET_KEY=secrets.token_bytes(32),
        SESSION_COOKIE_NAME="__Host-mobile-board",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_PATH="/",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=2),
        SESSION_REFRESH_EACH_REQUEST=False,
        TRUSTED_HOSTS=[urlsplit(origin).hostname],
    )

    @app.after_request
    def private(response):
        response.headers.update(
            {
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            }
        )
        return response

    @app.get("/")
    def dashboard():
        if session.get("viewer") == [tenant, viewer]:
            try:
                return render(build(home))
            except (OSError, sqlite3.Error, ValueError):
                return Response("暂时读不到运营数据，请稍后重新打开。", status=503)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        session.clear()
        session.update(state=state, verifier=verifier, issued=time.time())
        params = dict(
            client_id=client_id,
            response_type="code",
            redirect_uri=callback_url,
            target_tenant=tenant,
            state=state,
            code_challenge_method="S256",
            code_challenge=challenge.decode().rstrip("="),
        )
        return redirect(AUTHORIZE + "?" + urlencode(params))

    @app.get(CALLBACK)
    def callback():
        state = session.pop("state", "")
        verifier = session.pop("verifier", "")
        issued = session.pop("issued", 0)
        provided = request.args.get("state", "")
        if (
            not state
            or not provided.isascii()
            or not secrets.compare_digest(state, provided)
            or not verifier
            or not 0 <= time.time() - issued <= 300
        ):
            return Response("登录已失效，请从飞书聊天重新打开看板。", status=403)
        code = request.args.get("code")
        if request.args.get("error") or not code:
            return Response("登录未完成，请从飞书聊天重新打开看板。", status=403)
        try:
            identity = identify(client_id, secret, callback_url, code, verifier)
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            return Response("暂时无法核验飞书身份，请稍后重新打开。", status=502)
        if identity != (tenant, viewer):
            return Response("当前飞书账号没有这个看板的查看权限。", status=403)
        session.clear()
        session.permanent = True
        session["viewer"] = list(identity)
        return redirect("/")

    return app


def serve(home):
    from waitress import serve as run_server

    app = create_app(home, os.environ)
    run_server(
        app,
        host="127.0.0.1",
        port=int(os.environ.get("MOBILE_WEB_PORT", 8765)),
        max_request_body_size=8192,
        max_request_header_size=16384,
    )
