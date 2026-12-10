"""Render the account's mobile preview as a self-contained private document."""

from html import escape
from pathlib import Path

from .mobile import atomic_text


def txt(value):
    return escape(str(value)) if value not in ("", None) else "—"


def num(n, signed=False):
    if n is None:
        return "—"
    return format(n, ("+" if signed else "") + ",") if n != 0 else "0"


def trend(rows):
    totals = [r["total"] for r in rows if r["total"] is not None]
    if not totals:
        return '<p class="hint">近 7 天缺少已核验的粉丝记录</p>'
    low, high = min(totals), max(totals)
    points = []
    dates = []
    for i, r in enumerate(rows):
        if r["total"] is None:
            dates.append(None)
        else:
            x = 6 + i * 48
            y = 50 if low == high else 90 - 78 * (r["total"] - low) / (high - low)
            dates.append((x, y))
            points.append(f'<circle cx="{x}" cy="{y:.2f}" r="3"/>')
    path = " ".join(
        f"{'L' if i and dates[i - 1] else 'M'}{p[0]},{p[1]:.2f}"
        for i, p in enumerate(dates)
        if p
    )
    return f'''<svg class="chart" viewBox="0 0 300 100" role="img" aria-label="近七日粉丝趋势，数值见下表">
      <defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="6" x2="294">
      <stop stop-color="#ff924c"/><stop offset=".35" stop-color="#ff5399"/>
      <stop offset=".66" stop-color="#ac83ff"/><stop offset="1" stop-color="#549cff"/></linearGradient></defs>
      <path d="M6 18H294 M6 53H294 M6 88H294" stroke="#39393f" stroke-dasharray="2 5"/>
      <path d="{path}" stroke="url(#g)" stroke-width="2.7" fill="none"/>
      <g stroke="url(#g)" fill="#19191e">{"".join(points)}</g></svg>'''


def card(title, content, extra=""):
    return f'<div class="card pad {extra}"><h3>{title}</h3>{content}</div>'


def section(anchor, index, title, desc, body):
    return f'<section id="{anchor}"><div class="sectionhead"><div class="titlegroup"><span class="ord">{index}</span><h2>{title}</h2></div><small class="minor">{desc}</small></div>{body}</section>'


def render(data):
    fans = data["fans"]
    last = data["last_fan"] or {}
    labels = "".join(
        f'<tr class="{"today" if r == fans[-1] else ""}"><td>{r["date"][5:]}{" · 今天" if r == fans[-1] else ""}</td>'
        f"<td>{num(r['total'])}</td><td>{num(r['delta'], True)}</td></tr>"
        for r in reversed(fans)
    )
    first = (
        f'<div class="card"><div class="pad"><div class="cardtop"><h3>账号粉丝趋势</h3><span class="tag">{txt(data["account"])}</span></div>'
        f'<div class="kpis"><div><small>最近核验粉丝</small><strong class="large">{num(last.get("total"))}</strong></div>'
        f'<div><small>今日较昨日净增</small><strong class="net">{num(fans[-1]["delta"], True)}</strong></div></div>{trend(fans)}'
        f'<small class="minor">最近核验 {txt(last.get("time"))}</small></div><table><thead><tr><th>采集日期</th><th>粉丝总数</th><th>较昨日</th></tr></thead><tbody>{labels}</tbody></table></div>'
    )
    top = data["top"]
    bars = "".join(
        f'<div class="rank"><span class="ranknum">{i:02}</span><div>{txt(w["title"])}<div class="bar"><i style="width:{100 * w["delta"] / top[0]["delta"]:.2f}%"></i></div></div><strong>{num(w["delta"], True)}</strong></div>'
        for i, w in enumerate(top, 1)
    )
    interval = " → ".join(txt(t) for t in reversed(data["stamps"]))
    if data["stale"] and interval:
        interval += " · 作品数据超过 24 小时未更新"
    second = card(
        "播放增长 Top 5",
        f'<p class="hint">{interval or "暂无作品快照"}</p>'
        + (bars or "暂无可比较的正增长作品"),
    )
    details = []
    for w in data["works"]:
        delta = w["note"] or "新增 " + num(w["delta"], True)
        details.append(
            f'<details class="work"><summary><span><b>{txt(w["title"])}</b><small>{txt(w["published"])} · {txt(delta)}</small></span><span>{num(w["plays"])}</span><span>›</span></summary>'
            f'<p class="extra">互动率 {txt(w["rate"])}%　5 秒完播率 {txt(w["five"])}%</p></details>'
        )
    second += card("最新作品明细 · 累计播放", "".join(details) or "尚无作品记录")
    third = card(
        "群聊讨论重点",
        "".join(
            f'<div class="topic"><small>{txt(p["日期"])} · {txt(p["群"])}</small><b>{txt(p["话题"])}</b><p>{txt(p["摘要"])}</p><small>覆盖：{txt(p["覆盖"])}</small></div>'
            for p in data["groups"]
        )
        or "今昨暂无已归档的群摘要",
    )
    third += card(
        "模板缺口与待判定",
        "".join(
            f'<details class="gap"><summary>{txt(p["label"])}　⌄<small class="minor">私信 {p["dm"]} · 评论 {p["comment"]} · 最近 {p["last"]}</small></summary><p class="extra">有可见或送达回执 {p["replied"]} 条</p></details>'
            for p in data["gaps"]
        )
        or "近 24 小时暂无已归档提醒",
        "signal",
    )
    third += card(
        "对标账号最新作品主题",
        "".join(
            f'<div class="bench"><div class="topichead"><b>{txt(p["account"])}</b><small>{txt(p["published"] or "发布日期未知")}</small></div><p>{txt(p["title"])}</p><small>采集 {txt(p["collected"])}</small></div>'
            for p in data["benchmarks"]
        )
        or "暂无已归档对标作品",
        "benchmark",
    )
    css = Path(__file__).with_name("mobile.css").read_text()
    nav = '<nav class="tabs" aria-label="看板分区"><a href="#account">粉丝概览</a><a href="#works">作品表现</a><a href="#inbox">运营动态</a></nav>'
    body = (
        section("account", "01", "粉丝概览", "近 7 天", first)
        + section("works", "02", "作品表现", "最近两次采集", second)
        + section("inbox", "03", "运营动态", "", third)
    )
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>抖音运营工作台</title><style>{css} .card{{overflow-wrap:anywhere}}</style><header><div class="identity">
<div class="brand"><span class="mark"><i></i><i></i><i></i><i></i></span>手机看板</div><h1>抖音运营工作台</h1></div>
<span class="minor">生成 {txt(data["generated"])}</span></header>{nav}<main>{body}</main>
<script>function active(){{let id="account";for(const s of document.querySelectorAll("main section"))if(s.getBoundingClientRect().top<=100)id=s.id;
for(const a of document.querySelectorAll("nav a"))if(a.hash==="#"+id)a.setAttribute("aria-current","location");else a.removeAttribute("aria-current")}}active();addEventListener("scroll",active,{{passive:true}})</script></html>"""


def export(home, data):
    reports = home / "reports"
    reports.mkdir(mode=0o700, exist_ok=True)
    path = reports / "mobile.html"
    atomic_text(path, render(data))
    return {
        "path": str(path),
        "generated": data["generated"],
        "works": len(data["works"]),
        "latest_work_snapshot": next(iter(data["stamps"]), None),
    }
