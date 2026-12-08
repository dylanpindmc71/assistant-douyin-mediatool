const ORIGIN = "https://www.douyin.com";
export async function verify({taskSpace,listTaskSpaces}, id, config) {
  const info=(await listTaskSpaces()).find(s=>s.id===id);
  if (!info || info.profileId!==config.profileId || info.ownership!=="agent")
    throw Error("账号配置或空间控制权无法确认");
  const task=await taskSpace(id);
  const page=task.page("p1");
  await page.goto(ORIGIN+"/user/self",{timeout:15000});
  await page.waitForFunction(()=>Array.from(document.querySelectorAll("span")).some(n=>
    !n.childElementCount && n.getClientRects().length && /^抖音号\s*[：:]\s*\S+$/.test(n.innerText.trim())
  ),undefined,{timeout:10000});
  const ok=await page.evaluate(account=>{
    const handles=new Set([...document.querySelectorAll("span")].filter(n=>!n.childElementCount &&
      n.getClientRects().length && getComputedStyle(n).visibility!=="hidden")
      .map(n=>n.innerText.trim().match(/^抖音号\s*[：:]\s*(\S+)$/)?.[1]).filter(Boolean));
    return location.origin==="https://www.douyin.com" && location.pathname==="/user/self" &&
      handles.size===1 && handles.has(account);
  },config.account);
  if (!ok) throw Error("账号身份校验失败");
  return {spaceId:id,account:config.account};
}
