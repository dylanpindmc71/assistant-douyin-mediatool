# 定时检查与限定的一次回复

普通 cron 仅查看和拟稿，不得自行开启发送、批量处理或主动触达。用户没有提供平台明确允许此用途的依据时，在草稿处停止。

只有用户针对已收到的某一条消息或评论，明确要求在短时间内延时回复指定文案，且已核实平台允许时，才能使用以下流程。工具只管理许可，不能自行证明授权或操作页面。先读[单条流程](guide.md)，核对账号、原事件、历史和身份并取得本次租约。原文留存另需用户同意，未同意时用手动流程。

ENG 表示 `python3 -B modules/engagement/engagement.py --account "$ACCOUNT" --data-root "$DATA"`。参数用 JSON 标准输入。

1. ENG archive 使用单条流程的来源绑定字段，另加 original_text、nickname、source_time（含时区），仅保存在本地 interactions，返回 id。禁止导出原文。
2. 用户在交互会话中授权后才可 ENG enable。传同一组来源绑定字段、user_authorized=true、authorization、platform_allowed=true、platform_evidence（可核对的授权依据引用）。只允许单一目标、单一逐字文案，15 分钟失效。未取得依据不得填写确认值。
3. 独立任务须重新核验真实入站事件和发件历史，确保租约有效。ENG prepare 传 id，跳过已处理事件。仅限近 24 小时内具有稳定平台 ID 的来源。准备后 5 分钟内 ENG claim 传 id、identity_checked、history_checked、identity_receipt。仅当 send_once=true，立即在原官方页面执行已授权的那一次回复。许可已消费，自动回到 shadow。
4. 按单条流程用 ONCE record 记账，异常记 uncertain，禁止自动重试。取消或授权过期执行 TOOL pause。最后释放租约。定时检查不能生成新的授权或复用之前的许可。

v1.1 另提供按账号、文案和授权截止时间配置的[留言分流与审核](../../docs/review-inbox.md)。如使用该模式，按独立配置入口核实平台许可、原文留存和私聊范围。

防主动触达分支中，ENG prepare 和 claim 每次均需提供 contact_purpose=reply_to_inbound。巡检从真实收件入口 archive 后自动登记来源。旧记录缺少来源凭据时，回原收件箱核验后重新 archive 或 observe，再申请许可。参见[防误用约束](../../docs/contact-guard.md)。
