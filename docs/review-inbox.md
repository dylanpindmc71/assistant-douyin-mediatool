# 从巡检到管理员答复

首次启用时，告诉 Agent 你的抖音账号、允许留存的入站原文范围、默认回复、适用作品、巡检频率和授权截至时间。可以只在本机处理，也可以额外指定自己的飞书组织、管理员私聊和私有审核表。每个账号独立配置。

| 巡检发现什么 | 如何处理 |
| --- | --- |
| 问资料、按视频要求留口令、普通无明确诉求留言 | 巡检结合完整语境标为 routine，使用授权的默认文案。 |
| 有其他明确诉求，已有适用规则 | 标为 special 并指定实际匹配的规则。规则须已启用，关键词和生效时间均须吻合。 |
| 有其他明确诉求，现有规则答不了 | 标为 special，先写入本机 SQLite 形成编号待办。 |
| 拒绝联系、系统通知、自己发出的内容或身份不明 | 跳过。 |

**本机通知**由巡检 Agent 在当轮任务结果列出编号和简短诉求，管理员也可随时查询。**飞书通知**在当轮归档后执行同步，先写私有多维表格，再向绑定私聊发可点击的记录链接。手机上在「本次回复」写草稿，勾「确认发送」。下次成功同步时读回。周期取决于自己设置的巡检频率。

本机可说「给 23 号拟稿……」或「确认 23 号用这个答复」。同一平台入站 ID 重复出现时沿用原编号。不同来源分别处理。两端相同草稿合并，不同草稿保留两版，管理员选择后重新确认。选中的版本在发送前再次核对。回执不明标待核实；有明确发送回执才显示已回复或已送达。需要以后复用时，另填「模板关键词」并勾「存为模板」，或告诉本机 Agent 新增、修改、停用哪条规则。

## 配置入口

从发行仓库执行，使用[首次安装](../INSTALL.md)中的 ACCOUNT、DATA 和 tool 函数。

~~~sh
eng() { python -B -m modules.engagement.engagement --account "$ACCOUNT" --data-root "$DATA" "$@"; }
~~~

先核实平台允许的用途和原文留存授权。仅由管理员执行 `eng review-config`，标准输入为 JSON。首次配置提供实际的 `account`、`authorized=true`、`default_reply`、`platform_allowed=true`、`platform_evidence`（依据）、`authorization`（用途和范围）及 `until`（管理员指定的到期时间，以 Unix 秒表示）。已有单条许可先等待完成或暂停。用 `tool pause` 停止发送，续期需重新授权。旧的 15 分钟[逐条授权流程](../modules/engagement/scheduled.md)仍可单独使用。

**本机方式**完成上述配置即可。**飞书方式**先按[飞书指南](feishu.md)完成审核 Base 的私有权限核验。额外传 `target`（当前应用 app_id、登录人的 open_id、接收提醒的 chat_id）和 `publish_originals=true`。已启用本机后，再次配置只需传账号、授权标记、完整目标和原文同步许可；已有待办时还需 `include_existing=true`。管理员应先核对可见原文的协作者。CLI 会核验当前用户、私聊与 Base 范围，并建立「留言待回复」表。

## 巡检 Agent 每轮怎么做

1. 核对账号与来源，`tool begin-run` 取得租约。按当前范围读取真实入站消息，结合完整原文与作品语境判读。拒绝联系、测试来源和历史消息按既有边界排除。
2. `eng archive` 传[来源字段](../modules/engagement/guide.md)、入站核验、nickname、original_text、带时区的 source_time、assessment（routine/special/skip）；有适用模板时传 matched_rule。在飞书模式先执行 `eng review-rules` 更新规则。
3. 当轮执行 `eng review-sync`，用 `eng review-list` 取得本机待办和需核实的通知回执。同步中断也要在本机显示编号。管理员在本机用 `review-edit` 提交 number、version、text、confirm；冲突时可加 pick（local 或 phone）。在手机「冲突选择」填当前版本号和「本地」或「手机」再确认。
4. 对已授权的默认或模板答复，以及已确认的人工答复，按来源 id 执行 prepare、claim，两次均需传 contact_purpose=reply_to_inbound。只处理已从收件入口登记过的真实事件。人工待办须使用 prepare 返回的 review_version。重新核对原会话、历史和身份，只在取得 send_once 后逐字发送一次。用 reply_once 的 record 保存实际回执。已确认的旧待办可用 `eng review-source` 按编号定位。完成后再同步状态，结束租约。在本机结果中列出待办和未覆盖范围。
5. `eng review-rule-edit` 用 kind、keywords、reply、enabled 和 previous 管理模板；新建时 previous 为 null，修改时填旧值。`review-template` 可依编号、版本和关键词将已有成功回复存为模板。只有明确选择复用时才新增模板。
