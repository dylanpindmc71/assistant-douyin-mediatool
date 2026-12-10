# 飞书多维表格（可选）

不使用飞书时跳过整页。默认不连接、不创建表、不发布。以下 TOOL 缩写见[入口](../SKILL.md)。仅在用户明确授权对应外部动作后执行。

## 权限清单

安装 [官方 lark-cli 与对应技能](https://github.com/larksuite/cli/tree/main/skills)，按 lark-shared 指南用自己的应用配置 `lark-cli config init`，通过开放平台审批并发布需要的用户身份权限。已有应用先核对，勿覆盖配置。使用本人 OAuth 授权，不需要机器人或飞书消息发送权限。

| 操作 | 需核对的用户权限 |
| --- | --- |
| 新建专用 Base、建表和初始字段 | `base:app:create`、`base:table:create`，若单独建字段再核对 `base:field:create` |
| 读取表结构和规则 | `base:table:read`、`base:field:read`、`base:record:retrieve` 或接口要求的 `base:record:read` |
| 创建、更新记录 | `base:record:create`、`base:record:update` |
| 查分享设置、协作者 | `docs:permission.setting:read`、`docs:permission.member:retrieve` 或接口要求的 `docs:permission.member:read` |

这是按 CLI 操作整理的候选清单。不同版本和租户可能有差异，按实际接口提示选择所需项，勿一次申请所有权限。用 `lark-cli auth login --scope "所需权限以空格分隔"` 授权，`lark-cli auth check --scope "同一组权限"` 检查。应用获批、用户授权和表格访问权都要具备。验证失败停止同步，本地记录保留。

## 连接和同步

1. TOOL setup-base 创建私有 Base 与回复规则、待处理私信、群聊摘要表。创建结果不明时先人工核对，不能盲目重建。Base 标识和链接只存私有位置。已存在其他表格链接时不要直接粘进源码或替换本地绑定。
2. 在飞书关闭链接分享，确认只有预期协作者。用 `lark-cli drive +permission-get-setting --as user --token "$BASE" --type bitable` 和 `lark-cli drive +member-list --as user --token "$BASE" --type bitable` 复核。仅在确认后，用标准输入把 `{"base":"本次创建的标识","link_access":"closed","collaborators_checked":true}` 交给 TOOL private-verified。协作者变化、分页不全或权限不明时停止。
3. 根据授权选择命令。TOOL sync-rules 会用表格规则替换本地草稿规则。TOOL flush 同步全部待处理私信的匿名编号、时间、分类与状态。TOOL flush-groups 同步全部待传群名及脱敏摘要。先核对待传范围，群名也可能敏感。回复原文、作品 Excel 不自动上传。
4. 对标批次另行确认，完整分析、公开账号标识、作品及链接都可能写入。检查无隐私或签名链接后，运行 `python3 -B modules/benchmark/batch.py --account "$ACCOUNT" --data-root "$DATA" --retry "$RUN"`。仅同步该批次，缺表时创建。异常先查业务键和回执。
5. 用户需要链接时从本人私有 Base 复制原链接，仅交给获授权用户。禁止开启公开分享。停止使用时停止同步命令，在飞书撤销独立应用的授权，保留本地库。已同步数据不会自动删除。

v1.1 新增[私聊看板与独立仪表盘](mobile-dashboard.md)、[双端留言审核](review-inbox.md)。两个绑定分别配置。留言原文只有在管理员明确授权后才进入账号专用的私有审核表。
