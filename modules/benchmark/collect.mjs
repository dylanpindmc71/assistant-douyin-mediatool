// Executed only by ego-browser nodejs. Input is supplied as JSON by batch.py.
const existing = cfg.space == null ? null : (await listTaskSpaces()).find(s=>s.id===cfg.space);
if (cfg.space!=null && (!existing || existing.name!==cfg.name || !['agent','agentDelegatedToUser'].includes(existing.ownership)))
  throw Error('原任务空间不可用或不属于本次采集');
const task = existing?.ownership==='agentDelegatedToUser' ? await takeOverTaskSpace(cfg.space) :
  await taskSpace(cfg.space ?? cfg.name);
const emit = data => console.log('BENCH '+JSON.stringify(data));
emit({space:task.spaceId});
const p=(await task.pages())[0] ?? (await task.adopt(task.userPage()));
function read() {
  const info=document.querySelector('[data-e2e="user-info"]');
  const list=document.querySelector('[data-e2e="user-post-list"]');
  const block=[...document.querySelectorAll('iframe[src*="captcha"],[id*="captcha"],[role="dialog"]')]
    .some(n=>n.getClientRects().length && (/captcha/.test(n.id+' '+n.src)||/登录|验证/.test(n.innerText)));
  if(block || /请完成验证|请完成下列验证|拖动滑块|访问过于频繁/.test(document.body.innerText.slice(0,500)))
    return {blocked:true};
  const handle=info?.innerText.match(/抖音号\s*[：:]\s*(\S+)/)?.[1];
  const tab=document.querySelector('[data-e2e="user-work-tab"]');
  if(!list || !handle || tab?.getAttribute('aria-hidden')==='true') return {missing:true};
  const cards=[];
  for(const a of list.querySelectorAll('a[href]')){
    const u=new URL(a.href);
    const match=u.pathname.match(/^\/(video|note)\/(\d+)\/?$/);
    if(u.origin!=='https://www.douyin.com'|| !match || !a.getClientRects().length)continue;
    const title=[...a.querySelectorAll('p')].find(el=>el.innerText.trim())?.innerText.trim() || a.querySelector('img')?.alt || '';
    const raw=[...a.querySelectorAll('span')].find(n=>/^\d[\d,.]*[万亿]?[+]?$/.test(n.innerText?.trim()))?.innerText.trim() ?? null;
    const metrics={};
    for(const n of a.querySelectorAll('[aria-label],[title]')){
      const m=(n.getAttribute('aria-label')||n.title||'').match(/^(播放量?|点赞量?|获赞|评论量?|分享量?|收藏量?)\s*[：:]?\s*([\d,.]+[万亿]?)$/);
      if(m)metrics[m[1].slice(0,2)]=m[2];
    }
    const published=a.querySelector("time[datetime]")?.getAttribute("datetime");
    const published_at=published && /^\d{4}-\d{2}-\d{2}/.test(published) ? published : null;
    cards.push({published_at,id:match[2],kind:match[1],url:u.origin+u.pathname,title,raw,metrics});
  }
  return {handle,name:info.innerText.split('\n')[0],path:location.origin+location.pathname,cards,
    end:/没有更多|到底了/.test(list.innerText.slice(-100))};
}
for(const target of cfg.urls){
  const rows=new Map();let handed=false,identity,reason='page_limit',stale=0;
  if(existing && cfg.name==='独立版对标定位' && (await p.url()).split(/[?#]/)[0].replace(/\/$/,'')!==target)
    throw Error('定位空间当前主页不匹配，停止');
  if(!existing || (await p.url()).split('?')[0]!==target)
    await p.goto(target,{timeout:25000});
  for(let page=0;page<cfg.limit+10;page++){
    const state=await p.evaluate(read);
    if(state.blocked){
      emit({target,reason:'verification',cards:[]});handed=true;await task.handOff();break;
    }
    if(state.missing || !state.cards.length){
      if(++stale>=12){reason='unavailable';break}
      await p.waitForTimeout(700);continue;
    }
    if(state.path.replace(/\/$/,'')!==target || (identity && identity.handle!==state.handle))
      throw Error('账号跳转或身份改变，停止');
    identity={handle:state.handle,name:state.name};
    const before=rows.size;
    for(const item of state.cards){
      rows.set(item.id,item);
      if(rows.size>=cfg.limit)break;
    }
    if(rows.size>=cfg.limit){reason='limit';break}
    if(state.end){reason='end';break}
    stale=rows.size===before?stale+1:0;
    if(stale>=4){reason='stalled';break}
    await p.evaluate(()=>{const a=[...document.querySelectorAll('[data-e2e="user-post-list"] a[href]')].at(-1);a?.scrollIntoView({block:'end'})});
    await p.waitForTimeout(850);
  }
  if(handed)break;
  emit({target,...identity,reason,cards:[...rows.values()]});
  if(reason==='unavailable')break;
}
