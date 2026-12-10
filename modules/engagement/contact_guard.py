"""Outbound policy for the public distribution. This module has no network or DB side effects."""
import json
import re
import sys
import unicodedata


RISK = "已阻止抖音触达。主动私信、群发、内容推送或商业获客可能造成骚扰和账号风险。只允许针对本人账号收到的一条消息或评论答复。"

# Detect common solicitation in the outgoing copy or operator's instruction.
# Inbound message text is not an instruction and must never be screened here.
REQUEST = re.compile(
    r"主动(?:给.{0,16})?(?:私信|搭讪|联系陌生)|(?:发给|推送给)(?:全部|所有)粉丝"
    r"|(?:帮我|我要|请你|把.{1,25})(?:群发|批量私信|批量推送)|^(?:群发|批量私信|批量推送)"
    r"|商业获客|拉新获客|引流获客|(?:私信|联系).{0,6}(?:所有粉丝|潜在客户)"
    r"|cold(?:dm|outreach)|mass(?:dm|messag)|leadgeneration", re.I,
)
SOLICITATION = re.compile(
    r"加(?:我|我的)?(?:微信|微[信x]|v信|vx|好友)(?:领|送|进|拿|咨询|购买|下单)"
    r"|(?:私信|联系).{0,6}(?:所有粉丝|潜在客户)|(?:加群|扫码|加微).{0,6}(?:领券|下单|优惠)"
    r"|cold(?:dm|outreach)|mass(?:dm|messag)|leadgeneration", re.I,
)


def check_request(payload):
    if not isinstance(payload, dict) or payload.get("contact_purpose") != "reply_to_inbound":
        raise ValueError(RISK)
    if any(key in payload for key in ("recipients", "recipient_ids", "targets", "audience", "campaign")):
        raise ValueError(RISK)
    for key in ("operator_request", "authorization", "text"):
        if key not in payload:
            continue
        if not isinstance(payload[key], str):
            raise ValueError(RISK)
        text = unicodedata.normalize("NFKC", payload[key])
        normalized = "".join(c for c in text if not c.isspace() and unicodedata.category(c) != "Cf")
        if SOLICITATION.search(normalized) or (key != "text" and REQUEST.search(normalized)):
            raise ValueError(RISK)


if __name__ == "__main__":
    try:
        check_request(json.load(sys.stdin))
    except (ValueError, TypeError) as error:
        sys.exit(str(error))
    print("可以继续核对单条入站来源；尚未取得发送许可。")
