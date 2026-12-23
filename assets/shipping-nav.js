import {createSession as priceSession, sampleRows} from './semicon-valuation.js';

const fmt=(v,d=2)=>Number.isFinite(v)?new Intl.NumberFormat('ko-KR',{maximumFractionDigits:d}).format(v):'—';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const age=(a,b)=>(Date.parse(a)-Date.parse(b))/86400000;
const multiples=[.5,.75,1,1.25,1.5];

// NAV marks become eligible on the day AFTER publication. Future marks, stale
// marks, wrong currencies and nonpositive equity never fall back to BPS.
export function navAt(doc,date){
  const rows=doc.nav?.observations||[];
  const mark=rows.filter(r=>r.available<=date).at(-1);
  if(!mark)return {value:null,reason:'NAV 자료 미확보',mark:null};
  if(mark.currency!==doc.currency)return {value:null,reason:'NAV 통화 불일치',mark};
  if(age(date,mark.date)>(doc.nav?.max_age_days??180))return {value:null,reason:'NAV 평가일 180일 경과',mark};
  let value=mark.value;
  // Provider prices are adjusted to the latest share basis, including splits
  // later than a historic price date. Adjust the NAV to that SAME share basis.
  for(const [date,factor] of doc.splits||[])if(mark.date<date){
    if(!Number.isFinite(factor)||factor<=0)return {value:null,reason:'주식분할 확인 필요',mark};
    value/=factor;
  }
  if(!Number.isFinite(value)||value<=0)return {value:null,reason:'NAV 0 이하',mark};
  return {value,reason:'',mark};
}

export function navChartRows(doc,rows){
  return rows.map(([date,price])=>{
    const ref=navAt(doc,date);
    return {date,price,...ref,ratio:ref.value?price/ref.value:null};
  });
}

// Preserve both sides of all source, availability and expiry boundaries, so a
// one-day gap cannot disappear when a long history is sampled for the screen.
export function sampleNavRows(rows){
  const selected=new Set(sampleRows(rows.map(r=>[r.date,r.price])).map(r=>r[0]));
  for(let i=1;i<rows.length;i++)if(rows[i].mark?.available!==rows[i-1].mark?.available||rows[i].reason!==rows[i-1].reason){selected.add(rows[i-1].date);selected.add(rows[i].date);}
  return rows.filter(r=>selected.has(r.date));
}

