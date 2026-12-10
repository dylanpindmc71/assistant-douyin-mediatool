"""Account-local detail archive and Word export. Only summary fields enter the dashboard outbox."""
from collections import defaultdict
from datetime import date
import hashlib
import json
import os
from tempfile import NamedTemporaryFile

from .summary import authorized_group, key_points


def fingerprint(value):
    value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


def detail_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS group_report_details(
        topic_key TEXT PRIMARY KEY, snapshot TEXT NOT NULL, detail TEXT NOT NULL)""")


def save_details(db, key, fields, details, focus):
    if not isinstance(details, dict) or not details or set(details).difference(focus):
        raise ValueError("详细内容的栏目应来自管理员指定的关注重点")
    if not all(isinstance(text, str) and text.strip() for text in details.values()):
        raise ValueError("各详细栏目应为非空的脱敏文字")
    details = {heading: details[heading].strip() for heading in focus if heading in details}
    detail_table(db)
    db.execute("""INSERT INTO group_report_details VALUES(?,?,?) ON CONFLICT(topic_key)
        DO UPDATE SET snapshot=excluded.snapshot,detail=excluded.detail""",
               (key, fingerprint([fields, sorted(focus)]), json.dumps(details, ensure_ascii=False)))


def collect_topics(db, day, groups, family, focus=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='group_report_details'").fetchone():
        raise ValueError("该日期的授权群暂无已归档详细内容；请在采集当轮保存脱敏细节")
    grouped = defaultdict(list)
    count = 0
    scope = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='group_report_scope'").fetchone():
        scope = {key: set(json.loads(value)) for key, value in db.execute(
            """SELECT s.topic_key,s.focus FROM group_report_scope s JOIN outbox o ON o.id=s.topic_key
               WHERE o.tab='群聊摘要' AND json_extract(o.body,'$.日期')=?""", (day,))}
    for row in db.execute("""SELECT o.id,o.body,d.snapshot,d.detail FROM outbox o
            LEFT JOIN group_report_details d ON d.topic_key=o.id
            WHERE o.tab='群聊摘要' AND json_extract(o.body,'$.日期')=?""", (day,)):
        fields = json.loads(row["body"])
        if not authorized_group(fields["群"], groups, family):
            continue
        key_fields = {k: fields[k] for k in ("话题", "摘要", "证据", "覆盖", "选题与关键词") if k in fields}
        recorded_focus = scope.get(row["id"])
        expected = fingerprint([key_fields, sorted(recorded_focus)] if recorded_focus is not None else key_fields)
        details = json.loads(row["detail"]) if row["snapshot"] == expected else {}
        if focus:
            if recorded_focus != set(focus):
                continue
            details = {k: details[k] for k in focus if k in details}
        count += bool(details)
        grouped[fields["群"]].append(dict(topic=fields["话题"], points=key_points(fields["摘要"]),
                                         coverage=fields.get("覆盖") or "覆盖范围未知", details=details))
    if not count:
        raise ValueError("该日期的授权群暂无已归档详细内容；请在采集当轮保存脱敏细节")
    return {group: sorted(grouped[group], key=lambda t: t["topic"])
            for group in sorted(set(groups) | set(grouped))}


def word_path(home, day):
    directory = home / "reports" / "group-digest"
    if directory.is_symlink():
        raise ValueError("拒绝链接报告目录")
    return directory / f"{date.fromisoformat(day).isoformat()}_{home.name}_群聊日报.docx"


def export_word(home, day, topics):
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Pt
    except ModuleNotFoundError as exc:
        raise ValueError("生成群日报 Word 需安装 requirements-group-word.txt") from exc

    dest = word_path(home, day)
    directory = dest.parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(11)
    doc.core_properties.title = f"{home.name} 群聊日报 · {day}"
    doc.add_heading("群聊详细日报", 0)
    doc.add_paragraph(f"{home.name}　｜　{day}（北京时间）")
    for group, items in topics.items():
        doc.add_heading(group, level=1)
        if not items:
            doc.add_paragraph("本日没有归档记录，讨论情况未知。")
        for item in items:
            doc.add_heading(item["topic"], level=2)
            doc.add_paragraph("采集覆盖：" + item["coverage"])
            details = item["details"]
            if not details:
                for point in item["points"]:
                    doc.add_paragraph(point, style="List Bullet")
                doc.add_paragraph("本话题仅有摘要，缺少对应版本的详细记录。")
            for section, content in details.items():
                line = doc.add_paragraph()
                line.add_run(section + "　").bold = True
                line.add_run(content)
    with NamedTemporaryFile(dir=directory, delete=False) as tmp:
        temp_name = tmp.name
    try:
        doc.save(temp_name)
        os.replace(temp_name, dest)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return dest
