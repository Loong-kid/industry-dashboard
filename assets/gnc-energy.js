const CATEGORIES=['주요 공시','전체','공급계약','정기보고서','투자·사업','자본·주주환원','실적·IR','지분·임원','기타'];
const money=value=>value==null?'—':new Intl.NumberFormat('ko-KR',{maximumFractionDigits:2}).format(value/1e8)+'억 원';
const node=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el;};
const link=(text,url)=>{const el=node('a','',text);if(/^https:\/\//.test(url||'')){el.href=url;el.target='_blank';el.rel='noopener noreferrer';}return el;};
const button=(text,action)=>{const b=node('button','',text);b.type='button';b.onclick=action;return b;};

export function filingRows(rows,{query='',category='주요 공시',year='',corrections=false}={}){
  const words=query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const matchesCategory=r=>category==='전체'||(category==='주요 공시'?!['지분·임원','기타'].includes(r.category):r.category===category);
  return rows.filter(r=>matchesCategory(r)&&(!year||r.filed.startsWith(year))&&(!corrections||r.is_correction)&&words.every(w=>(r.title+' '+r.receipt).toLowerCase().includes(w)));
}

export function contractRows(rows,{query='',year=''}={}){
  const words=query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  return rows.filter(c=>(!year||c.latest.filed.startsWith(year))&&words.every(w=>[c.latest.description,c.latest.counterparty,...c.history.map(r=>r.receipt)].join(' ').toLowerCase().includes(w)));
}

function region(name,headers){
  const wrap=node('div','gnc-scroll');wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label',name);
  const table=node('table'),head=node('thead'),tr=node('tr');for(const title of headers){const th=node('th','',title);th.scope='col';tr.append(th);}head.append(tr);table.append(head);const body=node('tbody');table.append(body);wrap.append(table);return {wrap,table,body};
}

function fields(record){
  const detail=node('details');detail.append(node('summary','','공시 세부 항목'));
  const dl=node('dl');for(const [label,value] of Object.entries(record.fields)){dl.append(node('dt','',label.replaceAll('_',' / ')),node('dd','',value));}detail.append(dl);return detail;
}

function history(contract){
  const detail=node('details');detail.append(node('summary','',`공시 이력 ${contract.history.length}건`));
  const list=node('ol','gnc-history');for(const record of [...contract.history].reverse()){
    const item=node('li');item.append(link(record.filed+' · '+record.title,record.url),node('p','',money(record.amount_krw)+' · '+(record.start||'미기재')+' ~ '+(record.end||'미기재')));
    if(record.correction_reason)item.append(node('p','gnc-caption',record.correction_reason));item.append(fields(record));list.append(item);
  }detail.append(list);return detail;
}

function search(label,change){const wrap=node('label','',label),input=node('input');input.type='search';input.setAttribute('aria-label',label);input.placeholder=label;input.oninput=()=>change(input.value);wrap.append(input);return {wrap,input};}
function select(label,choices,change){const wrap=node('label','',label),input=node('select');input.setAttribute('aria-label',label);for(const [value,text] of choices){const option=node('option','',text);option.value=value;input.append(option);}input.onchange=()=>change(input.value);wrap.append(input);return {wrap,input};}
function empty(body,columns){const row=node('tr'),cell=node('td','gnc-empty','조건에 맞는 공시가 없습니다.');cell.colSpan=columns;row.append(cell);body.append(row);}

export function renderGNCDisclosures(doc){
  const root=node('section','gnc-energy');root.setAttribute('aria-label','지엔씨에너지 공시 모니터');
  root.append(node('p','gnc-caption',`DART 확인 ${doc.checked} · ${doc.filings.length}개 공시 · 2014년 이후 제출 자료. 상단 기간 선택은 차트에 적용되며 공시 표는 아래 검색·연도 필터를 사용합니다.`));
  if(!doc.collection_status.ok){const warning=node('p','gnc-warning','일부 원문 확인이 필요합니다. 마지막 성공 자료를 보존하며 미확인 금액은 표시하지 않습니다.');warning.setAttribute('role','status');root.append(warning);}
  const contracts=node('section','gnc-panel');contracts.append(node('h3','','공급계약 공시 팔로업'),node('p','gnc-caption','공식 관련공시 링크로 정정 이력을 연결합니다. 금액은 최신 계약 총액이며 수주잔고·미인식 매출 잔액이 아닙니다. 종료일 경과만으로 납품·대금수령 완료를 판단하지 않습니다.'));
  const contractFilters=node('div','gnc-filters'),contractOutput=region('지엔씨에너지 공급계약',['최신 공시','계약 · 공식 상대방','계약금액','계약기간 · 확인 상태','정정·원문']);
  const cprefs={query:'',year:''};let contractLimit=20;
  const csearch=search('계약·상대방 검색',value=>{cprefs.query=value;contractLimit=20;renderContracts();});
  const cyear=select('계약 최근 공시연도',[['','전체 연도'],...[...new Set(doc.contracts.map(c=>c.latest.filed.slice(0,4)))].sort().reverse().map(y=>[y,y+'년'])],value=>{cprefs.year=value;contractLimit=20;renderContracts();});
  contractFilters.append(csearch.wrap,cyear.wrap);contracts.append(contractFilters);
  const ccount=node('p','gnc-caption'),cmore=button('계약 더 보기',()=>{contractLimit+=20;renderContracts();});contracts.append(ccount,contractOutput.wrap,cmore);root.append(contracts);
  function renderContracts(){
    const rows=contractRows(doc.contracts,cprefs);contractOutput.body.replaceChildren();ccount.textContent=`${rows.length}개 계약 이력 · 최근 공시 순 · ${Math.min(contractLimit,rows.length)}개 표시`;
    if(!rows.length)empty(contractOutput.body,5);
    for(const c of rows.slice(0,contractLimit)){
      const r=c.latest,tr=node('tr'),when=node('td','gnc-date');when.append(link(r.filed,r.url));if(r.is_correction)when.append(node('small','gnc-caption','정정'));
      const name=node('th','',r.description);name.scope='row';name.append(node('small','gnc-caption',r.counterparty));
      const amount=node('td','gnc-number',money(r.amount_krw)),period=node('td','gnc-date',(r.start||'미기재')+' ~ '+(r.end||'미기재'));period.append(node('small','gnc-caption',c.status));
      const detail=node('td');if(c.unlinked_correction)detail.append(node('p','gnc-warning','최초 공시 연결 확인 필요'));detail.append(history(c));
      tr.append(when,name,amount,period,detail);contractOutput.body.append(tr);
    }cmore.hidden=rows.length<=contractLimit;
  }

  const filings=node('section','gnc-panel');filings.append(node('h3','','DART 공시 목록'));
  const filters=node('div','gnc-filters'),prefs={query:'',category:'주요 공시',year:'',corrections:false};let limit=30;
  const count=node('p','gnc-caption'),output=region('지엔씨에너지 DART 공시',['공시일','분류','공시명 · 원문','접수번호']);
  const s=search('공시 제목·접수번호 검색',value=>{prefs.query=value;limit=30;renderFilings();});
  const c=select('공시 분류',CATEGORIES.map(v=>[v,v]),value=>{prefs.category=value;limit=30;renderFilings();});
  const y=select('공시연도',[['','전체 연도'],...[...new Set(doc.filings.map(r=>r.filed.slice(0,4)))].sort().reverse().map(v=>[v,v+'년'])],value=>{prefs.year=value;limit=30;renderFilings();});
  const checkLabel=node('label','gnc-check','정정 공시만 '),check=node('input');check.type='checkbox';check.setAttribute('aria-label','정정 공시만');check.onchange=()=>{prefs.corrections=check.checked;limit=30;renderFilings();};checkLabel.append(check);
  const reset=button('공시 필터 초기화',()=>{Object.assign(prefs,{query:'',category:'주요 공시',year:'',corrections:false});s.input.value='';c.input.value='주요 공시';y.input.value='';check.checked=false;limit=30;renderFilings();});
  filters.append(s.wrap,c.wrap,y.wrap,checkLabel,reset);filings.append(filters,count,output.wrap);
  const more=button('공시 더 보기',()=>{limit+=30;renderFilings();});filings.append(more,node('p','gnc-caption','주요 공시는 공급계약·정기보고서·투자/사업·자본/주주환원·실적/IR입니다. 전체를 선택하면 지분·임원 및 기타 공시도 볼 수 있습니다. 분류는 공시 제목 기반이며 DART의 공식 공시 유형 코드와 다릅니다.'));root.append(filings);
  function renderFilings(){
    const rows=filingRows(doc.filings,prefs);output.body.replaceChildren();count.textContent=`조건에 맞는 공시 ${rows.length}건 / 전체 ${doc.filings.length}건 · 최근 ${Math.min(limit,rows.length)}건 표시`;
    if(!rows.length)empty(output.body,4);
    for(const r of rows.slice(0,limit)){
      const tr=node('tr'),title=node('td');title.append(link(r.title,r.url));tr.append(node('td','gnc-date',r.filed),node('td','',r.category),title,node('td','gnc-receipt',r.receipt));output.body.append(tr);
    }more.hidden=rows.length<=limit;
  }

  const sources=node('details','gnc-panel');sources.append(node('summary','','수주잔고 원문·과거 공시 확인'));
  const evidence=region('수주잔고 공시 근거',['결산일','수주잔고','공시 기준','원문 기재·출처']);
  const chosen=new Map();for(const r of doc.backlog_reports)chosen.set(r.period,r);
  for(const r of [...chosen.values()].sort((a,b)=>b.period.localeCompare(a.period))){const tr=node('tr'),source=node('td');source.append(node('p','',r.excerpt),link(r.title+' · '+r.filed,r.viewer_url));tr.append(node('td','gnc-date',r.period),node('td','gnc-number',money(r.value_krw)),node('td','',r.basis),source);evidence.body.append(tr);}sources.append(evidence.wrap);root.append(sources);
  if(doc.collection_status.errors.length){const errors=node('details','gnc-panel');errors.append(node('summary','','원문 확인 필요 '+doc.collection_status.errors.length+'건'));const list=node('ul');for(const r of doc.collection_status.errors){const li=node('li');li.append(r.receipt?link(r.receipt,'https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+r.receipt):node('span','','원문 목록 조회'),node('span','',' · '+r.error));list.append(li);}errors.append(list);root.append(errors);}
  renderContracts();renderFilings();return root;
}
