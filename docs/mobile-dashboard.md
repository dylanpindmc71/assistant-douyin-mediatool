# 手机看板和定时推送

先按[安装指南](../INSTALL.md)配置自己的账号和数据目录。以下命令使用其中的 shell 函数。手机工作台第一屏显示最近核验的粉丝数、较昨日净增和近七天趋势；第二屏合并作品播放增长榜与最新作品；第三屏汇总授权群讨论、模板缺口与对标账号的作品主题。缺测日期留空，排名只计有可比快照的正增长作品。

| 在哪里查看 | 如何使用 |
| --- | --- |
| 本地手机 HTML | 运行 `tool mobile-dashboard`，打开返回的文件。每次运行从原有四库读取数据。 |
| 飞书私聊卡片 | 无需域名。聊天内显示两张固定图，作品明细和运营提醒可点开折叠。卡片反映对应的采集批次。 |
| 飞书原生仪表盘 | 将允许发布的指标同步到单独的私有 Base。图表与布局由飞书客户端渲染。 |
| 带飞书登录的网页 | 需要私有 HTTPS 入口。授权用户打开或刷新时读取当前 SQLite。 |

## 把卡片发到自己的私聊

1. 安装 `python -m pip install -r requirements-mobile-card.txt`。macOS 使用系统冬青黑体，Linux 可安装 Noto Sans CJK，或用 `DOUYIN_CARD_FONT` 指向中文字体文件。运行 `tool mobile-card`，检查返回目录中的粉丝图、榜单图和卡片 JSON。
2. 在自己的飞书租户登录 lark-cli 用户身份。可以告诉 Agent「把本账号的作品晚报发到某某的私聊」。让 Agent 核对应用、当前登录用户和对方的具体单聊，重名时确认对象。绑定前可用 `lark-cli auth status --json --verify` 和 `lark-cli im +chat-list --as user --types p2p` 确认。卡片投递需要用户具备上传消息图片、向该私聊发消息的权限。
3. 把已确认的 JSON 通过标准输入交给 `tool mobile-bind-chat`。字段为 `authorized`（布尔值 true）、`app_id`（飞书应用）、`open_id`（当前登录用户）、`chat_id`（目标私聊）。将账号标识和配置留在仓库外。用 `tool mobile-status` 查看绑定状态。
4. 在有权限采集和推送后，可让定时 Agent 执行以下命令。将时区显式设为 `Asia/Shanghai`，例如 `30 18 * * *`。调度器应使用绝对路径、对应的虚拟环境及自己的飞书登录环境。

~~~sh
python -B mediatool.py --account "$ACCOUNT" --data-root "$DATA" mobile-cycle --collect --push-card --daily
~~~

本次采集先写 SQLite，再刷新两份 HTML，并按该批次发送卡片。当天收到成功回执后，重复触发直接返回同一回执。待发送批次可用 `tool mobile-cycle --push-card` 恢复。采集需要登录时在原任务空间完成接管，追加 `--space-id 空间号` 继续。发送回执过期且无法确认时，先检查私聊并对照 `mobile-status` 中的待核实批次。停用该调度即可停止周期推送。

## 可选的飞书原生看板

获准建库后运行 `tool mobile-create`。在新的看板 Base 中关闭链接分享并核对协作者，将 `base_token`、确认过的 `members`（每项依次为成员类型、ID、权限）和布尔值 `collaborators_checked=true` 作为 JSON 传给 `tool mobile-bind`。取得发布授权后运行 `tool mobile-sync`。三张表分别保存粉丝快照、作品表现和运营动态。后续按同一业务键更新。每次同步都会复核分享范围和协作者。用 `tool mobile-disable` 停止 Base 同步。审核待办使用[另一个专用 Base](review-inbox.md)。

## 可选的飞书登录网页

安装 `requirements-mobile-web.txt`。在服务环境设置 `MOBILE_WEB_ORIGIN`（固定 HTTPS 源站）、`MOBILE_WEB_APP_ID`、`MOBILE_WEB_APP_SECRET`、`MOBILE_WEB_TENANT_KEY` 和 `MOBILE_WEB_OPEN_ID`（获准的查看者）。在应用登记同一源站的 `/oauth/callback`。启动 `tool mobile-serve`，由反向代理将 HTTPS 转发到回环端口 8765（可用 `MOBILE_WEB_PORT` 修改），保留 Host，关闭缓存及查询参数日志。密钥和 SQLite 目录仅供服务端使用。
