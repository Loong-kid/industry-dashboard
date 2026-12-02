const prefs={from:2021,to:2026,metric:'total',archive:false};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=(v,d=1)=>Number.isFinite(v)?new Intl.NumberFormat('ko-KR',{maximumFractionDigits:d}).format(v):'—';
const status=r=>r.status==='forecast'?'전망 E':'시장 추정치';
const sourceLink=(doc,id,label)=>`<a href="${esc(doc.sources[id].url)}" target="_blank" rel="noopener">${esc(label||doc.sources[id].title)}</a>`;

export function annualRows(doc,from,to){return doc.rows.filter(r=>r.year>=from&&r.year<=to);}
export function annualSeries(rows,metric,colors){
  const ids=[...new Set(rows.map(r=>r.source_id))];
  // Separate source vintages. Never connect a revised-year boundary or impute
  // missing historical values; growth labels are publisher-reported only.
  return ids.map((id,i)=>({label:(id==='cited_20260316'?'과거 인용판':rows.find(r=>r.source_id===id).status==='forecast'?'공식 전망 E':'공식 추정치'),
    data:rows.map(r=>r.source_id===id?r[metric]??null:null),borderColor:colors[i%colors.length],backgroundColor:colors[i%colors.length],
    borderWidth:2,pointRadius:5,pointStyle:rows.find(r=>r.source_id===id).status==='forecast'?'triangle':'circle',
    borderDash:rows.find(r=>r.source_id===id).status==='forecast'?[5,4]:[],spanGaps:false,
    moneyNotes:rows.map(r=>[`${r.year} · ${status(r)}`,`출처 구분: ${r.source_id}`])}));
}

