#!/usr/bin/env python3
"""Generate the public crawler status page and machine-readable status API."""

from __future__ import annotations

import json
from pathlib import Path

from build_site import page_shell
from chumei_lib import ROOT, load_env
from site_paths import build_site_dir
from source_status import build_status_payload


OUT_API = build_site_dir() / "api" / "status.json"
OUT_PAGE = build_site_dir() / "status" / "index.html"


STYLE = r"""
<style>
.status-page{padding-bottom:48px}.status-page .hero p{max-width:820px}.status-snapshot{display:block;margin-top:6px;font-size:.8rem;color:var(--color-text-muted)}.status-search input{width:100%;height:32px;border:1px solid var(--color-border-subtle);background:var(--color-surface);color:var(--color-text-primary);border-radius:var(--radius-sm,8px);padding:0 var(--space-3,12px);font:inherit;font-size:.8rem}.status-search input::placeholder{color:var(--color-text-muted)}.status-static{cursor:default}.status-static::before{display:none}.status-static:hover{background:var(--color-surface)}.status-service-note,.status-note{margin:8px 0 0;color:var(--color-text-secondary);font-size:.84rem;line-height:1.55}.status-note{margin-top:18px}.status-count{margin:10px 0 2px;color:var(--color-text-muted);font-size:.8rem}.status-message{min-height:1.3em;margin:4px 0;color:var(--color-text-muted);font-size:.82rem}.status-src-table{margin-top:8px;border-top:1px solid var(--color-border-subtle)}.status-src-head,.status-src-row{display:grid;grid-template-columns:minmax(200px,1.3fr) 140px 120px minmax(130px,1fr) minmax(150px,1fr) 120px;gap:10px;align-items:center}.status-src-head{position:sticky;top:0;z-index:5;padding:6px;border-bottom:2px solid var(--color-border-strong);background:var(--color-canvas)}.status-src-head span{font-size:.82rem;font-weight:600;color:var(--color-text-muted);white-space:nowrap}.status-src-row{padding:10px 6px;border-bottom:1px solid var(--color-border-subtle);min-height:64px}.status-src-row:hover{background:var(--color-surface-soft)}.status-src-row>*{min-width:0}.status-name{font-size:.95rem;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.status-sub{margin-top:2px;color:var(--color-text-muted);font-size:.8rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.status-backend{font-size:.82rem;color:var(--color-text-secondary)}.status-row-status{position:relative}.status-chip{display:inline-flex;align-items:center;gap:5px;width:max-content;border-radius:var(--radius-pill);padding:3px 8px;background:var(--color-surface-soft);font-size:.8rem;font-weight:600}.status-chip::before{content:"";width:6px;height:6px;border-radius:50%;background:#6a9f75}.status-chip.due::before{background:#d1993f}.status-chip.error::before{background:#c94d4d}.status-error-details{margin-top:2px;color:#b54848;font-size:.75rem}.status-error-details summary{cursor:pointer;list-style:none}.status-error-details summary::-webkit-details-marker{display:none}.status-error-details>div{position:absolute;z-index:20;top:100%;left:0;width:min(360px,calc(100vw - 32px));padding:10px 12px;border:1px solid var(--color-border-subtle);border-radius:var(--radius-md);background:var(--color-surface-raised);box-shadow:var(--shadow-raised);color:var(--color-text-secondary);font-size:.8rem;line-height:1.5;overflow-wrap:anywhere}.status-time{font-size:.8rem;font-variant-numeric:tabular-nums}.status-time .status-sub{font-size:.8rem}.status-weight{display:grid;grid-template-columns:44px minmax(28px,1fr) 44px;align-items:center;gap:4px}.status-weight-value{grid-column:2;text-align:center;font-size:.9rem;font-weight:650;font-variant-numeric:tabular-nums}.status-weight-remove{grid-column:1;grid-row:1}.status-weight-add{grid-column:3;grid-row:1}.status-weight-own{grid-column:1/-1;text-align:center;font-size:.75rem;color:var(--color-text-muted)}.status-fetch{min-width:44px;height:44px;padding:0 7px;border:1px solid var(--color-border-strong);border-radius:var(--radius-pill);background:none;color:var(--color-text-primary);font:inherit;font-size:1.1rem;font-weight:600;cursor:pointer}.status-fetch:hover{background:var(--color-surface-soft)}.status-fetch:disabled{opacity:.42;cursor:not-allowed}.status-more{display:block;margin:14px auto;min-height:32px}@media(max-width:900px){.status-src-head,.status-src-row{grid-template-columns:minmax(170px,1.2fr) 115px 116px 140px 150px 112px}}@media(max-width:1100px){.status-src-head{display:none}.status-src-table{margin-top:4px}.status-src-row{grid-template-columns:minmax(0,1fr) auto 132px;grid-template-areas:"name status action" "backend backend action" "recent recent recent" "next next next";gap:3px 8px;padding:9px 0;min-height:0}.status-row-name{grid-area:name}.status-backend{grid-area:backend}.status-row-status{grid-area:status}.status-recent{grid-area:recent}.status-next{grid-area:next}.status-weight{grid-area:action;align-self:center}.status-name{font-size:.87rem}.status-backend,.status-time{font-size:.8rem}.status-time>div{display:inline}.status-time .status-sub{margin-left:8px}.status-time .status-sub::before{content:"· ";}.status-note{margin-top:12px}}
.status-overview{margin:10px 0 24px}.status-tech{margin:18px 0 0;border:1px solid var(--color-border-subtle);border-radius:var(--radius-md);padding:0 16px}.status-tech>summary{min-height:48px;display:flex;align-items:center;cursor:pointer;font-weight:650;color:var(--color-text-primary)}.status-tech[open]{padding-bottom:16px}.status-tech>.status-apify{margin-top:4px}.status-section-head{display:flex;align-items:end;justify-content:space-between;gap:16px;margin:22px 0 10px}.status-section-head h2{margin:0;font-size:1.18rem;flex-shrink:0;white-space:nowrap}.status-section-head p{margin:0;color:var(--color-text-secondary);font-size:.875rem;line-height:1.6}.status-total-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}.status-total,.status-method-card,.status-apify{border:1px solid var(--color-border-subtle);border-radius:var(--radius-md);background:var(--color-surface)}.status-total{padding:13px 14px}.status-total span{display:block;color:var(--color-text-muted);font-size:.82rem}.status-total strong{display:block;margin-top:2px;font-size:clamp(1.65rem,3vw,2.3rem);line-height:1.1;font-variant-numeric:tabular-nums}.status-apify{display:grid;grid-template-columns:minmax(220px,1.3fr) repeat(3,minmax(130px,1fr));gap:16px;align-items:center;margin-top:10px;padding:16px}.status-apify.is-exhausted{border-color:#c98a58;background:color-mix(in srgb,var(--color-surface) 88%,#c98a58 12%)}.status-apify h3{margin:0;font-size:.95rem}.status-apify-main strong{display:block;margin:5px 0 2px;font-size:clamp(1.75rem,3.5vw,2.6rem);line-height:1;font-variant-numeric:tabular-nums}.status-apify-main span,.status-apify-stat span{display:block;color:var(--color-text-muted);font-size:.8rem}.status-apify-stat strong{display:block;margin-top:4px;font-size:.95rem;font-variant-numeric:tabular-nums}.status-quota-bar{height:6px;margin-top:10px;border-radius:999px;background:var(--color-border-subtle);overflow:hidden}.status-quota-bar i{display:block;height:100%;background:#c26d43}.status-method-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.status-method-card{min-width:0;padding:13px 14px;color:inherit;text-align:left;font:inherit;cursor:pointer}.status-method-card:hover,.status-method-card[aria-pressed="true"]{border-color:var(--color-border-strong);background:var(--color-surface-soft)}.status-method-title{display:flex;align-items:start;justify-content:space-between;gap:8px}.status-method-title strong{font-size:.9rem}.status-method-title span{flex:0 0 auto;border-radius:var(--radius-pill);padding:2px 7px;background:var(--color-surface-soft);color:var(--color-text-secondary);font-size:.75rem}.status-method-count{display:flex;align-items:baseline;gap:6px;margin-top:10px}.status-method-count b{font-size:2rem;line-height:1;font-variant-numeric:tabular-nums}.status-method-count span{color:var(--color-text-secondary);font-size:.875rem}.status-method-meta{margin-top:8px;color:var(--color-text-secondary);font-size:.875rem;line-height:1.5}.status-method-api{margin-top:3px;color:var(--color-text-secondary)}@media(max-width:900px){.status-total-grid{grid-template-columns:repeat(3,minmax(0,1fr))}.status-method-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.status-apify{grid-template-columns:repeat(2,minmax(0,1fr))}.status-apify-main{grid-column:1/-1}}@media(max-width:700px){.status-section-head{display:block}.status-section-head p{margin-top:4px}.status-total-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.status-method-grid{grid-template-columns:1fr 1fr}.status-apify{grid-template-columns:1fr 1fr;gap:12px}.status-method-card{padding:11px}.status-method-title{display:block}.status-method-title span{display:inline-block;margin-top:5px}.status-method-count b{font-size:1.65rem}}
.status-chip.blocked::before{background:#c26d43}
.status-help{margin:12px 0 0;max-width:820px;color:var(--color-text-secondary);font-size:.88rem;line-height:1.7}.status-help summary{cursor:pointer;color:var(--color-text-brand);font-weight:600;min-height:32px;display:flex;align-items:center}.status-help p{margin:4px 0 0}
.data-failed .status-overview,.data-failed .status-page>.filters,.data-failed .status-sort-mobile,.data-failed .status-src-table,.data-failed .status-incidents,.data-failed .status-page>.status-note,.data-failed #snapshot-warning{display:none}
.status-apify-accounts{grid-column:1/-1;border-top:1px solid var(--color-border-subtle);padding-top:12px}.status-apify-accounts h4{margin:0 0 8px;font-size:.82rem;color:var(--color-text-muted)}.status-apify-account{display:grid;grid-template-columns:minmax(110px,1fr) auto auto auto;gap:12px;align-items:center;padding:7px 0;border-top:1px solid var(--color-border-subtle);font-size:.8rem}.status-apify-account:first-of-type{border-top:0}.status-apify-account strong{font-size:.8rem}.status-apify-account span{color:var(--color-text-secondary);font-variant-numeric:tabular-nums}.status-apify-account .is-ok{color:#6a9f75}.status-apify-account .is-bad{color:#c26d43}.status-apify-shares{grid-column:1/-1;border-top:1px solid var(--color-border-subtle);padding-top:12px}.status-apify-shares h4{margin:0;font-size:.82rem;color:var(--color-text-muted)}.status-apify-shares>p{margin:3px 0 10px;color:var(--color-text-secondary);font-size:.8rem;line-height:1.5}.status-apify-share-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.status-apify-share strong{display:block;font-size:.8rem}.status-apify-share span{display:block;margin-top:2px;color:var(--color-text-secondary);font-size:.8rem;font-variant-numeric:tabular-nums}.status-apify-share .status-quota-bar{margin:7px 0 5px}.status-apify-share .status-apify-share-month{color:var(--color-text-muted)}@media(max-width:700px){.status-apify-share-grid{grid-template-columns:1fr;gap:10px}.status-apify-account{grid-template-columns:1fr auto;gap:3px 10px}.status-apify-account .status-apify-reset{grid-column:1/-1}}
.status-method-title{display:flex;flex-direction:column;align-items:flex-start;gap:6px}.status-method-title span{max-width:100%;margin-top:0;white-space:normal;line-height:1.35;overflow-wrap:anywhere}
.status-incidents{margin:14px 0 0}.status-incident{border:1px solid var(--color-border-subtle);border-radius:var(--radius-md);padding:12px 14px;margin-top:8px}.status-incident.is-major{border-color:color-mix(in srgb,#c94d4d 45%,var(--color-border-subtle));background:color-mix(in srgb,var(--color-surface) 90%,#c94d4d 10%)}.status-incident.is-minor{border-color:color-mix(in srgb,#d1993f 45%,var(--color-border-subtle));background:color-mix(in srgb,var(--color-surface) 92%,#d1993f 8%)}.status-incident-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.status-incident-head strong{font-size:.95rem}.status-incident-badge{border-radius:var(--radius-pill);padding:2px 8px;font-size:.75rem;font-weight:700;color:#fff}.is-major .status-incident-badge{background:#c94d4d}.is-minor .status-incident-badge{background:#d1993f}.status-incident p{margin:6px 0 0;color:var(--color-text-secondary);font-size:.84rem;line-height:1.55}.status-incident-until{display:block;margin-top:6px;color:var(--color-text-muted);font-size:.8rem;font-variant-numeric:tabular-nums}.status-incident-none{margin:14px 0 0;color:var(--color-text-muted);font-size:.8rem}.status-incident-none::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:#6a9f75;margin-right:7px}
.status-apify-contribute{display:inline-block;margin-top:7px;font-size:.82rem;font-weight:650}
.status-sort-button{display:flex;align-items:center;gap:5px;width:100%;min-height:36px;padding:4px 0;border:0;background:none;color:var(--color-text-muted);font:inherit;font-size:.82rem;font-weight:600;text-align:left;cursor:pointer;white-space:nowrap}.status-sort-button:hover,.status-sort-button[aria-pressed="true"]{color:var(--color-text-primary)}.status-sort-button:focus-visible,.status-sort-mobile select:focus-visible,.status-sort-direction:focus-visible{outline:2px solid var(--color-text-primary);outline-offset:3px}.status-sort-arrow{display:inline-flex}.status-sort-mobile{display:none;align-items:center;gap:8px;margin:10px 0;font-size:.8rem}.status-sort-mobile select,.status-sort-direction{min-height:44px;border:1px solid var(--color-border-subtle);border-radius:var(--radius-sm,8px);padding:6px 10px;background:var(--color-surface);color:var(--color-text-primary);font:inherit}.status-sort-direction{cursor:pointer}@media(max-width:1100px){.status-sort-mobile{display:flex}}
</style>
"""


