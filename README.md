# 抖音运营助手

## 使用前需要准备什么

| 使用场景 | 前置依赖 |
| --- | --- |
| 基础环境 | 支持本地 Skill 的 Agent、macOS 或 Linux、Python 3.10 及以上。Python 需包含 `fcntl`、`zoneinfo` 和 `sqlite3`，SQLite 引擎需 3.24.0 及以上。无需另装数据库服务。 |
| 访问抖音网页 | 安装 **ego-lite 浏览器、ego-browser CLI 和对应 Skill**。让 Agent 使用独立任务空间。 |
| 查看群聊、私信、评论和自己的作品 | 在专用浏览器配置中登录本人的抖音账号。导出作品还需创作者中心权限。准备本人唯一抖音号和仓库外的私有数据目录。 |
| 导入作品 Excel、运行完整测试 | 按[依赖清单](requirements.txt)安装 `openpyxl>=3.1.0,<4`。 |
| 分析本地视频画面 | 安装 **FFmpeg**，确保 `ffmpeg` 和 `ffprobe` 都可用。只分析公开主页卡片时可跳过。 |
| 抖音 CLI（可选） | 已安装官方 `douyin-open-cli` 时，可让 Agent [检查或连接](integrations/douyin_cli/guide.md)。未安装不影响四项功能。 |
| 连接飞书（可选） | 安装 `lark-cli` 和 `lark-base`，按需配合 `lark-shared` 与 `lark-drive`。本地使用四项功能均可跳过飞书。 |
| 定时运行（可选） | 使用支持定时任务的 Agent，确认它能访问本机 Skill、专用浏览器配置和私有目录。 |