export function createSession(index,{state,range,dataPath,colors}){
  const prices=priceSession(index,{state,range,dataPath,metrics:['price']});
  const companies=new Map(index.companies.map(c=>[c.id,c]));
  const cache=new Map(),panels=new Map(),charts=new Set();let alive=true,zoom=null;
  const destroyChart=chart=>{chart.destroy();charts.delete(chart);state.charts=state.charts.filter(c=>c!==chart);};
  const observer=new IntersectionObserver(entries=>{for(const e of entries){const panel=panels.get(e.target);if(!panel)continue;panel.visible=e.isIntersecting;if(e.isIntersecting)load(panel);else for(const chart of [...panel.charts]){destroyChart(chart);panel.charts.delete(chart);}}},{rootMargin:'180px 0px'});
  function filter(doc,choice=range){
    const all=doc.prices||[];if(choice==='all'||!all.length)return all;
    if(choice==='custom')return all.filter(r=>(!state.rangeFrom||r[0]>=state.rangeFrom)&&(!state.rangeTo||r[0]<=state.rangeTo));
    const end=new Date(all.at(-1)[0]+'T00:00:00Z');
    if(choice==='3m')end.setUTCMonth(end.getUTCMonth()-3);else end.setUTCFullYear(end.getUTCFullYear()-(choice==='5y'?5:choice==='3y'?3:1));
    return all.filter(r=>r[0]>=end.toISOString().slice(0,10));
  }
  async function load(panel){
    if(!alive||panel.loading||panel.charts.size)return;panel.loading=true;
    try{
      if(!cache.has(panel.id))cache.set(panel.id,fetch(`data/${dataPath}/${panel.id}.json${state.bust?'?t='+encodeURIComponent(state.bust):''}`).then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json();}).catch(e=>{cache.delete(panel.id);throw e;}));
      const doc=await cache.get(panel.id);
      if(alive&&panel.visible&&panel.root.isConnected)draw(panel,doc);
    }catch{if(alive)for(const card of panel.cards)card.querySelector('.chart-wrap').textContent='NAV 자료를 불러오지 못했습니다. 다시 확인해 주세요.';}
    finally{panel.loading=false;}
  }
  function chart(canvas,doc,metric,rows){
    const points=sampleNavRows(rows),style=getComputedStyle(document.documentElement),token=name=>style.getPropertyValue(name).trim();
    const datasets=metric==='pnav'?[{label:'P/NAV',data:points.map(r=>r.ratio),borderColor:colors[0],borderWidth:1.7}]:[
      {label:'주가',data:points.map(r=>r.price),borderColor:colors[0],borderWidth:1.7},
      ...multiples.map((m,i)=>({label:fmt(m)+'배',data:points.map(r=>r.value==null?null:r.value*m),borderColor:colors[(i+1)%colors.length],borderWidth:1,stepped:true}))
    ];
    const c=new Chart(canvas,{type:'line',data:{labels:points.map(r=>r.date),datasets:datasets.map(d=>({...d,pointRadius:points.length<8?3:0,pointHoverRadius:3,spanGaps:false}))},options:{responsive:true,maintainAspectRatio:false,animation:false,
      interaction:{mode:'index',intersect:false},plugins:{legend:{display:true,position:'bottom',labels:{color:token('--muted'),boxWidth:13,boxHeight:2}},
        tooltip:{callbacks:{label:c=>`${c.dataset.label}: ${fmt(c.parsed.y)} ${metric==='pnav'?'배':doc.currency}`,afterBody:items=>{const r=points[items[0]?.dataIndex];return r?.value?[`주당 NAV ${fmt(r.value)} ${doc.currency} · 평가 ${r.mark.date}`,`${r.mark.source} · ${r.mark.basis}`]:r?.reason||'';}}}},
      scales:{x:{grid:{display:false},ticks:{color:token('--muted'),maxTicksLimit:5,maxRotation:0,callback:function(v){return this.getLabelForValue(v).slice(2,7);}}},y:{grid:{color:token('--grid')},ticks:{color:token('--muted'),maxTicksLimit:5},title:{display:true,text:metric==='pnav'?'배':doc.currency,color:token('--muted')}}}}});
    charts.add(c);state.charts.push(c);return c;
  }
  function sourceTable(doc){
    const rows=doc.nav?.observations||[];
    return `<details class="sn-sources"><summary>NAV 원문·평가 이력 (${rows.length}건)</summary><p>${esc(doc.nav?.coverage_note)}</p><div class="sn-scroll"><table><thead><tr><th>평가일</th><th>공표일</th><th>주당 NAV</th><th>평가 기준</th><th>원문</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${esc(r.date)}</td><td>${esc(r.published)}</td><td>${fmt(r.value)} ${esc(r.currency)}</td><td>${esc(r.basis)}</td><td><a href="${esc(r.source_url)}" target="_blank" rel="noopener">${esc(r.source)}</a><small>${esc(r.locator)}</small></td></tr>`).join('')}</tbody></table></div><p>검토일 ${esc(doc.nav?.reviewed)} · NAV는 원문 검토 후 추가하며 주가 자동 갱신과 구분됩니다. 평가일을 별도로 특정할 수 없는 보고서는 보고서 날짜를 사용합니다.</p></details>`;
  }
  function draw(panel,doc){
    const rows=navChartRows(doc,filter(doc)),latest=doc.prices.at(-1),ref=navAt(doc,latest[0]);
    for(const [i,card] of panel.cards.entries()){
      const metric=i?'nav-band':'pnav',wrap=card.querySelector('.chart-wrap');wrap.replaceChildren();
      const valid=rows.filter(r=>r.ratio!=null);
      card.querySelector('.sn-number').textContent=ref.value?(metric==='pnav'?fmt(latest[1]/ref.value)+'배':fmt(ref.value)+' '+doc.currency+'/주'):'—';
      card.querySelector('.sn-asof').textContent=ref.value?`종가 ${latest[0]} · NAV 평가 ${ref.mark.date} · 공표 ${ref.mark.published}`:ref.reason+(doc.nav?.observations.length?' · 최근 평가 '+doc.nav.observations.at(-1).date:'');
      card.querySelector('.sn-status').textContent=valid.length?`표시 기간 내 계산 가능 ${valid[0].date} ~ ${valid.at(-1).date}. NAV는 각 공표 후 최대 180일간 고정한 참고치입니다.`:doc.nav?.observations.length?'선택한 기간에 적용 가능한 NAV가 없습니다. 전체 기간과 아래 평가 이력을 확인해 주세요.':doc.nav?.coverage_note||'NAV 자료 미확보';
      if(valid.length){const canvas=document.createElement('canvas');canvas.setAttribute('role','img');canvas.setAttribute('aria-label',companies.get(panel.id).name+' '+(i?'NAV 밴드':'P/NAV'));wrap.append(canvas);panel.charts.add(chart(canvas,doc,metric,rows));}
      else {const empty=document.createElement('p');empty.className='sn-empty';empty.textContent=doc.nav?.observations.length?'적용 가능한 NAV 없음':'NAV 자료 미확보';wrap.append(empty);}
      card.querySelector('.sn-zoom').disabled=!valid.length;
      card.querySelector('.sn-zoom').onclick=()=>openZoom(doc,metric,card.querySelector('.sn-zoom'));
      card.querySelector('.sn-table-toggle').onclick=()=>{const target=card.querySelector('.sn-table');target.hidden=!target.hidden;if(!target.hidden)dailyTable(target,rows,doc);};
      card.querySelector('.sn-source-area').innerHTML=sourceTable(doc);
    }
  }
  function dailyTable(target,rows,doc){
    let page=0;const ordered=rows.filter(r=>r.value!=null).slice().reverse(),size=50;
    const render=()=>{
      target.innerHTML=`<div class="sn-scroll"><table><thead><tr><th>종가일</th><th>주가 (${esc(doc.currency)})</th><th>주당 NAV (${esc(doc.currency)})</th><th>P/NAV</th><th>NAV 평가일</th></tr></thead><tbody>${ordered.slice(page*size,(page+1)*size).map(r=>`<tr><td>${r.date}</td><td>${fmt(r.price)}</td><td>${fmt(r.value)}</td><td>${fmt(r.ratio)}배</td><td>${r.mark.date}</td></tr>`).join('')}</tbody></table></div><div class="sn-pages"><button type="button" data-prev ${page===0?'disabled':''}>이전</button><span>${page+1} / ${Math.max(1,Math.ceil(ordered.length/size))}</span><button type="button" data-next ${(page+1)*size>=ordered.length?'disabled':''}>다음</button></div>`;
      target.querySelector('[data-prev]').onclick=()=>{page--;render();};target.querySelector('[data-next]').onclick=()=>{page++;render();};
    };render();
  }
  function closeZoom(){if(zoom)zoom.close();}
  function openZoom(doc,metric,opener){
    closeZoom();const dialog=document.createElement('dialog');dialog.className='sn-dialog';dialog.setAttribute('aria-label',doc.name+' '+(metric==='pnav'?'P/NAV':'NAV 밴드'));
    dialog.innerHTML=`<header><h2>${esc(doc.name)} · ${metric==='pnav'?'P/NAV':'NAV 밴드'}</h2><button type="button" data-close>닫기</button></header><p>NAV 공표 후 고정한 참고 계산 · 180일 경과 시 공백</p><div class="sn-dates"><label>시작일<input type="date" data-from></label><label>종료일<input type="date" data-to></label><button type="button" data-all>전체 기간</button></div><p role="status"></p><div class="sn-zoom-chart"></div>`;
    let c=null;const before=document.body.style.overflow;zoom=dialog;
    const from=dialog.querySelector('[data-from]'),to=dialog.querySelector('[data-to]');
    const all=doc.prices;for(const input of [from,to]){input.min=all[0][0];input.max=all.at(-1)[0];}
    const initial=filter(doc);from.value=initial[0]?.[0]||all[0][0];to.value=initial.at(-1)?.[0]||all.at(-1)[0];
    const render=()=>{
      const status=dialog.querySelector('[role=status]');if(!from.value||!to.value||from.value>to.value||!from.checkValidity()||!to.checkValidity()){status.textContent='조회 범위 안에서 시작일과 종료일을 확인해 주세요.';return;}
      if(c){destroyChart(c);c=null;}const wrap=dialog.querySelector('.sn-zoom-chart');wrap.replaceChildren();
      const rows=navChartRows(doc,all.filter(r=>r[0]>=from.value&&r[0]<=to.value));
      const valid=rows.filter(r=>r.value!=null);status.textContent=valid.length?`${valid[0].date} ~ ${valid.at(-1).date} · ${valid.length}개 계산값`:'선택한 기간에 적용 가능한 NAV가 없습니다.';
      if(valid.length){const canvas=document.createElement('canvas');canvas.setAttribute('aria-label',doc.name+' 확대 차트');canvas.setAttribute('role','img');wrap.append(canvas);c=chart(canvas,doc,metric,rows);}
    };
    dialog.querySelector('[data-close]').onclick=()=>dialog.close();
    dialog.addEventListener('close',()=>{if(c)destroyChart(c);dialog.remove();document.body.style.overflow=before;if(zoom===dialog)zoom=null;if(alive&&opener.isConnected)opener.focus({preventScroll:true});},{once:true});
    dialog.querySelector('[data-all]').onclick=()=>{from.value=all[0][0];to.value=all.at(-1)[0];render();};from.onchange=to.onchange=render;
    document.body.append(dialog);document.body.style.overflow='hidden';dialog.showModal();render();
  }
  function company(id){
    const root=prices.company(id),c=companies.get(id);if(!c)return root;
    root.classList.add('sn-company');root.querySelector('.sv-company-title').textContent=c.name+' · 주가와 P/NAV';
    const cards=[];
    for(const [metric,title] of [['pnav','P/NAV 추이'],['nav-band','NAV 기준 주가 밴드']]){
      const card=document.createElement('article');card.className='sn-card';card.dataset.svMetric=metric;
      card.innerHTML=`<header><h3>${title}</h3><button type="button" class="sn-zoom" aria-label="${esc(c.name)} ${title} 확대" disabled>확대</button></header><p class="sn-number">—</p><p class="sn-asof">NAV 자료 확인 중</p><div class="chart-wrap"><p class="sn-empty">화면에 들어오면 자료를 불러옵니다</p></div><p class="sn-status" role="status"></p><button type="button" class="sn-table-toggle">계산 표 보기·닫기</button><div class="sn-table" hidden></div><div class="sn-source-area"></div>`;
      root.querySelector('.grid').append(card);cards.push(card);
    }
    const panel={root,id,cards,charts:new Set(),visible:false,loading:false};panels.set(root,panel);observer.observe(root);return root;
  }
  function summary(ids){
    const root=document.createElement('section');root.className='sn-summary';root.dataset.svSummary='true';
    root.innerHTML='<label>기업 검색 <input type="search" placeholder="기업명·종목 검색"></label><div class="sn-scroll"></div><details><summary>P/NAV 계산 기준·자료 범위</summary><p></p></details>';
    root.querySelector('details p').textContent=index.nav_methodology;
    let ascending=true,sorted=false;
    const render=()=>{
      const q=root.querySelector('input').value.trim().toLowerCase();let rows=ids.map(id=>companies.get(id)).filter(c=>c&&(c.name+' '+c.symbol).toLowerCase().includes(q));
      if(sorted)rows=rows.slice().sort((a,b)=>{const x=a.nav_latest?.pnav,y=b.nav_latest?.pnav;return x==null?(y==null?0:1):y==null?-1:(x-y)*(ascending?1:-1);});
      root.querySelector('.sn-scroll').innerHTML=`<table><thead><tr><th>기업</th><th>종목</th><th>종가</th><th>가격일</th><th>주당 NAV</th><th>NAV 평가일</th><th><button type="button" data-sort>P/NAV ${sorted?ascending?'▲':'▼':'↕'}</button></th><th>NAV 자료 상태</th></tr></thead><tbody>${rows.map(c=>{const n=c.nav_latest,last=c.nav?.observations?.at(-1);return `<tr><td><button type="button" data-jump="${c.id}">${esc(c.name)}</button></td><td>${esc(c.symbol)}</td><td>${fmt(c.price)} ${esc(c.currency)}</td><td>${esc(c.price_date)}</td><td>${last?fmt(last.value)+' '+esc(last.currency):'—'}</td><td>${esc(last?.date||'—')}</td><td>${n?.pnav==null?'—':fmt(n.pnav)+'배'}</td><td>${esc(n?.reason||'확인된 NAV 고정 적용')}${c.ok?'':' · 주가/실적 수집 확인 필요'}</td></tr>`;}).join('')}</tbody></table>`;
      root.querySelector('[data-sort]').onclick=()=>{const next=nextTableSort({key:sorted?'pnav':null,dir:ascending?1:-1},'pnav',1,{key:null,dir:1});sorted=next.key!==null;ascending=next.dir===1;render();};
      for(const b of root.querySelectorAll('[data-jump]'))b.onclick=()=>document.getElementById('sv-'+b.dataset.jump)?.scrollIntoView({behavior:'smooth',block:'start'});
    };root.querySelector('input').oninput=render;render();return root;
  }
  return {company,summary,destroy(){alive=false;closeZoom();observer.disconnect();for(const c of [...charts])destroyChart(c);prices.destroy();panels.clear();cache.clear();}};
}
