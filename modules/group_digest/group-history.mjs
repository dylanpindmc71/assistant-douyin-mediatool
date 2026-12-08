// Read the authorized group's visible Douyin web messages in the existing Ego task space.
export async function readHistory(page, group, allowed, family, since = Date.now() - 86400000) {
  const suffix = /^(?:[（(]\d+[)）]|\d+)?群?$/u;
  if (!allowed.includes(group) && !(family && group.startsWith(family) && suffix.test(group.slice(family.length)))) {
    throw Error("群名不在白名单");
  }
  const seen = new Map();
  let previous = "";
  let reason = "达到分页预算";
  let complete = false;
  for (let index = 0; index < 100; index++) {
    const batch = await page.evaluate(groupName => {
      const visible = n => n && n.getClientRects().length && getComputedStyle(n).visibility !== "hidden";
      const headers = [...document.querySelectorAll('[class*="RightPanelHeadertitle"],[class*="chat-header"]')];
      if (!headers.some(n => visible(n) && n.innerText.split("\n").some(t => t.trim() === groupName))) {
        throw Error("需要重新核对当前会话标题");
      }
      const items = [...document.querySelectorAll('[class*="messageMessageBoxmessageBox"],[class*="box-item-message"]')].filter(visible);
      const rows = items.map(n => ({
        author: n.querySelector('[class*="avatarName"]')?.innerText || "",
        time: n.querySelector("time")?.dateTime || n.querySelector('[class*="TimetimeLayout"]')?.innerText || "",
        text: n.querySelector('[data-e2e="msg-item-content"]')?.innerText ?? n.innerText,
        quote: n.querySelector('[class*="RefContainerrefTextContainer"]')?.innerText || "",
      }));
      let scroll = items.at(0)?.parentElement;
      while (scroll && scroll.scrollHeight <= scroll.clientHeight+1) scroll = scroll.parentElement;
      const top = scroll?.scrollTop;
      if (scroll) scroll.scrollBy(0, -Math.max(200, scroll.clientHeight * 0.8));
      return {rows,top,explicitStart: scroll && /没有更多历史消息|已到最早消息/.test(scroll.innerText)};
    }, group);
    for (const row of batch.rows) {
      const stamp = /^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(row.time) ? Date.parse(row.time) : NaN;
      if (Number.isFinite(stamp) && stamp < since) {
        complete = true;
        reason = "跨过24小时边界";
        continue;
      }
      seen.set(JSON.stringify([group,row.author,row.time,row.text,row.quote]), row);
    }
    if (complete || batch.explicitStart) {
      if (batch.explicitStart) reason = "已到可见历史起点";
      complete = true;
      break;
    }
    const signature = JSON.stringify([batch.top,batch.rows[0],batch.rows.length]);
    if (signature === previous) {reason = "滚动后无新增，无法证实覆盖完整";break;}
    previous = signature;
    await page.waitForTimeout(300);
  }
  return {group, complete, reason, rows:[...seen.values()]};
}