SCRIPT = r"""
<script>
(() => {
  const state={data:null,auth:false,weights:{},myWeights:{},quota:null,pending:false,filter:'',platform:'',status:'',backend:'',limit:120,sort:'status',direction:'asc'};
  const fmtTime=value=>{if(!value)return '尚無紀錄';const d=typeof value==='number'?new Date(value*1000):new Date(value);return isNaN(d)?'尚無紀錄':new Intl.DateTimeFormat('zh-TW',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:'Asia/Taipei'}).format(d)};
  const fmtInterval=h=>{if(h==null)return '累積中';if(h<48)return `${h.toFixed(Number.isInteger(h)?0:h<10?1:0)} 小時`;return `${(h/24).toFixed(h<96?1:0)} 天`};
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const chip=(label,count,value,kind)=>`<button class="fchip" data-${kind}-filter="${esc(value)}" aria-pressed="${value===''?'true':'false'}"><span class="fchip-label">${label}</span><span class="fchip-count">${Number(count).toLocaleString()}</span></button>`;
  function renderSummary(){
    const d=state.data,c=d.counts,a=d.apify||{},usage=d.apiUsage||{},inc=d.incidents||[];
    document.querySelector('#status-incidents').innerHTML=inc.length?inc.map(i=>{const tech=/Apify|額度|quota/i.test(i.title+' '+i.detail);const title=tech?'部分社群來源更新較慢':i.title;const detail=tech?'部分來源的更新間隔暫時拉長，活動與貼文仍會持續更新。':i.detail;return `<article class="status-incident ${i.severity==='major'?'is-major':'is-minor'}"><div class="status-incident-head"><span class="status-incident-badge">${i.severity==='major'?'暫停中':'降速中'}</span><strong>${esc(title)}</strong></div><p>${esc(detail)}</p>${i.until?`<span class="status-incident-until">預計 ${fmtTime(i.until)} 恢復嘗試</span>`:''}</article>`}).join(''):'<p class="status-incident-none">目前沒有額度或冷卻事件；資料新鮮度請看下方覆蓋指標。</p>';
    document.querySelector('#status-totals').innerHTML=[['監測來源',c.sources],['正常更新',c.fresh],['排隊中',c.due],['暫停中',c.blocked],['錯誤',c.errors]].map(([label,value])=>`<article class="status-total"><span>${label}</span><strong>${Number(value).toLocaleString()}</strong></article>`).join('');
    const lead=document.querySelector('#status-lead');if(lead)lead.textContent=`${Number(c.sources).toLocaleString()} 個來源中，${Number(c.fresh).toLocaleString()} 個正常更新。`;
    document.querySelector('#status-filters').innerHTML=chip('全部',c.sources,'','status')+chip('正常更新',c.fresh,'ok','status')+chip('排隊中',c.due,'due','status')+chip('暫停中',c.blocked,'blocked','status')+chip('錯誤',c.errors,'error','status');
    const coverage=d.coverage||{},stories=d.coverageByKind?.instagram_story||{};
    document.querySelector('#coverage-note').textContent=`最近 24 小時成功 ${coverage.success24h||0} / ${c.sources||0}；7 天內 ${coverage.success7d||0}。未達各來源更新目標 ${coverage.missedTarget||0}（${coverage.missedTargetPercent||0}%），超過兩倍間隔 ${coverage.overdueTwoIntervals||0}；無成功紀錄 ${coverage.neverSucceeded||0}。限動 24 小時內成功 ${stories.success24h||0} / ${stories.sources||0}，${stories.storyTargetsOver24h||0} 個來源間隔超過 24 小時，無法保證捕捉每則限動。額度等待 ${coverage.quotaWait||0}、帳號無法取得 ${coverage.accountUnavailable||0}、抓取錯誤 ${coverage.fetchErrors||0}。連續三次無內容 ${coverage.emptySuccessStreaks||0}（需檢查，也可能沒有新內容）。成功只代表端點查詢成功。`;
    const platforms=['Instagram','Facebook','Threads','X','校園公告'];
    document.querySelector('#platform-filters').innerHTML=chip('全部',c.sources,'','platform')+platforms.map(name=>chip(name,d.sources.filter(s=>s.platform===name).length,name,'platform')).join('');
    const used=Number(a.usedUsd||0),limit=Number(a.limitUsd||0),remaining=Number(a.remainingUsd||0),temporary=Number(a.temporaryCreditUsd||0),percent=limit?Math.min(100,used/limit*100):0;
    const accountRows=(a.accounts||[]).map(row=>{const bonus=Number(row.temporaryCreditUsd||0);return `<div class="status-apify-account"><strong>${esc(row.label)}</strong><span class="${row.available&&!row.exhausted?'is-ok':'is-bad'}">${row.available?(row.exhausted?'本期已用盡':'可使用'):'無法取得'}</span><span>剩餘 US$${Number(row.remainingUsd||0).toFixed(3)} ／ ${Number(row.limitUsd||0).toFixed(2)}${bonus?'（含臨時贈額）':''}</span><span class="status-apify-reset">重置 ${fmtTime(row.cycleEnd)}</span></div>`}).join('');
    const alloc=a.allocation||{},share=Number(alloc.shareUsd||0);
    const shareRows=[['facebook','Facebook 粉專'],['story','Instagram 限時動態'],['instagram','Instagram 貼文備援']].map(([key,name])=>{const row=(alloc.consumers||{})[key]||{},spent=Number(row.spentUsd||0);return `<div class="status-apify-share"><strong>${name}</strong><span>今日 US$${spent.toFixed(3)} ／ 保障 US$${share.toFixed(3)}</span><div class="status-quota-bar" aria-label="${name}今日已用保障額度 ${share?Math.min(100,spent/share*100).toFixed(0):0}%"><i style="width:${share?Math.min(100,spent/share*100):0}%"></i></div><span class="status-apify-share-month">近 30 天 US$${Number(row.spent30dUsd||0).toFixed(2)}</span></div>`}).join('');
    const shares=alloc.consumers?`<div class="status-apify-shares"><h4>每日額度平均分配</h4><p>今天最多花 US$${Number(alloc.paceUsd||0).toFixed(3)}，讓剩餘額度平均撐到各帳號重置日；三項各保障三分之一，沒用完的份額會隨時間釋出給其他項目。</p><div class="status-apify-share-grid">${shareRows}</div></div>`:'';
    document.querySelector('#apify-quota').classList.toggle('is-exhausted',!!a.exhausted);
    document.querySelector('#apify-quota').innerHTML=`<div class="status-apify-main"><h3>Instagram／Facebook 共用 Apify 額度</h3><strong>US$${remaining.toFixed(3)}</strong><span>${a.available===false?'Apify API：目前無法取得額度':a.exhausted?'Apify API：所有帳號額度皆不可用':`共用 Apify 帳號池 · ${Number(a.usableAccountCount||0)} / ${Number(a.accountCount||0)} 個帳號可使用${temporary?` · 含 US$${temporary.toFixed(2)} 臨時活動額度`:''}`}${a.stale?'（含快取資料）':''}</span><a class="status-apify-contribute" href="/contribute/">貢獻免費額度，讓更新更快 →</a><div class="status-quota-bar" aria-label="Instagram／Facebook 共用的固定月額已使用 ${percent.toFixed(0)}%"><i style="width:${percent}%"></i></div></div><div class="status-apify-stat"><span>已用／固定月額</span><strong>US$${used.toFixed(3)} / ${limit.toFixed(2)}</strong></div><div class="status-apify-stat"><span>最晚重置時間</span><strong>${fmtTime(a.cycleEnd)}</strong></div><div class="status-apify-stat"><span>執行中／資料時間</span><strong>${Number(a.activeActorJobs||0)} 個 Actor</strong><span>${fmtTime(a.checkedAt)}</span></div>${shares}${accountRows?`<div class="status-apify-accounts"><h4>Apify API 帳號狀態</h4>${accountRows}</div>`:''}`;
    const info={
      'Instagram public':['Instagram 貼文','公開端點優先 · Apify 帳號池備援','Instagram public web'],
      'Instagram Stories':['Instagram 限時動態','免費限動檢視網站優先 · Apify 帳號池備援 · 常發限動的帳號優先','Story viewer'],
      'Apify':['Facebook 粉專貼文','Apify 帳號池 · 批次抓取','Apify'],
      'RSSHub':['Threads／X 公開貼文','本機 RSSHub','RSSHub'],
      'NTHU RPage':['清大 RPage 公告','網頁爬蟲',null],
      'NYCU InfoNews':['陽明交大公告','網頁爬蟲',null],
      'NYCU Open Data':['陽明交大學務公告','官方 JSON 開放資料',null],
      'WordPress API':['藝文中心公告','WordPress REST API',null],
      'JSON API':['NYCU LIFE 活動','JSON API',null],
    };
    const targetLabel=m=>{
      if(m.targetIntervalHours!=null)return fmtInterval(m.targetIntervalHours);
      const values=(m.targetIntervalsHours||[]).map(Number).filter(Number.isFinite).sort((x,y)=>x-y);
      return values.length?`${fmtInterval(values[0])}～${fmtInterval(values[values.length-1])}`:'累積中';
    };
    document.querySelector('#method-cards').innerHTML=(d.methods||[]).map(m=>{
      const meta=info[m.backend]||[m.backend,m.backend,null],u=meta[2]&&usage[meta[2]];
      const api=u?`<div class="status-method-api">${meta[2]} 24h：${u.requests24h} 次 · ${u.errors24h} 錯誤</div>`:'';
      return `<button class="status-method-card" data-backend-filter="${esc(m.backend)}" aria-pressed="false"><div class="status-method-title"><strong>${esc(meta[0])}</strong><span>${esc(meta[1])}</span></div><div class="status-method-count"><b>${Number(m.sources).toLocaleString()}</b><span>個排程來源</span></div><div class="status-method-meta">目標每 ${targetLabel(m)} · 正常 ${m.fresh} · 待抓 ${m.due} · 暫停 ${m.blocked} · 錯誤 ${m.errors}${api}</div></button>`;
    }).join('');
    document.querySelector('#pipeline-note').textContent=`快照建立時最後已完成輪次：${fmtTime(d.pipeline?.lastCompletedRun||d.pipeline?.lastRun)}（本次發布完成結果要到下次快照才可見）。流程結果不代表來源資料健康。主 pipeline 每 ${fmtInterval(d.pipeline?.intervalHours)}啟動；Instagram 依帳號近期發文頻率採 12 小時到 14 天的動態間隔；付費抓取的間隔會依 Apify 剩餘額度拉長。點卡片可篩選下方列表。`;
  }
  function renderSnapshot(){
    const generated=Date.parse(state.data.generatedAt),age=(Date.now()-generated)/3600000;
    const stale=!Number.isFinite(age)||age<-.1||age>Number(state.data.snapshotMaxAgeHours||9);
    const warning=document.querySelector('#snapshot-warning');
    warning.textContent=stale?'警告：狀態快照已過期或時間無效，下列數字不是即時健康狀態。請檢查發布排程。':'';
    warning.hidden=!stale;
    document.querySelector('#snapshot').textContent=`最後更新：${fmtTime(state.data.generatedAt)} · ${state.auth?`今天還能替來源加權 ${Number(state.quota?.remainingToday||0)} 點`:'登入後可替想看的來源加權，讓它更常更新'}`;
  }
  function applyQuota(quota){
    state.quota=quota;state.auth=!!quota.authenticated;
    state.weights=quota.weights||{};state.myWeights=quota.myWeights||{};
    renderSnapshot();
  }
  function weightControls(s){
    const weight=Number(state.weights[s.id]||0),mine=Number(state.myWeights[s.id]||0);
    const canAdd=state.auth&&Number(state.quota?.remainingToday||0)>0;
    return `<div class="status-weight${state.auth||weight>0?'':' is-idle'}" role="group" aria-label="${esc(s.name)}的加權">${state.auth&&mine>0?`<button type="button" class="status-fetch status-weight-remove" data-source-request="${esc(s.id)}" data-weight-action="remove" aria-label="收回 ${esc(s.name)} 的 1 點加成" title="收回自己投入的 1 點加成" ${state.pending?'disabled':''}>−</button>`:''}<span class="status-weight-value" aria-label="總權重 ${weight}（優先點數）"><small>優先點數</small>${weight}</span>${canAdd?`<button type="button" class="status-fetch status-weight-add" data-source-request="${esc(s.id)}" data-weight-action="add" aria-label="替 ${esc(s.name)} 加 1 點權重" title="${esc(s.blockedReason||'投入 1 點 quota')}" ${state.pending||s.blockedReason?'disabled':''}>+</button>`:''}${mine>0?`<span class="status-weight-own">你投入 ${mine}</span>`:''}</div>`;
  }
  const sortOptions={name:['來源／內容','asc','來源名稱與內容'],backend:['爬取方式','asc','爬取方式'],status:['狀態','asc','錯誤、受限、等待、正常'],recent:['最近抓取','desc','最近嘗試時間'],next:['下次／頻率','asc','下次抓取時間'],weight:['加權','desc','來源總權重']};
  const statusRank={error:0,blocked:1,due:2,ok:3};
  const compareText=(a,b)=>String(a??'').localeCompare(String(b??''),'zh-Hant',{numeric:true});
  const timeValue=value=>{if(!value)return null;const n=typeof value==='number'?value:Date.parse(value)/1000;return Number.isFinite(n)?n:null};
  function sortValue(source){
    switch(state.sort){
      case 'name':return source.name||null;
      case 'backend':return source.backend||null;
      case 'status':return statusRank[source.status]??null;
      case 'recent':return timeValue(source.lastAttempt);
      case 'next':return timeValue(source.nextDue);
      case 'weight':return Number(state.weights[source.id]||0);
    }
  }
  function compareSources(a,b){
    const av=sortValue(a),bv=sortValue(b);
    if(av==null&&bv!=null)return 1;
    if(bv==null&&av!=null)return -1;
    const primary=av==null?0:typeof av==='number'?av-bv:compareText(av,bv);
    if(primary)return primary*(state.direction==='asc'?1:-1);
    if(state.sort==='status'){
      const nextA=timeValue(a.nextDue),nextB=timeValue(b.nextDue);
      if(nextA!==nextB)return nextA==null?1:nextB==null?-1:nextA-nextB;
    }
    return compareText(a.name,b.name)||compareText(a.platform,b.platform)||compareText(a.kindLabel,b.kindLabel)||compareText(a.username,b.username)||compareText(a.id,b.id);
  }
  const sortIcon=dir=>`<svg class="sort-ico" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="${dir==='asc'?'M6 10V2.5M3 5.5l3-3 3 3':dir==='desc'?'M6 2v7.5M3 6.5l3 3 3-3':'M3.5 4.5 6 2l2.5 2.5M3.5 7.5 6 10l2.5-2.5'}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  function renderSort(){
    document.querySelectorAll('[data-source-sort]').forEach(button=>{
      const key=button.dataset.sourceSort,active=key===state.sort,[label,,meaning]=sortOptions[key];
      button.setAttribute('aria-pressed',String(active));
      button.setAttribute('aria-label',`${label}，依${meaning}排序${active?`，目前${state.direction==='asc'?'升冪':'降冪'}`:''}，點擊${active&&state.direction==='asc'?'降冪':active?'升冪':sortOptions[key][1]==='asc'?'升冪':'降冪'}`);
      button.querySelector('.status-sort-arrow').innerHTML=sortIcon(active?state.direction:'both');
    });
    document.querySelector('#source-sort').value=state.sort;
    const direction=document.querySelector('#source-sort-direction');
    direction.textContent=state.direction==='asc'?'↑ 升冪':'↓ 降冪';
    direction.setAttribute('aria-label',`目前${state.direction==='asc'?'升冪，切換為降冪':'降冪，切換為升冪'}`);
  }
  function setSort(key,toggle=true){
    if(!sortOptions[key])return;
    state.direction=toggle&&state.sort===key?(state.direction==='asc'?'desc':'asc'):sortOptions[key][1];
    state.sort=key;state.limit=120;renderSort();if(state.data)renderRows();
  }
  const readableBackend=name=>({'Instagram public':'公開頁面','Instagram Stories':'公開頁面','RSSHub':'公開訂閱源','Apify':'付費抓取服務','NYCU Open Data':'校方資料介面'})[name]||name;
  function renderRows(){const q=state.filter.toLowerCase();const rows=state.data.sources.filter(s=>(!q||`${s.name} ${s.username} ${s.backend} ${s.kindLabel||''}`.toLowerCase().includes(q))&&(!state.platform||s.platform===state.platform)&&(!state.status||s.status===state.status)&&(!state.backend||s.backend===state.backend)).sort(compareSources);const visible=rows.slice(0,state.limit);document.querySelector('#source-count').textContent=`顯示 ${visible.length.toLocaleString()} / ${rows.length.toLocaleString()} 筆${state.backend?` · ${state.backend}`:''}`;
    const items=visible.map(s=>{const blockedLabel=(s.blockedReason||'').includes('冷卻')?'稍後再試':'暫停更新';return `<div class="status-src-row"><div class="status-row-name"><div class="status-name">${esc(s.name)}</div><div class="status-sub">${esc(s.platform)} ${esc(s.kindLabel||'')} · ${esc(s.username)}</div></div><div class="status-backend">${esc(readableBackend(s.backend))}</div><div class="status-row-status"><span class="status-chip ${s.status}">${s.status==='ok'?'正常':s.status==='due'?(s.missedTarget?'更新較慢':'排隊中'):s.status==='blocked'?blockedLabel:s.errorCategory==='account_unavailable'?'帳號無法取得':'抓取錯誤'}</span>${s.lastError?`<details class="status-error-details"><summary>查看詳情</summary><div>${esc(s.lastError)}</div></details>`:''}</div><div class="status-time status-recent"><div>成功 ${fmtTime(s.lastSuccess)}</div><div class="status-sub">最近嘗試 ${fmtTime(s.lastAttempt)}</div></div><div class="status-time status-next"><div>${fmtTime(s.nextDue)}${s.missedTarget?' · 比預定晚':''}</div><div class="status-sub">預定每 ${fmtInterval(s.targetIntervalHours)}，實際 ${fmtInterval(s.averageIntervalHours)}</div></div>${weightControls(s)}</div>`}).join('');const more=visible.length<rows.length?`<button class="filter-expand status-more" data-show-more>顯示更多（還有 ${(rows.length-visible.length).toLocaleString()} 筆）</button>`:'';document.querySelector('#source-rows').innerHTML=items+more||'<p class="status-count">沒有符合的來源。</p>';}
  async function requestFetch(id,action){
    if(state.pending)return;
    state.pending=true;renderRows();
    const msg=document.querySelector('#status-message'),remove=action==='remove';
    msg.textContent=remove?'正在收回來源加成…':'正在增加來源權重…';
    try{
      const r=await fetch('/auth/fetch-requests',{method:remove?'DELETE':'POST',headers:{'content-type':'application/json'},body:JSON.stringify({sourceId:id})});
      const p=await r.json();
      if(p.weights)applyQuota(p);
      if(r.status===401)applyQuota({authenticated:false,weights:state.weights});
      if(!r.ok)throw new Error(p.error==='daily request limit reached'?'今天的優先 quota 已用完。':p.error==='no allocation to withdraw'?'你已沒有可收回的加成。':r.status===401?'請重新登入後再操作。':p.error||'調整加權失敗');
      const weight=Number(p.request?.sourceWeight||0);
      msg.textContent=`${remove?'已收回 1 點加成，目前權重為':'權重已增加到'} ${weight}；今天還可投入 ${Number(p.remainingToday||0)} 點 quota。`;
    }catch(e){
      msg.textContent=e.message;
      try{const r=await fetch('/auth/fetch-requests',{cache:'no-store'});if(r.ok)applyQuota(await r.json());}catch{}
    }finally{state.pending=false;renderRows();}
  }
  document.addEventListener('click',e=>{const sort=e.target.closest('[data-source-sort]');if(sort){setSort(sort.dataset.sourceSort);return}const request=e.target.closest('[data-source-request]');if(request){requestFetch(request.dataset.sourceRequest,request.dataset.weightAction);return}if(e.target.closest('[data-show-more]')){state.limit+=120;renderRows();return}const method=e.target.closest('[data-backend-filter]');if(method){state.backend=state.backend===method.dataset.backendFilter?'':method.dataset.backendFilter;state.limit=120;document.querySelectorAll('[data-backend-filter]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.backendFilter===state.backend)));renderRows();return}const status=e.target.closest('[data-status-filter]');if(status){state.status=status.dataset.statusFilter;state.limit=120;document.querySelectorAll('[data-status-filter]').forEach(x=>x.setAttribute('aria-pressed',String(x===status)));renderRows();return}const platform=e.target.closest('[data-platform-filter]');if(platform){state.platform=platform.dataset.platformFilter;state.limit=120;document.querySelectorAll('[data-platform-filter]').forEach(x=>x.setAttribute('aria-pressed',String(x===platform)));renderRows();}});document.querySelector('#source-search').addEventListener('input',e=>{state.filter=e.target.value;state.limit=120;renderRows()});
  document.querySelector('#source-sort').addEventListener('change',e=>setSort(e.target.value,false));
  document.querySelector('#source-sort-direction').addEventListener('click',()=>setSort(state.sort));
  renderSort();
  Promise.all([fetch('/api/status.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Object.assign(new Error('伺服器暫時沒有回應'),{status:r.status});return r.json()},()=>{throw new Error('網路連線中斷')}),fetch('/auth/fetch-requests',{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error('無法取得加權資料');return r.json()}).catch(()=>({authenticated:false,weights:{}}))]).then(([data,quota])=>{state.data=data;applyQuota(quota);renderSummary();renderRows();setInterval(renderSnapshot,60000)}).catch(e=>{document.body.classList.add('data-failed');document.querySelector('#snapshot').textContent='最後更新時間：暫時無法取得';const box=document.createElement('div');box.className='data-status is-error';box.setAttribute('role','alert');box.innerHTML=`<div class="data-status-text"><strong>來源狀態暫時載入不了</strong><span>${esc(e.message)}。活動與貼文頁面不受影響，可以稍後再回來看。</span>${e.status?`<details class="data-status-more"><summary>詳細資訊</summary>伺服器回應代碼 ${e.status}</details>`:''}</div><button type="button" class="btn data-retry">重新載入</button>`;box.querySelector('button').addEventListener('click',()=>location.reload());document.querySelector('.status-page > .hero').after(box)});
})();
</script>
"""


