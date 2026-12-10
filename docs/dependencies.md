# 依赖检查

| 范围 | 需要 | 验证 |
| --- | --- | --- |
| 核心 | macOS 或 Linux，Python 3.10+，标准库 fcntl、sqlite3、zoneinfo，系统有 Asia/Shanghai 时区 | 运行下方检查 |
| 浏览器 | 支持本地 Skill 的 Agent、ego-lite、ego-browser CLI 与 Skill。私有页面需要本人登录及相应后台权限 | `ego-browser skill`，按其指南检查独立任务空间 |
| 作品表格及完整测试 | [openpyxl 版本范围](../requirements.txt) | `python3 -c "import openpyxl; print(openpyxl.__version__)"` |
| 获准视频抽帧 | 同一套 FFmpeg 中的 ffmpeg 和 ffprobe | `ffmpeg -version` 和 `ffprobe -version` |
| 可选抖音 CLI | 官方 douyin-open-cli 与配套 Skill。普通任务不需要安装。 | [检查、连接和断开](../integrations/douyin_cli/guide.md) |
| 可选同步 | lark-cli、lark-base，按需安装 lark-drive 和 lark-shared。npm 版 CLI 另需其要求的 Node.js | [飞书授权](feishu.md) |

```sh
python3 -c 'import sys, sqlite3, fcntl, zoneinfo; assert sys.version_info >= (3,10); assert sqlite3.sqlite_version_info >= (3,24,0); print(sys.version, sqlite3.sqlite_version, zoneinfo.ZoneInfo("Asia/Shanghai"))'
```

Python 版本下限来自工具语法和标准库接口。SQLite 引擎至少 3.24.0，用于 UPSERT。使用 Python 自带的 sqlite3 接口，无需 pip 安装 sqlite3 或安装独立数据库服务器。缺少 sqlite3、fcntl 或时区数据时先修复运行环境。原生 Windows 缺少 fcntl，未验证兼容性。浏览器脚本通过 ego-browser nodejs 执行，不能改用日常浏览器。

离线可视化使用随包内置的 Apache ECharts 6.0.0。生成报告无需 npm、网络、飞书或抖音 CLI。见[看板说明](analytics.md)。

飞书卡片出图依赖 [Pillow](../requirements-mobile-card.txt) 与中文字体；私有网页依赖 [Flask 和 Waitress](../requirements-mobile-web.txt)。仅本地 HTML 无需这两组依赖。运行含所有可选功能的测试前，请在同一虚拟环境安装这两份 requirements，并设置可用中文字体。
