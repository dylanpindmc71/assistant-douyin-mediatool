"""Ego Lite creator export and account-scoped SQLite snapshots."""
from . import tracking
import json
import math
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import mkdtemp


COLUMNS = {
    'title': ('作品名称','TEXT'), 'publish_date': ('发布时间','TEXT'),
    'genre': ('体裁','TEXT'), 'status': ('审核状态','TEXT'),
    'plays': ('播放量','INTEGER'), 'finish_rate': ('完播率','REAL'),
    'finish_5s_rate': ('5s完播率','REAL'), 'cover_ctr': ('封面点击率','REAL'),
    'bounce_2s_rate': ('2s跳出率','REAL'), 'avg_duration_sec': ('平均播放时长','REAL'),
    'likes': ('点赞量','INTEGER'), 'shares': ('分享量','INTEGER'),
    'comments': ('评论量','INTEGER'), 'favorites': ('收藏量','INTEGER'),
    'profile_visits': ('主页访问量','INTEGER'), 'follower_gain': ('粉丝增量','INTEGER'),
    'danmaku': ('弹幕量','INTEGER'),
}


def convert(value, key):
    if value is None or str(value).strip() in ('', '-', '--', '—'):
        return None
    label, kind = COLUMNS[key]
    if kind == 'TEXT':
        return str(value).strip()
    raw = str(value).strip().replace(',', '')
    number = float(raw.removesuffix('%'))
    if not math.isfinite(number):
        raise ValueError(f'{label}数值无效')
    if kind == 'INTEGER':
        if not number.is_integer():
            raise ValueError(f'{label}不是整数')
        return int(number)
    if key == 'avg_duration_sec':
        return number
    if not raw.endswith('%') and 0 <= number <= 1:
        number *= 100
    return round(number, 6)


def ingest_export(export, database, *, fans=None, captured_at=None):
    from openpyxl import load_workbook
    book = load_workbook(export, read_only=True, data_only=True)
    try:
        rows = book.active.iter_rows(values_only=True)
        headers = [str(v or '').strip().lower() for v in next(rows, ())]
        if not {'作品名称','发布时间','播放量'} <= set(headers):
            raise ValueError('作品表必须包含作品名称、发布时间、播放量')
        if any(headers.count(label)>1 for label,_ in COLUMNS.values()):
            raise ValueError('重复的作品字段')
        videos = []
        for row in rows:
            if not any(v is not None and v != '' for v in row):
                continue
            cells = dict(zip(headers, row))
            data = {k:convert(cells.get(label), k) for k,(label,_) in COLUMNS.items()}
            if not data['title'] or not data['publish_date']:
                raise ValueError('作品缺少名称或发布时间')
            data['video_id'] = tracking.video_id(cells)
            videos.append(data)
    finally:
        book.close()
    if not videos:
        raise ValueError('作品表为空')
    stamp = captured_at or tracking.now()
    tracking.identify(videos)
    conn = sqlite3.connect(database, timeout=20)
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            tracking.initialize(conn)
            if conn.execute("SELECT 1 FROM video_stats WHERE timestamp>=? AND julianday(timestamp) IS NOT NULL LIMIT 1",(stamp,)).fetchone():
                raise ValueError("快照时间重复或早于已有数据")
            names = ['timestamp','ctr',*COLUMNS,'video_id','work_key','identity_source']
            sql = f"INSERT INTO video_stats ({','.join(names)}) VALUES ({','.join('?' for _ in names)})"
            conn.executemany(sql, [(stamp,v['finish_5s_rate'],*(v[k] for k in names[2:])) for v in videos])
            for video in videos:
                tracking.checkpoint(conn,video,stamp)
            tracking.expire(conn,stamp)
            if fans is not None:
                tracking.record_fans(conn,fans,stamp,'creator')
    finally:
        conn.close()
    return {'works':len(videos), **{k:sum(v[k] or 0 for v in videos) for k in ('plays','likes','comments')}}

SPACE_PREFIX = "DOUYIN_SPACE "
EXPORT_PREFIX = "DOUYIN_EXPORT "

