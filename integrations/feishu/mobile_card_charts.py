"""Local CJK chart renderer for the two images in the approved Feishu card."""

from functools import lru_cache
import os
from pathlib import Path
import re

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .mobile import display, mobile_date

BACKGROUND = "#121218"
SURFACE = "#1d1d26"
GRID = "#383844"
WHITE = "#fff9f5"
MUTED = "#b8b3c2"
ORANGE = "#ff924c"
PALETTE = tuple(map(ImageColor.getrgb, (ORANGE, "#ff5399", "#ac83ff", "#549cff")))


@lru_cache(maxsize=32)
def font(size, bold=False):
    configured = os.environ.get("DOUYIN_CARD_FONT")
    if configured:
        return ImageFont.truetype(configured, size)
    mac_font = Path("/System/Library/Fonts/Hiragino Sans GB.ttc")
    if mac_font.is_file():
        return ImageFont.truetype(str(mac_font), size, index=int(bold))
    weight = "Bold" if bold else "Regular"
    linux_font = Path(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc")
    if linux_font.is_file():
        return ImageFont.truetype(str(linux_font), size, index=2)
    raise ValueError("请安装中文字体或设置 DOUYIN_CARD_FONT 为中文字体文件路径")


def gradient(fraction):
    offset = min(3, max(0, fraction * 3))
    i = min(2, int(offset))
    return tuple(
        round(a + (b - a) * (offset - i)) for a, b in zip(PALETTE[i], PALETTE[i + 1])
    )


def label(draw, x, y, value, size, color=WHITE, bold=False, anchor="lt"):
    draw.text((x, y), str(value), font=font(size, bold), fill=color, anchor=anchor)


def fan_chart(data):
    rows = data["fans"]
    last = data["last_fan"] or {}
    image = Image.new("RGB", (840, 1108), BACKGROUND)
    draw = ImageDraw.Draw(image)
    for i, color in enumerate(PALETTE):
        draw.rounded_rectangle((38 + i * 15, 34, 48 + i * 15, 56), 3, fill=color)
    label(draw, 112, 34, data["account"] + "   /   运营看板", 23, MUTED)
    label(
        draw, 800, 34, data["generated"][:10].replace("-", "."), 23, MUTED, anchor="rt"
    )
    label(draw, 36, 85, "粉丝概览", 55, bold=True)
    draw.rounded_rectangle((26, 172, 814, 1080), 26, fill=SURFACE)
    label(draw, 56, 206, "最近核验粉丝", 30, MUTED)
    label(draw, 482, 206, "较昨日净增", 30, MUTED)
    label(draw, 53, 256, display(last.get("total")), 82, bold=True)
    label(draw, 480, 256, display(rows[-1]["delta"], True), 75, ORANGE, True)
    label(draw, 56, 361, "近 7 天粉丝趋势", 28, bold=True)
    label(
        draw, 785, 365, "核验 " + mobile_date(last.get("time")), 23, MUTED, anchor="rt"
    )
    totals = [r["total"] for r in rows if r["total"] is not None]
    low = min(totals, default=0)
    span = max(1, max(totals, default=0) - low)
    points = [
        None
        if r["total"] is None
        else (79 + 113 * i, 553 - 124 * (r["total"] - low) / span)
        for i, r in enumerate(rows)
    ]
    for y in (429, 491, 553):
        draw.line((66, y, 775, y), fill=GRID, width=2)
    for i, (start, end) in enumerate(zip(points, points[1:])):
        if start is None or end is None:
            continue
        x, y = start
        slope = (end[1] - y) / 113
        for j in range(113):
            draw.line(
                (x + j, y + slope * j, x + j + 1, y + slope * (j + 1)),
                fill=gradient((i + j / 113) / 6),
                width=6,
            )
    for i, point in enumerate(points):
        if point is not None:
            x, y = point
            draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=gradient(i / 6))
    for x, title, anchor in [
        (59, "日期", "lt"),
        (524, "粉丝总数", "rt"),
        (775, "净增", "rt"),
    ]:
        label(draw, x, 606, title, 26, MUTED, anchor=anchor)
    for i, row in enumerate(reversed(rows)):
        y = 662 + i * 57
        draw.line((57, y - 14, 782, y - 14), fill=GRID)
        label(draw, 60, y, row["date"][5:].replace("-", "/"), 29)
        label(draw, 524, y, display(row["total"]), 30, bold=i == 0, anchor="rt")
        label(
            draw,
            775,
            y,
            display(row["delta"], True),
            30,
            ORANGE if i == 0 else WHITE,
            i == 0,
            "rt",
        )
    return image


def rank_chart(data):
    rows = data["top"]
    height = 160 + 98 * max(1, len(rows))
    image = Image.new("RGB", (840, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((18, 17, 822, height - 17), 23, fill=SURFACE)
    label(draw, 46, 44, "播放增长 Top 5", 43, bold=True)
    label(draw, 782, 57, f"本期 {len(rows)} 部正增长", 24, "#c7c3ce", anchor="rt")
    label(
        draw,
        47,
        109,
        " → ".join(mobile_date(s) for s in reversed(data["stamps"])) or "暂无作品快照",
        24,
        "#c7c3ce",
    )
    if not rows:
        label(draw, 47, 165, "暂无可比较的正增长作品", 29, MUTED)
    for i, w in enumerate(rows):
        y = 165 + i * 98
        title = re.split(r"\s+[#＃]", w["title"])[0]
        # Prefer a complete leading phrase when the full caption would wrap.
        if font(29).getlength(title) > 550:
            first = title.partition(" ")[0]
            if len(first) >= 6:
                title = first
        while font(29).getlength(title) > 550:
            title = title[:-2] + "…"
        label(draw, 47, y + 2, f"{i + 1:02}", 25, "#c7c3ce")
        label(draw, 106, y, title, 29)
        label(draw, 782, y, display(w["delta"], True), 32, ORANGE, True, "rt")
        width = max(1, round(672 * w["delta"] / rows[0]["delta"]))
        draw.rounded_rectangle((106, y + 47, 778, y + 60), 7, fill=GRID)
        bar = Image.new("RGB", (width, 14))
        paint = ImageDraw.Draw(bar)
        for x in range(width):
            paint.line((x, 0, x, 13), fill=gradient(x / 671))
        mask = Image.new("L", bar.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, 13), 7, fill=255)
        image.paste(bar, (106, y + 47), mask)
    return image