按[首次安装指南](INSTALL.md)配置账号、浏览器和群聊白名单。可先查看[依赖检查命令](docs/dependencies.md)与[免责声明](#免责声明)。同机有多个版本时，告诉 Agent 使用 `$assistant-douyin-mediatool-clean`，为它单独设置数据目录。

### 可选接入抖音 CLI

> 帮我把抖音 CLI 接入这个 Skill。先检查是否安装，再核对登录账号。如果需要扫码就提示我。连好后告诉我支持哪些查询，保留现在的数据采集方式。

也可以说“只检查抖音 CLI 是否安装”“用已连接的抖音 CLI 查我最近 5 条作品”或“断开本账号的抖音 CLI”。连接按账号保存，默认关闭。首次可能需要本人确认身份或扫码。不会自动导入数据、切换定时任务或修改浏览器登录态。

## 四大功能

### 1. 拆账号

从公开主页采集作品卡片，分析内容定位、常见选题和表现突出的作品，整理成选题库与发布排期。只有含义明确、可比较的指标才用于排名。看不到播放量时，报告会说明证据缺口。

> 拆解 [公开主页链接] 最近可见的 20 条作品。先核对抖音号，再总结最常用的三种选题，给我一周排期。把观察到的事实和你的推断分开写。

想看单条视频的镜头细节，可以另行提供有权分析的本地视频。

> 分析 [视频文件] 的前 3 秒。按时间列出画面变化，说明每次切换如何吸引注意力。

### 2. 总结群聊

只读取白名单内的群聊，把同一话题下的问题、分歧、实测结果和未决事项合并。报告会标出没有读到的时间段，方便判断讨论是否完整。

> 总结 [群名] 过去 24 小时的讨论，列出反复出现的问题、已有结论和待跟进事项。隐藏昵称与联系方式，只存本地，不往群里发消息。

### 3. 回私信和评论

默认先拟稿。私信可按关键词匹配已有规则，未命中的咨询留待人工处理。评论可以针对原评论拟稿。核对来信、接收方和历史记录后，只有平台允许且你明确授权时，才回复指定的一条。

> 检查我收到的私信和作品评论。把需要我判断的单独列出，其他的先写回复草稿，不要发送。

确认目标和文案后，可以继续说：

> 只回复刚才确认的 [原评论]，逐字回复「[文案]」一次。告诉我能否在原评论下看到回复，结果不明时不要重发。

页面可见不代表对方已收到。需要延时回复时，先查看[单次授权限制](modules/engagement/scheduled.md)。

### 4. 自身账号监控、分析、预测与可视化

从创作者中心导出作品 Excel，每次保存一份快照。可以比较最近两次导出的作品数、播放量、点赞量和评论量。首次导出建立基线，从第二次开始才能比较变化。

> 导出我的作品数据，与上次快照对比。先告诉我两次覆盖的作品是否相同，再列出播放、点赞和评论的变化。不要把两次累计值相加。

> 用已有数据生成最近 30 天的离线看板。打开播放预测，列出有足够样本的作品，再按历史快照回测。样本不足请说明原因，不要补造数字。

[看板与预测说明](docs/analytics.md) · 四个视图分别是账号总览、作品分析、播放预测、对标分析。看板用内置 ECharts 生成单个离线 HTML，无需另装服务或抖音 CLI。图表支持时间筛选、悬停和缩放，点 i 查看指标口径。报告含私有数据，请勿公开。

在作品发布首日记录增长，估计发布满 7 天后的播放量。至少需要 3 个已结算的同期作品。置信评分不等于准确率，真实误差要等后续快照验证。

### 看板预览

以下两张空白布局图展开了各个模块，未使用真实账号或作品数据。点击图片可放大。首次使用时，缺少数据的页面会提示你先采集。

| 账号总览 | 播放预测 |
| :---: | :---: |
| [![账号总览空白看板，展示播放量、互动和粉丝趋势](docs/images/overview.png)](docs/images/overview.png) | [![播放预测空白看板，展示首日追踪、七天预测和回测](docs/images/prediction.png)](docs/images/prediction.png) |

## 为什么分成四个 SQLite 数据库

每个抖音账号有自己的数据目录。四类记录分开存，方便跨次查阅、去重和比较。关闭 Agent 后，历史记录仍保留在本机。

| 数据库 | 保存什么 | 下次使用时有什么用 |
| --- | --- | --- |
| `benchmark.sqlite3` | 每次采集的账号、作品卡片和已归档的分析 | 回看某期结论对应的作品样本，比较不同批次的选题变化。 |
| `group_digest.sqlite3` | 按群、日期和主题整理的脱敏摘要 | 同一天再次总结同一话题时更新已有记录，避免重复记账。 |
| `engagement.sqlite3` | 账号配置、回复规则、待处理记录、授权和回执 | 识别已经处理或结果不明的消息，避免重复回复。 |
| `analytics.sqlite3` | 作品快照、账号粉丝、追踪基线、预测与误差 | 查增长曲线，评估历史误差，生成离线看板。 |

四个库位于私有目录下的 `douyin-clean-v1/<账号>/`。同一账号每次使用同一目录，才能延续历史和去重记录。SQLite 默认不加密，请勿公开数据库、Excel、报告、登录态或授权信息。技术细节见[代码地图](docs/code-map.md)。

## 如何连接飞书，连接后能做什么

飞书适合在多维表格里维护回复规则、跟进咨询和查阅摘要。**连接后仍需单独指定同步范围**，不会自动上传四个数据库。

### 首次连接

1. 按[飞书授权指南](docs/feishu.md)配置自己的应用，以本人身份登录。按需授权创建多维表格和数据表、读取字段、读写记录，以及查看链接分享设置和协作者。
2. 让 Agent 创建专用多维表格。初始包含「回复规则」「待处理私信」「群聊摘要」三张表。
3. 在飞书关闭链接分享，核对协作者。让 Agent 复查并保存验证结果。需要再次打开时，使用这张私有表格的原链接。

> 帮我检查飞书授权。权限足够后，创建专用多维表格，把私有链接给我。我核对协作者后再验证权限。这一步不要上传任何抖音数据。

### 连接后的用法

| 用途 | 可以告诉 Agent | 数据范围 |
| --- | --- | --- |
| 维护回复规则 | “读取飞书里的回复规则，更新本地草稿规则，不发送消息。” | 从飞书导入并替换本地规则。 |
| 跟进私信 | “告诉我有多少待同步的私信摘要，等我确认后再写入飞书。” | 同步全部待传的匿名会话编号、时间、诉求分类和处理状态，不上传私信原文。 |
| 查阅群聊日报 | “先列出待同步的群名和日期，等我确认后再同步摘要。” | 同步全部待传群名和脱敏摘要。群名本身也可能敏感。 |
| 整理对标分析 | “只把我确认的 [批次] 写入对标账号拆解表。” | 按批次同步公开账号标识、作品链接和分析内容。首次同步时按需建表。 |

自己的作品 Excel 和监控快照保存在本地，当前没有同步到飞书的入口。飞书授权过期或协作者变化时，先停止同步并重新核验。

## 用 cron 建立定时任务

安装 Skill 不会自动创建任务。先手动跑通一次，再把任务名称、时间、范围和结果保存位置告诉支持定时任务的 Agent。以下示例按北京时间（`Asia/Shanghai`）运行，五段 cron 依次表示分、时、日、月、星期。

| 任务 | 执行时间 | cron | 每次做什么 |
| --- | --- | --- | --- |
| 对标周报 | 每周一 09:00 | `0 9 * * 1` | 分析指定公开主页，整理本周选题。 |
| 群聊日报 | 每天 20:00 | `0 20 * * *` | 汇总白名单群过去 24 小时的讨论，脱敏后存本地。 |
| 私信评论待办 | 每天 10:30 | `30 10 * * *` | 整理收到的私信和评论，只拟稿，不发送。 |
| 作品晚报 | 每天 21:00 | `0 21 * * *` | 导出作品，查看追踪状态，更新本地看板。 |

可以直接向 Agent 提出完整要求：

> 为独立版新建「作品晚报」，按北京时间每天 21:00 运行，cron 为 `0 21 * * *`。只用我配置的账号和私有目录。导出作品数据，对比上次快照，重新生成最近 30 天的本地看板。已有同账号任务在运行时跳过。遇到验证、错号、权限不足或限流就停止并提醒我。建好后告诉我下次运行时间。

以上频率仅为示例。先确认平台允许相应操作，定时任务不得自行授权发送。要停用某一项，可以告诉 Agent “暂停「作品晚报」，保留历史数据和其他任务”。

## 免责声明

本工具基于用户自己的抖音登录态工作，是非官方应用，与抖音官方无隶属或背书关系。哪些具体操作或频率会触发限制、处罚或封禁尚不明确，无法保证账号安全。请遵守抖音官方现行协议、社区规范和各功能规则。不得超出平台许可范围，严禁用本 Skill 主动私信、主动评论、群发、骚扰、引流或绕过平台限制。仅可在平台允许且获得授权时，对已收到的指定消息或评论进行回复。规则不明、出现验证或收到风险提示时立即停止。用户授权不能替代平台许可。

## 版权及许可

Copyright © 2026 Douyin Mediatool Authors。

自动回复评论的上游 Skill 为 [**TzFilm-Douyin-Tool**](https://github.com/TradingAi666/TzFilm-Douyin-Tool)，原版权人为 **柱子哥Tzfilm**。上游代码保留其[原始 MIT 许可](https://github.com/TradingAi666/TzFilm-Douyin-Tool/blob/main/LICENSE)。

<details>
<summary>查看上游版权声明与 MIT 许可原文</summary>

```text
MIT License

Copyright (c) 2026 TradingAi666

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

</details>

本版离线图表使用 [Apache ECharts 及相关第三方组件](docs/analytics.md)，各自保留原许可。

本版采用[基于 MIT 文本修改的非商业自定义许可](LICENSE)。以下条款仅适用于本版作者有权许可的部分，第三方权利及既有独立授权保留。

**中文补充说明（具有同等法律效力）：**

1. 本软件仅可用于个人学习、学术研究、非营利公益用途，欢迎使用。
2. **严禁一切未经作者书面授权的商业使用**。商业使用包括但不限于：企业内部业务使用、商业化项目集成、付费产品、付费服务、SaaS 托管、商业咨询、盈利性技术服务、广告变现、任何直接或间接产生收益的场景。
3. 若因私自商用行为导致触发违反平台规则或导致其他任意经济损失，与本软件无涉。
4. 任何二次修改、衍生、分发版本，必须沿用本协议。