EXPORT_SCRIPT = r"""
const matches = (await profiles()).filter(({name}) => name === config.profile);
const profile = matches[0];
if (matches.length !== 1) throw Error(`找不到 Ego Lite 配置：${config.profile}`);
const entry = config.spaceId == null
  ? undefined
  : (await listTaskSpaces()).find(space => space.id === config.spaceId);
if (config.spaceId != null && !entry) throw Error("原任务空间已关闭");
if (entry && (entry.profileId !== profile.id || !entry.name.startsWith("独立版作品导出 ") || !["agent","agentDelegatedToUser"].includes(entry.ownership))) throw Error("任务空间不匹配");
const task = !entry
  ? await taskSpace(config.spaceName, {profileId: profile.id})
  : entry.ownership === "agentDelegatedToUser"
    ? await takeOverTaskSpace(entry.id)
    : await taskSpace(entry.id);
console.log("DOUYIN_SPACE " + task.spaceId);
const info = (await listTaskSpaces()).find(s=>s.id===task.spaceId);
if (!info || info.profileId!==profile.id || info.ownership!=="agent") throw Error("配置或空间控制权不匹配");
const page = (await task.pages())[0] ?? await task.adopt(task.userPage());
const base = "https://creator.douyin.com/creator-micro";
async function verify() {
await page.goto(base + "/home", {timeout: 18000});
await page.waitForFunction(
  () => /抖音号\s*[：:]|扫码登录|验证码登录/.test(document.body.innerText),
  undefined, {timeout: 10000}
).catch(() => {});
const actual = await page.evaluate(
  () => document.body.innerText.match(/抖音号\s*[：:]\s*([\w.-]+)/)?.[1] ?? null
);
if (new URL(await page.url()).origin !== "https://creator.douyin.com" || actual !== config.account) {
  await task.handOff();
  throw Error(`当前账号 ${actual ?? "未识别"}。请在任务空间 ${task.spaceId} 登录 ${config.account} 后重跑。`);
}

return actual;
}
const actual = await verify();
const fans = await page.evaluate(() => {
  // Reject abbreviated, ambiguous and hidden counters.
  const lines = document.body.innerText.split(/\n/).map(s => s.trim()).filter(Boolean);
  const counts = new Set();
  for(const [i,line] of lines.entries()){
    const m = line.match(/^(?:粉丝总数|总粉丝数|粉丝数|粉丝总量)\s*[：:]?\s*([0-9,]*)$/);
    if(!m) continue;
    const raw = m[1] || lines[i+1] || "";
    if(/^(?:\d+|\d{1,3}(?:,\d{3})+)$/.test(raw)) counts.add(Number(raw.replaceAll(",","")));
  }
  return counts.size===1 && Number.isSafeInteger([...counts][0]) ? [...counts][0] : null;
});
await page.goto(base + "/data-center/content", {timeout: 18000});
await page.waitForSelector('text="投稿列表"', {timeout: 12000});
await page.click('text="投稿列表"', {label: "打开投稿列表"});
const exportButton = 'text="导出数据"';
await page.waitForFunction(
  () => [...document.querySelectorAll("button")].some(button =>
    button.innerText.trim() === "导出数据" &&
    button.getClientRects().length > 0 && !button.disabled),
  undefined, {timeout: 12000}
);
const [download] = await Promise.all([
  page.waitForEvent("download", {timeout: 25000}),
  page.click(exportButton, {label: "导出作品数据"}),
]);
if (!download.suggestedFilename().endsWith(".xlsx")) {
  throw Error(`导出文件格式异常：${download.suggestedFilename()}`);
}
await download.saveAs(config.path);
await verify();
console.log("DOUYIN_EXPORT " + JSON.stringify({account: actual, path: config.path, fans}));
"""


def ego_browser(script):
    return subprocess.run(
        ["ego-browser", "nodejs"], input=script,
        capture_output=True, text=True, timeout=120,
    )


def read_receipt(result):
    lines = result.stdout.splitlines() + result.stderr.splitlines()
    values = dict(line.split(" ", 1) for line in lines
                  if line.startswith((SPACE_PREFIX, EXPORT_PREFIX)))
    try:
        return int(values[SPACE_PREFIX.strip()]), json.loads(values[EXPORT_PREFIX.strip()])
    except (KeyError, ValueError) as error:
        raise ValueError("Ego Lite 没有返回完整的导出回执。") from error


def run(account, profile, output, space_id=None):
    try:
        import openpyxl
    except ImportError:
        raise ValueError("作品导出需先安装 Skill 目录 requirements.txt 中的 openpyxl") from None
    root = output.resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    (root / "exports").mkdir(mode=0o700, exist_ok=True)
    run = Path(mkdtemp(prefix="export-", dir=root / "exports"))
    export = run / "作品列表.xlsx"
    database = root / "analytics.sqlite3"
    config = {
        "account": account, "profile": profile, "spaceId": space_id,
        "spaceName": f"独立版作品导出 {run.name}", "path": str(export),
    }
    result = ego_browser("const config = " + json.dumps(config) + ";\n" + EXPORT_SCRIPT)
    if result.returncode:
        print(result.stdout + result.stderr, file=sys.stderr, end="")
        return 1
    space_id, receipt = read_receipt(result)
    fans = receipt.pop("fans", None)
    if receipt != {"account": account, "path": str(export)} or not export.is_file():
        raise ValueError("Ego Lite 未给出与本次抓取相符的文件。")

    print(f"导出回执已核验，任务空间 {space_id}", file=sys.stderr)
    captured_at = tracking.now()
    summary = ingest_export(export, database, captured_at=captured_at, fans=fans)
    summary["captured_at"] = captured_at
    summary["total_fans"] = fans
    try:
        cleanup = ego_browser(f"const task = await taskSpace({space_id}); await task.finish({{keep: []}});")
        cleaned = cleanup.returncode == 0
    except (OSError, subprocess.SubprocessError):
        cleaned = False
    if not cleaned:
        summary["cleanup_warning"] = f"作品已入库，任务空间 {space_id} 待清理"
        print(summary["cleanup_warning"], file=sys.stderr)
    print(json.dumps({**receipt, **summary, "database": str(database)}, ensure_ascii=False),
          flush=True)
    return 0