export function renderMarket(root,doc,h){
  const {header,panel,table,stats,note,on,chartRaw,chart,download,render,colors}=h;
  root.classList.add('gt-root');
  const latest=doc.rows.find(r=>r.year===doc.latest_forecast_year),actual=doc.rows.filter(r=>r.status==='estimate').at(-1);
  const rows=annualRows(doc,prefs.from,prefs.to),fields=[['total','전체'],['mobile','모바일'],['pc','PC'],['console','콘솔']];
  const options=doc.rows.map(r=>`<option value="${r.year}">${r.year}</option>`).join('');
  const yearOptions=value=>options.replace(`value="${value}"`,`value="${value}" selected`);
  root.innerHTML=header('세계 게임시장 규모','Newzoo의 연간 게임 콘텐츠 소비지출 추정치와 전망입니다. 공식 설명을 요약해 함께 제공합니다. 단위: 십억 USD (1 = 10억 달러).')+
    stats([[`${actual.year} 시장 추정치`,`${num(actual.total)} 십억 USD`,`${sourceLink(doc,actual.source_id,'Newzoo 원문')} · ${doc.sources[actual.source_id].published}`],
      [`${latest.year} 연간 전망 E`,`${num(latest.total)} 십억 USD`,`${sourceLink(doc,latest.source_id,'공식 전망')} · 갱신 ${doc.sources[latest.source_id].updated}`],
      [`${latest.year} 원문 발표 성장률`,`+${num(latest.reported_yoy)}%`,'표시된 과거 인용판 금액에서 역산한 값이 아닙니다.']])+
    panel('연도별 시장 규모',`<div class="gm-toolbar gt-controls"><label>시작 연도<select id="gt-from">${yearOptions(prefs.from)}</select></label><label>종료 연도<select id="gt-to">${yearOptions(prefs.to)}</select></label><label>시장<select id="gt-metric">${fields.map(([id,name])=>`<option value="${id}" ${id===prefs.metric?'selected':''}>${name}</option>`).join('')}</select></label><button type="button" id="gt-all">전체 기간</button><button type="button" id="gt-csv">CSV 내려받기</button></div>`+
      note('2021–2024년은 기존 공시의 Newzoo 인용표, 2025년은 공식 업데이트의 추정치, 2026년은 공식 전망입니다. 판본이 달라지는 구간은 선을 연결하지 않으며 전망은 삼각형 E로 구분합니다.')+
      '<p id="gt-range-status" role="status"></p><div class="gm-chart gt-chart"><canvas id="gt-annual" role="img" aria-label="연도별 세계 게임시장 규모: 추정치와 전망, 판본 구분"></canvas></div>'+
      table(['연도','전체','모바일','PC','콘솔','구분','원문 발표 YoY','자료 판본·발표일'],rows.map(r=>[r.year+(r.status==='forecast'?' E':''),num(r.total),num(r.mobile),num(r.pc),num(r.console),status(r),r.reported_yoy==null?'—':`+${num(r.reported_yoy)}%`,`${sourceLink(doc,r.source_id,doc.sources[r.source_id].edition)}<small>${esc(doc.sources[r.source_id].published)}${doc.sources[r.source_id].updated?' · 갱신 '+esc(doc.sources[r.source_id].updated):''}</small>`]))+
      note('플랫폼 합계는 반올림으로 전체와 다를 수 있습니다. 2025년 원문 YoY 9.1%는 2024년 인용판 182.7을 분모로 계산한 값과 다릅니다. 발표본이 섞인 CAGR·성장률을 새로 만들지 않습니다.'))+
    `<div class="gm-grid">${panel(`${latest.year} E · 플랫폼별 전망`,note('모바일·PC·콘솔 콘텐츠 지출 · 하드웨어와 광고 매출 제외')+'<div class="gm-chart"><canvas id="gt-platform" role="img" aria-label="2026년 플랫폼별 게임시장 전망"></canvas></div>'+table(['플랫폼','시장 규모 (십억 USD)','원문 발표 YoY'],fields.slice(1).map(([id,name])=>[name,num(latest[id]),`+${num(latest.platform_yoy[id])}%`]))+note(sourceLink(doc,latest.source_id,'Newzoo 2026년 공식 수치')))}${panel('발표본 개정은 어떻게 볼까?','<p>같은 2025년 시장도 2025년 10월 보고서에서는 188.8, 2026년 6월 업데이트에서는 201.6 십억 USD로 발표됐습니다. 전망의 수정이며 두 숫자를 서로 다른 연도의 성장으로 읽지 않습니다.</p><button type="button" id="gt-archive" aria-expanded="'+prefs.archive+'">과거 전망 비교 '+(prefs.archive?'닫기':'보기')+'</button>'+ (prefs.archive?'<div class="gm-chart"><canvas id="gt-vintage" role="img" aria-label="2025년 10월판의 연도별 전망과 최근 공개치 비교"></canvas></div>'+table(['대상 연도','2025년 10월판','당시 구분','최근 확인값','최근 구분'],doc.archive.map(r=>{const current=doc.rows.find(c=>c.year===r.year);return [r.year,num(r.total),status(r),current?num(current.total):'미확보',current?status(current):'—'];}))+note(sourceLink(doc,'newzoo_202510','과거 보고서 p.16')+' · 2027·2028년은 과거 판본의 전망이며 최신 전망으로 표시하지 않습니다.'):'') )}</div>`+
    methodology(doc,panel,note)+
    panel('이 시장에 참여하는 기업과 게임',`<nav class="gt-links" aria-label="관련 게임 지표"><a href="#/games/companies">게임사 실적</a><a href="#/games/revenue">게임별 매출</a><a href="#/games/platforms">게임 플랫폼</a><a href="#/games/steam">Steam 장르</a><a href="#/games/recent">최근 신작 추이</a></nav>`+note('기업 매출·게임 순위·Steam 표본은 각각 관측 범위가 달라 세계 소비시장과 직접 합산하거나 시장 점유율로 환산하지 않습니다.'))+
    note(`자료 원문 대조 ${doc.verified_at} · 연간 공개 발표를 검토한 뒤 수기 갱신합니다. 일일 게임 수집이 시장 규모를 새로 추정하거나 원문 기준일을 바꾸지는 않습니다.`);
  for(const [selector,key] of [['#gt-from','from'],['#gt-to','to']])on(selector,'change',e=>{
    const value=Number(e.target.value),from=key==='from'?value:prefs.from,to=key==='to'?value:prefs.to;
    if(from>to){root.querySelector('#gt-range-status').textContent='시작 연도는 종료 연도보다 늦을 수 없습니다.';e.target.value=String(prefs[key]);return;}
    prefs[key]=value;render();
  });
  on('#gt-metric','change',e=>{prefs.metric=e.target.value;render();});
  on('#gt-all','click',()=>{prefs.from=doc.rows[0].year;prefs.to=doc.rows.at(-1).year;render();});
  on('#gt-archive','click',()=>{prefs.archive=!prefs.archive;render();});
  on('#gt-csv','click',()=>download('newzoo-annual-market.csv',['year','status','total_usd_billion','mobile_usd_billion','pc_usd_billion','console_usd_billion','publisher_reported_yoy_pct','edition','published','source_updated','source_url','verified_at'],rows.map(r=>[r.year,r.status,r.total,r.mobile,r.pc,r.console,r.reported_yoy,doc.sources[r.source_id].edition,doc.sources[r.source_id].published,doc.sources[r.source_id].updated||'',doc.sources[r.source_id].url,doc.verified_at])));
  const style=getComputedStyle(document.documentElement),token=name=>style.getPropertyValue(name).trim();
  chartRaw('gt-annual',{type:'line',data:{labels:rows.map(r=>String(r.year)+(r.status==='forecast'?' E':'')),datasets:annualSeries(rows,prefs.metric,colors)},options:{responsive:true,maintainAspectRatio:false,animation:false,
    interaction:{mode:'index',intersect:false},plugins:{legend:{position:'bottom',labels:{color:token('--ink-2'),boxWidth:14}},tooltip:{callbacks:{label:c=>`${c.dataset.label}: ${num(c.parsed.y)} 십억 USD`,afterBody:items=>{const row=rows[items[0]?.dataIndex];return row?[status(row),doc.sources[row.source_id].edition]:[];}}}},
    scales:{x:{grid:{display:false},ticks:{color:token('--muted'),maxRotation:0,maxTicksLimit:6}},y:{beginAtZero:true,title:{display:true,text:'십억 USD',color:token('--muted')},ticks:{color:token('--muted')},grid:{color:token('--grid')}}}}});
  chart('gt-platform','bar',fields.slice(1).map(([,name])=>name),[{label:'전망 (십억 USD)',data:fields.slice(1).map(([id])=>latest[id]),backgroundColor:colors.slice(0,3)}],{decimals:1});
  if(prefs.archive)chart('gt-vintage','line',doc.archive.map(r=>String(r.year)),[
    {label:'2025년 10월판 (당시 전망 포함)',data:doc.archive.map(r=>r.total),borderColor:colors[3],borderDash:[5,4],spanGaps:false,pointRadius:4},
    {label:'최근 공식 공개치',data:doc.archive.map(r=>doc.rows.find(p=>p.year===r.year&&p.source_id!=='cited_20260316')?.total??null),borderColor:colors[0],pointRadius:5,spanGaps:false}
  ],{decimals:1});
}

