# 首次安装

1. 阅读[免责声明及许可](README.md)。将发行仓库完整放入 Agent 支持的独立技能目录，文件夹命名为 `assistant-douyin-mediatool-clean`，根层应能看到 SKILL.md。不要覆盖其他安装。重新加载 Skill。
2. 确认[依赖](docs/dependencies.md)。在仓库外建立私有目录，使用自己的虚拟环境。以下示例从发行仓库根目录执行。将示例变量改为真实值，不要在公共终端记录个人信息。DATA 必须指向新的私有绝对路径。

```sh
umask 077
DATA='替换为新建的私有绝对路径'
ACCOUNT='替换为本人唯一抖音号'
export DATA ACCOUNT
mkdir -p "$DATA"
python3 -m venv "$DATA/venv"
. "$DATA/venv/bin/activate"
python -m pip install -r requirements.txt
python -B -m unittest discover -s tests
cp -n config.example.json "$DATA/config.json"
```

3. 安装 ego-lite、ego-browser CLI 和对应 Skill。先阅读该 Skill 与 `ego-browser skill`。自己在专用 profile 登录，在官方页面确认唯一抖音号，禁止导出或复制 Cookie。编辑私有 config.json，profile 填精确配置名，groups 填允许读取的完整群名数组，空数组不读群。可选 rules 格式为 `[{"kind":"问候","keywords":"你好","reply":"你好","enabled":true}]`，只用于草稿。重新 configure 时提供 rules 会替换本地规则，省略则保留。
4. 初始化并检查状态。不要把本地文件复制回仓库。

```sh
tool() { python -B mediatool.py --account "$ACCOUNT" --data-root "$DATA" "$@"; }
tool configure < "$DATA/config.json"
tool status
tool trends
```

首次应为 shadow、scheduled_enabled=false、private_verified=false，快照为空。无需飞书。新终端或调度器须重新提供解释器、目录和账号，环境变量本身不会被脚本自动读取。首次实际导出由 Agent 按[入口](SKILL.md)操作。若需停用，先停新建任务，再执行 `tool pause`，不要删除私有库。

## 从早期干净版升级到 v1.1

先暂停正在使用旧源码的任务，保留原私有数据目录。把代码切换到 Git 标签 `v1.1` 或解压同版发行包，使用原 ACCOUNT 和 DATA 执行 `tool status`、`tool dashboard`、`tool mobile-dashboard`。已初始化过的账号沿用原账本与规则；审核功能第一次使用时在互动库增建所需表。新安装仍按上面的 configure 步骤建立四库。核对数据后恢复原任务。

要在聊天里收卡片，按[手机看板](docs/mobile-dashboard.md)另行安装 Pillow、核对和绑定私聊，再创建自己的调度。要在手机处理特殊留言，按[审核待办](docs/review-inbox.md)设置默认文案、有效期和管理员。

**可选群日报**　完成本人账号配置后，告诉 Agent 完整群名和要关注的内容。默认没有群、重点或群日报任务。要长期使用时再指定时间，Word 与飞书投递分别设置。[配置步骤](docs/group-report.md)
