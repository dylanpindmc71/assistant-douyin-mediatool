"""Build the private, offline Feishu card package for a mobile snapshot."""

from datetime import datetime
from html import escape
import json
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from .mobile import display, mobile_date


def literal(text):
    return re.sub(
        r"[#*_~\[\]`\\()]", lambda m: f"&#{ord(m[0])};", escape(str(text), quote=False)
    )


def ink(text, color):
    return f"<font color='cus-{color}'>{text}</font>"


def markdown(*lines):
    return {"tag": "markdown", "content": "\n".join(lines)}


def heading(text, color):
    return ink("**" + literal(text) + "**", color)


def metric(label, value, color):
    return ink(label + " ", "muted") + ink(value, color)


def percentage(value, color):
    return ("暂无", "muted") if value is None else (f"{value:.2f}%", color)


def work_detail(w):
    increase = w["note"] or f"**{display(w['delta'], True)}**"
    return markdown(
        heading(w["title"], "text"),
        ink("发布 " + mobile_date(w["published"]), "muted"),
        metric("累计播放", f"**{display(w['plays'])}**", "blue")
        + "　"
        + metric("新增", increase, "accent"),
        metric("互动率", *percentage(w["rate"], "pink"))
        + ink("　·　", "muted")
        + metric("5 秒完播率", *percentage(w["five"], "purple")),
    )


def news(data):
    for g in data["groups"]:
        yield markdown(
            heading(g["群"] + " · " + g["话题"], "purple"),
            ink(literal(g["摘要"]), "text"),
            ink(literal(g["日期"] + " · 覆盖 " + g["覆盖"]), "muted"),
        )
    if not data["groups"]:
        yield markdown(
            heading("群聊讨论", "purple"), ink("今昨暂无已归档摘要", "muted")
        )
    for g in data["gaps"]:
        yield markdown(
            heading(f"模板提醒 · {g['label']}（{g['dm'] + g['comment']} 条）", "pink"),
            ink(f"私信 {g['dm']} 条　·　评论 {g['comment']} 条", "text"),
            ink(
                f"有回复回执 {g['replied']} 条　·　最近 {mobile_date(g['last'])}",
                "text",
            ),
        )
    if not data["gaps"]:
        yield markdown(
            heading("模板提醒", "pink"), ink("近 24 小时暂无已归档提醒", "muted")
        )
    for b in data["benchmarks"]:
        pub = (
            "发布 " + mobile_date(b["published"]) if b["published"] else "发布日期未知"
        )
        yield markdown(
            heading("最新对标作品 · " + b["account"], "blue"),
            ink(literal(b["title"]), "text"),
            ink(pub + "　·　采集 " + mobile_date(b["collected"]), "muted"),
        )
    if not data["benchmarks"]:
        yield markdown(heading("最新对标作品", "blue"), ink("暂无已归档作品", "muted"))


def compose(data):
    card = json.loads(Path(__file__).with_name("mobile_card_template.json").read_text())
    title, subtitle, fans, rank, works, alerts = card["body"]["elements"][0]["columns"][
        0
    ]["elements"]
    name = data["account"] + " · 运营看板"
    title["content"] = heading(name, "accent")
    card["config"]["summary"]["content"] = name
    day = datetime.fromisoformat(data["generated"])

    def when(stamp):
        value = mobile_date(stamp)
        return (
            value.split()[-1]
            if value.startswith(day.strftime("%m/%d") + " ")
            else value
        )

    last = data["last_fan"] or {}
    stamp = next(iter(data["stamps"]), None)
    subtitle["content"] = ink(
        f"{day.month} 月 {day.day} 日　作品采集 {when(stamp)} · 粉丝核验 {when(last.get('time'))}",
        "muted",
    )
    fans["alt"]["content"] = (
        f"近七天粉丝趋势与明细，{display(last.get('total'))} 位粉丝，较昨日 {display(data['fans'][-1]['delta'], True)}"
    )
    rank["alt"]["content"] = "作品新增播放：" + (
        "、".join(str(w["delta"]) for w in data["top"]) or "暂无可比较作品"
    )
    works["header"]["title"]["content"] = ink(
        f"**查看作品明细（{len(data['works'])} 部）**", "accent"
    )
    works["elements"] = [work_detail(w) for w in data["works"]] or [
        markdown(ink("暂无作品快照", "muted"))
    ]
    alerts["header"]["title"]["content"] = ink("**查看运营提醒**", "accent")
    alerts["elements"] = list(news(data))
    return card


def export(home, data):
    from .mobile_card_charts import fan_chart, rank_chart

    root = home / "reports" / "feishu-card"
    if root.is_symlink():
        raise ValueError("拒绝链接的卡片目录")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    prefix = datetime.fromisoformat(data["generated"]).strftime("%Y%m%d-%H%M%S")
    target = root / (prefix + "-" + uuid4().hex[:12])
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        directory = Path(scratch)
        fan_chart(data).save(directory / "fans.png")
        rank_chart(data).save(directory / "rank.png")
        (directory / "card.json").write_text(
            json.dumps(compose(data), ensure_ascii=False, indent=2) + "\n"
        )
        directory.rename(target)
    return {"path": str(target), "generated": data["generated"]}
