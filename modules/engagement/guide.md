# 单条被动回复

本流程不发送 HTTP 消息、不启用自动回复；Agent 用 ego-browser 官方页面完成一次动作。用户必须指定目标和逐字文案；已有明确授权无需再问。重测需单独明确授权，普通“回复”不能推断为允许重复发送。

命令 ONCE：`python3 <Skill目录>/modules/engagement/reply_once.py --account <唯一抖音号> --data-root <与TOOL相同的私有数据目录>`。JSON 经 stdin 传入，以下是字段说明，不是可直接发送的模板。

1. `TOOL status` 确认 shadow；其他模式先 pause。获取 begin-run 账号租约，最终 end-run，过期停止。读取 ego-browser Skill 和 CLI 文档，在对应 profile 独立任务空间操作。核对官方域名、发件人唯一抖音号、profile 和接收方唯一抖音号，不能仅信昵称。
2. 私信：私信管理 → 对话 → 对方主页核对稳定身份 → 回到对话核对来信及发件历史。评论：评论管理 → 指定作品 → 指定评论 → 核对评论作者稳定身份、作品及原评论 → 打开该评论的“回复”，核对输入框目标。禁止固定 nth=0 或按昵称猜目标；存在 shadow root 时按当前页面实际结构定位。
3. 为来源取得稳定 `target_id`（私信 message ID / 评论 ID），评论还需 `video_id`。取得平台稳定 ID 后，在已核对的收件箱或「收到的评论」执行 ONCE observe，传 account、profile、channel、peer_id、target_id、direction=inbound、inbound_checked=true、surface（dm_inbox 或 received_comments），评论另传 video_id。缺少平台 ID 时停止。不要用“刚刚”、昵称、文案或随机编号冒充平台 ID。不确定唯一目标就停。
4. `ONCE prepare` 输入：`contact_purpose=reply_to_inbound, direction=inbound, inbound_checked=true, account, profile, peer_id, channel=dm|comment, target_id, text`（评论另有 video_id），以及 `request_id`（同次请求重试复用）、`user_authorized=true`、`authorization`（用户授权引用或简述，不含私密原消息）。返回 ticket、state。reused=true 时根据原状态继续；sending/uncertain/visible/delivered 绝不再次发送。
5. 历史冲突先 `ONCE history`。不删库、不清旧账。用户明确同意重测后，沿用目标，换 request_id，附 `retest_of`（最近一次 ticket）、`retest_reason`、`retest_authorized=true`。当前平台事件一旦已有可见或送达回执，重新授权也不可再发。其他历史冲突及旧私信账本仍需核对。sending/uncertain 必须先核查结果并 record；预留但确定未执行 claim 的可 cancel。旧的手工测试 JSON 仅作旁证，不伪造新的发送回执；过去的成功操作不得在本次安装中重放。
6. 输入文案后、实际点击前重新核对账号、接收方、原目标、逐字文案、发件历史和租约。`ONCE claim` 传 ticket 和第4步的绑定字段，加 `identity_checked=true, history_checked=true, identity_receipt=<脱敏核对证据引用>`。只在返回 send_once=true 时执行一次发送。许可五分钟有效、一次性消费；第二次 claim 会拒绝。停止/取消任务时，不继续消费已获得的许可。
7. `ONCE record` 传 ticket、evidence、receipt（脱敏证据路径/平台回执引用）。私信气泡仅 `sender_echo` → visible；评论必须确认原评论下面出现本账号的嵌套回复，记 `nested_author_reply` → visible。对方明确确认本条用 recipient_ack、平台明确本条送达用 platform_delivered → delivered。异常、崩溃、点击结果不明记 uncertain；禁止自动重试。sender_echo 不能宣称送达。
8. 完成后结束租约、按 ego-browser 规则清理任务空间。报告目标、实际文案、可见/送达证据和未验证部分；最后 `TOOL status` 确认仍 shadow。记账不会修改 verified 或 platform_authorized。

本地 SQLite `single_replies` 保存状态与关联，`single_reply_events` 追加每次状态证据；目标和文案存 HMAC，授权摘要及回执引用为本地明文，勿放隐私内容。新流程不会删除旧 replies/events；人工成功私信会保守占用旧 greeting 去重键，避免未来自动问候再次发送。该副作用可能让该人的后续自动问候跳过，属于有意的保守行为。

该 CLI 信任 Agent 提供的页面核对结果，不能自己证明用户授权或页面身份；不得把脚本字段当作浏览器核对的替代品。
