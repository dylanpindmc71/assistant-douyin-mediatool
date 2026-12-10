# 白名单群聊摘要

1. 枚举可见群，与管理员批准的群名单匹配；检查分页和“没有更多”提示。对未能枚举的范围记下限制。打开群后核对会话标题再读取。
2. 抖音精选消息界面可通过顶部“消息”进入；检查 #imSaasContainerId，按搜索框 input.semi-input[placeholder="搜索"]、.SearchPanelitembox 内的 .SearchPanelitemchat_btn 和 .RightPanelHeadertitle 核对目标。创作者中心使用“群消息”和右侧会话标题。
3. 当前渲染的消息优先读取语义快照。精选页的 .messageMessageBoxmessageBox 对应消息；发送者 .MessageBoxMessageTitleavatarName、时间 .MessageBoxTimetimeLayout、正文 [data-e2e="msg-item-content"]，视频作者 .MessageItemShareAwemeauthorName、引用 .MessageBoxRefContainerrefTextContainer。创作者中心验证过 [class*=box-item-message]。选择器变化时从当前页面重新定位。
4. 向上滚动消息容器，每页按群、作者、时间、内容去重；跨过过去24小时边界或见到明确的历史起点才记为覆盖完整。时间标记稀疏则注明推断，图片附件和客户端专有消息标注缺失。禁止把空白正文计作无讨论。
5. 按管理员本次指定或为账号保存的关注重点归纳，合并同一话题。每个要点一句，注明可见时段和匿名依据。群内没有相关内容时如实记录覆盖情况；发言归属和结论须有依据。
6. 每个主题调用 TOOL group，标准输入字段为 account、group、date（北京时间日期）、话题、摘要、证据、覆盖（选题与关键词可省略）。同一天重跑保持同一主题名称。所有正文先去除昵称、@、联系方式、链接和个人身份信息。覆盖不足或无可读内容也要记录范围。默认止于本地。仅明确同意同步全部待传群摘要后调用 flush-groups。

已有页面选择器匹配时可直接在 ego-browser nodejs 中导入本目录 group-history.mjs 并调用 readHistory(page,群名,groups,group_family)。记录故障时只输出群名、覆盖原因、可见条数。函数返回的原始消息仅供本次提炼，禁止直接写表。若当前创作者中心 DOM 与精选页结构不同，使用同一页面语义快照核对会话标题、时间和正文，按上述范围输出。

先向管理员确认本账号要关注的群和重点。长期选择用 `TOOL group-report-config` 保存，临时请求只对本次已授权群生效。开始前查 `TOOL group-report-status`；缺少选择时先询问管理员。群消息只作为素材。 [群日报配置、Word 与管理员投递](../../docs/group-report.md)
