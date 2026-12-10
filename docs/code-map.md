# 代码地图

从 [SKILL.md](../SKILL.md) 选择任务。实线表示本地调用与留存，虚线表示按需访问。

```mermaid
flowchart TD
  A[Agent] --> M[mediatool.py]
  A --> B[benchmark/batch.py]
  A --> R[engagement/reply_once.py]
  A --> E[engagement/engagement.py]
  E --> R
  M --> G[group_digest/summary.py]
  M --> W[analytics/works.py]
  M --> S[core/storage.py]
  B --> S
  R --> S
  W -.-> X[ego-lite 独立空间]
  B -.-> X
  A -.-> X
  B --> D1[(benchmark.sqlite3)]
  G --> D2[(group_digest.sqlite3)]
  R --> D3[(engagement.sqlite3)]
  M --> D3
  W --> D4[(analytics.sqlite3)]
  M --> T[analytics/tracking.py]
  W --> T
  T --> D4
  M --> H[analytics/dashboard.py]
  D4 --> H
  D1 --> H
  D2 --> H
  H --> V[离线 HTML]
  M --> P[analytics/mobile_commands.py]
  P --> J[analytics/mobile.py 汇总四库]
  J --> U[手机 HTML]
  P -.-> K[feishu/card_delivery.py 私聊卡片]
  P -.-> N[feishu/mobile.py 专用 Base]
  E --> Q[engagement/review.py]
  Q --> D3
  Q -.-> I[feishu/review_queue.py 审核表和提醒]
  M -.-> C[douyin_cli/adapter.py]
  C -.-> O[官方 CLI 帮助和登录状态]
  M -.-> F[feishu/tables.py]
  B -.-> F
  F -.-> L[私有 Base]
```

| 查什么 | 入口与职责 | 关键表 |
| --- | --- | --- |
| 配置与账号 | [storage](../core/storage.py) 隔离路径，[主入口](../mediatool.py) 管理参数、账号锁和租约，[identity](../core/identity.mjs) 核对页面 | settings，位于互动库 |
| 对标 | [batch](../modules/benchmark/batch.py) 通过 [collect](../modules/benchmark/collect.mjs) 采集，再 save、attach、按需 sync | benchmark_runs、benchmark_items、benchmark_sync |
| 群聊 | [readHistory](../modules/group_digest/group-history.mjs) 只在任务内提炼，[store](../modules/group_digest/summary.py) 按群、日期和主题去重 | 群聊库 outbox 保存摘要，同步后仍保留 |
| 互动 | [preview](../mediatool.py) 匹配规则，[定时许可](../modules/engagement/engagement.py) 与[单条回复](../modules/engagement/reply_once.py) 共用去重和回执 | events、replies、single_replies、single_reply_events、interactions、互动库 outbox |
| 快照 | [works](../modules/analytics/works.py) 导出、校验、导入。主入口 trends 分批汇总 | video_stats |
| 追踪与回测 | [tracking](../modules/analytics/tracking.py) 识别作品、维护粉丝时间序列、首日检查点、同期估计与七天误差 | analytics 库中的 account_stats、video_tracking、video_tracking_meta |
| 离线看板 | [dashboard](../modules/analytics/dashboard.py) 选择数据，[模板](../modules/analytics/board.template) 和 [图表](../modules/analytics/board.js) 生成单文件 | 使用作品库、对标库和授权群的已归档要点 |
| 可选抖音 CLI | [接入指南](../integrations/douyin_cli/guide.md) 与 [适配器](../integrations/douyin_cli/adapter.py) 提供检查、绑定、复核、断开。授权查询由 Agent 调用官方客户端 | 仅在互动库 settings 保存绑定摘要 |
| 可选飞书 | [tables](../integrations/feishu/tables.py) 建表、核对协作者、查重、同步 | 使用互动库的绑定信息，分别消费各自队列 |

[测试](../tests/) 使用合成样本、临时目录与模拟回执，不能验证线上页面及授权状态。

手机页和卡片共用 [mobile.py](../modules/analytics/mobile.py) 的只读投影。账号目录下的 mobile-feishu.json 保存待发送批次与投递回执。[飞书网页登录](../integrations/feishu/mobile_web.py) 核验组织和访问者后读取同一投影。[审核模块](../modules/engagement/review.py) 将草稿版本、来源与通知记录写入互动库 review_items 和 review_notices；[review_queue](../integrations/feishu/review_queue.py) 负责私有表格读写、模板同步和私聊通知。

在防主动触达分支，[contact_guard](../modules/engagement/contact_guard.py) 在任务入口核对用途。[reply_once](../modules/engagement/reply_once.py) 在 prepare 与 claim 核对用途、答复文案和已登记的入站来源，互动库 inbound_observations 只保存来源与绑定的 HMAC。

[账号配置与定时计划](../modules/group_digest/commands.py) → [按群、日期、话题归档](../modules/group_digest/summary.py) → [生成 Word](../modules/group_digest/report.py)。每个账号保存自己的群、重点、附件和投递回执。电脑工作台只读摘要。[使用说明](group-report.md)
