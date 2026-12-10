"""Isolate every clean installation from legacy ledgers and repository files."""
import json
import re
import sqlite3
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
NAMES = ('engagement', 'group_digest', 'benchmark', 'analytics')


def folder(root, account):
    if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}', account):
        raise ValueError('无效账号')
    root = Path(root).expanduser().resolve()
    if root.is_relative_to(SKILL):
        raise ValueError('数据必须保存在 Skill 目录之外')
    area = root / 'douyin-clean-v1'
    home = area / account
    for p in (area, home):
        if p.is_symlink():
            raise ValueError('拒绝链接目录')
        p.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = home / '.owner'
    if marker.is_symlink():
        raise ValueError('目录归属不明确')
    try:
        with marker.open('x') as handle:
            handle.write(account)
    except FileExistsError:
        if marker.read_text() != account:
            raise ValueError('数据目录与账号不符')
    for name in [n+'.sqlite3' for n in NAMES] + ['reports', 'exports', 'operations.lock', 'review.lock', 'mobile-feishu.lock', 'mobile-feishu.json']:
        p = home / name
        if p.is_symlink() or (p.is_file() and p.stat().st_nlink > 1):
            raise ValueError('拒绝链接文件')
    return home


def open_db(home, name, *, readonly=False):
    if name not in NAMES:
        raise ValueError('未知数据库')
    path = home / (name + '.sqlite3')
    if readonly:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=20)
    else:
        db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    return db


def dump(x):
    return json.dumps(x, ensure_ascii=False)


def setting(db, key):
    return json.loads(db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()[0])


def put(db, key, val):
    db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (key, dump(val)))