function methodology(doc,panel,note){
  return panel('Newzoo는 시장 규모를 어떻게 산출하나?',note('아래는 공식 설명을 한국어로 요약한 내용입니다. 산식·계수·기업별 조정표 전체를 재현한 자체 추정이 아닙니다. '+sourceLink(doc,'faq','공식 FAQ'))+
    '<div class="gt-method-inputs"><div><h4>기업 재무자료</h4><p>상장사 공시와 비상장사 추정치를 활용합니다. 2025년 보고서는 상장 130개 이상과 Valve·Epic Games를 예시로 명시합니다.</p></div><div><h4>이용자 조사</h4><p>36개 시장의 Global Gamer Study에서 플랫폼 이용·결제 행동 등을 조사합니다. 공개 상품 설명상 연간 응답자는 7만 3,000명 이상입니다.</p></div><div><h4>플랫폼·스토어 자료</h4><p>자체 Game Performance Monitor와 Steam 자료 등을 대조합니다. 모바일 보조 자료로 AppTweak이 2025년 방법론에 명시돼 있습니다.</p></div></div>'+
    '<p class="gt-model">지역·플랫폼별 시장 모형에서 입력값을 대조하고 추정치를 검토</p>'+
    '<details class="gt-method-details"><summary>산출 과정과 공개 범위 자세히</summary><ol><li>인터넷 이용 인구, 게임 이용·결제 비율, 지출 수준과 과거 추세를 검토합니다. IMF·세계은행 등 경제자료도 활용합니다.</li><li>기업별 매출을 플랫폼·지역별로 배분할 때 공시와 모형 추정을 함께 사용합니다. 2025년 방법론은 Bookings 대신 Revenue, 분기별 USD 환산과 현지 통화 성장 분석을 명시합니다.</li><li>미조사 국가는 유사 시장의 지표로 보완합니다. 예를 들어 아일랜드·덴마크에 비슷한 서유럽 시장 비율을 적용한다고 설명합니다.</li><li>새 기업 실적과 데이터가 들어오면 과거 수치도 수정합니다. 게임별 패널 매출의 합계가 전체 시장 규모와 동일한 것은 아닙니다.</li></ol><p>이용자 × 결제자 비율 × 결제자당 지출액은 구조를 이해하기 위한 단순화입니다. 공개 모형의 전체 계산식이나 확정된 예측식으로 표시하지 않습니다.</p><p>'+sourceLink(doc,'method2025','2025년 방법론 pp.67–70')+' · '+sourceLink(doc,'survey','소비자 조사 설명')+' · '+sourceLink(doc,'monitor','게임 관측 설명')+'</p></details>'+
    '<details class="gt-method-details"><summary>어떤 기업이 포함됐나?</summary><p>공개 방법론에서 확인한 범위는 2025년의 상장 130개 이상과 비상장 추정치입니다. 전체 기업 명단·기업별 가중치·중복 제거 금액·정확한 모형 계수는 이번 공개자료 검토로 확인하지 못했습니다. 이 숫자를 2026년의 고정된 편입 명단으로 해석하지 않습니다.</p><p>예시: 소비자가 100을 지출하고 유통과 퍼블리셔가 이를 나눠 받으면 소비시장 지출은 100입니다. 회사별 총액·순액 인식 차이가 있어 회사 매출을 그대로 더하지 않습니다. 이는 구조 설명을 위한 가정이며 Newzoo의 실제 기업별 조정액은 아닙니다.</p></details>'+
    '<details class="gt-method-details"><summary>포함·제외 범위와 조사 한계</summary><p>포함: 패키지·디지털 게임 구매, 아이템·DLC·배틀패스·구독, 모바일의 제3자 스토어와 직접 결제. 제외: 세금·중고거래·광고·하드웨어·주변기기·B2B·규제 도박.</p><p>지역은 회사 본사 소재지가 아닌 소비자 거주지 기준입니다. 국가 전체 시장모형과 개별 게임 관측의 국가·연령·플랫폼 범위는 다릅니다. 중국도 전체 시장에는 포함되지만 게임별 직접 관측은 제한됩니다. 전체 시장 규모는 추정치이며 전수 집계나 감사된 실적이 아닙니다.</p><p>'+sourceLink(doc,'faq','Newzoo 공식 정의·커버리지·개정 정책')+'</p></details>');
}