def build() -> dict:
    payload = build_status_payload(refresh_apify=load_env().get("CHUMEI_BUILD_OFFLINE") != "1")
    OUT_API.parent.mkdir(parents=True, exist_ok=True)
    OUT_PAGE.parent.mkdir(parents=True, exist_ok=True)
    OUT_API.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    columns = [("name", "來源／內容"), ("backend", "爬取方式"), ("status", "狀態"), ("recent", "最近抓取"), ("next", "下次／頻率"), ("weight", "加權")]
    sort_headers = "".join(
        f'<button type="button" class="status-sort-button" data-source-sort="{key}">{label}<span class="status-sort-arrow" aria-hidden="true"><svg class="sort-ico" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M3.5 4.5 6 2l2.5 2.5M3.5 7.5 6 10l2.5-2.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg></span></button>'
        for key, label in columns
    )
    sort_options = "".join(f'<option value="{key}">{label}</option>' for key, label in columns)
    content = f"""
<section class="status-page">
  <section class="hero"><h1>系統狀態</h1><p>竹梅多久檢查一次各單位的公開帳號與公告、最近一次成功是什麼時候，都列在這裡。某個單位的活動沒出現時，可以先在這裡確認它有沒有正常更新。<span class="status-snapshot" id="snapshot">最後更新：載入中…</span></p>
  <details class="status-help"><summary>想讓某個來源更新得更快？</summary><p>登入後，每天有幾點「優先點數」可以投給想更常更新的來源：在列表右側按「＋」投入一點，按「−」收回自己投入的點數。當天投入又收回的點數會還給你；前幾天投入的點數收回後，不會增加今天能用的點數。竹梅仍會遵守各平台的存取間隔，以及每天平均分配的抓取預算。</p></details></section>
  <p class="status-lead" id="status-lead"></p>
  <p class="status-quality-link"><a href="/quality/">查看待確認的活動資料 →</a></p>
  <p id="snapshot-warning" role="alert" hidden></p>
  <div class="status-incidents" id="status-incidents" aria-label="進行中事件"></div>
  <section class="filters" aria-label="來源狀態篩選">
    <div class="filter-row filter-row-search"><label class="search-hit status-search"><span class="sr-only">搜尋來源</span><input id="source-search" type="search" placeholder="搜尋社團、單位或帳號"></label></div>
    <div class="filter-row"><span class="label">狀態</span><span class="fgroup" id="status-filters"></span></div>
    <div class="filter-row"><span class="label">平台</span><span class="fgroup" id="platform-filters"></span></div>
  </section>
  <details class="status-help status-note"><summary>更新頻率是怎麼決定的？</summary><p>同一個 Instagram 帳號會分成「貼文」與「限時動態」兩列。貼文依近期發文頻率，每 12 小時到 14 天檢查一次；限時動態依最近一次發限動的時間，每 12 小時到 7 天檢查一次。竹梅不使用自己的 Instagram 帳號登入。Facebook 粉專、限時動態與部分貼文會用到付費的抓取服務，預算每天平均分給這三項；預算不夠時，這些來源的檢查間隔會拉長，「目標」欄顯示的就是目前預算負擔得起的間隔。「實際」間隔要累積兩次以上成功紀錄才會出現。沒有新內容也算檢查成功；找不到帳號、帳號設為私人或受限時，會標成「帳號無法取得」。</p></details>
  <p id="source-count" class="status-count"></p><p id="status-message" class="status-message" role="status"></p>
  <div class="status-sort-mobile"><label for="source-sort">排序</label><select id="source-sort">{sort_options}</select><button type="button" class="status-sort-direction" id="source-sort-direction">↑ 升冪</button></div>
  <div class="status-src-table"><div class="status-src-head">{sort_headers}</div><div id="source-rows"></div></div>
  <section class="status-overview" aria-label="抓取系統總覽">
    <div class="status-section-head"><h2>系統總覽</h2><p>單位：來源數，一個帳號或公告站算一個</p></div>
    <div class="status-total-grid" id="status-totals"></div>
    <details class="status-help"><summary>查看詳細統計</summary><p id="coverage-note"></p></details>
    <details class="status-tech">
      <summary>抓取方式與預算（技術細節）</summary>
      <article class="status-apify" id="apify-quota" aria-label="Instagram 與 Facebook 共用的 Apify API 額度"></article>
      <div class="status-section-head"><h2>爬取方式</h2><p id="pipeline-note">讀取排程設定中…</p></div>
      <div class="status-method-grid" id="method-cards"></div>
    </details>
  </section>
</section>{STYLE}{SCRIPT}
"""
    OUT_PAGE.write_text(page_shell("資料來源狀態｜竹梅活動觀測站", "竹梅各公開來源最後與下次爬取時間、實際頻率和 API 使用量。", content, canonical="https://chumei.observe.tw/status/"), encoding="utf-8")
    return payload


if __name__ == "__main__":
    result = build()
    print(f"status: {result['counts']['sources']} sources, {result['counts']['errors']} errors")
