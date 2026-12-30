const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
  const code=fs.readFileSync('assets/momentum.js','utf8');
  const {percent,quadrant,filterRows,comparisonData}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
  assert.equal(percent(null),'—');assert.equal(percent(-1.25),'-1.25%');assert.equal(percent(2,'%p'),'+2.00%p');
  const row=(id,x,y,extra={})=>({id,name:id,scope:'test',kind:'etf',group:'sector',status:'ok',eligible:true,instruments:[{symbol:id,name:id}],metrics:{ret_3m:x,relative_3m:x,relative_1m:y},...extra});
  assert.equal(quadrant(row('a',1,1)),'leading');assert.equal(quadrant(row('a',-1,1)),'improving');assert.equal(quadrant(row('a',1,-1)),'weakening');assert.equal(quadrant(row('a',-1,-1)),'lagging');assert.equal(quadrant(row('a',1,1,{eligible:false})),null);
  const rows=[row('a',3,2),row('b',-2,-1),row('c',null,null),row('d',99,3,{status:'stale',eligible:false})];
  assert.deepEqual(filterRows(rows).map(r=>r.id),['a','b','c','d']);
  assert.deepEqual(filterRows(rows,{ascending:true}).map(r=>r.id),['b','a','c','d']);
  assert.deepEqual(filterRows(rows,{query:'b test'}).map(r=>r.id),['b']);
  assert.deepEqual(filterRows(rows,{quad:'lagging'}).map(r=>r.id),['b']);
  assert.equal(filterRows(rows,{query:'missing'}).length,0);
  const doc={updated:'2026-01-04',calendar:['2026-01-01','2026-01-02','2026-01-03','2026-01-04'],benchmark:{name:'market',history:[['2026-01-01',100],['2026-01-02',100],['2026-01-03',110],['2026-01-04',110]]},rows:[{id:'a',name:'a',history:[['2026-01-01',100],['2026-01-02',100],['2026-01-04',120]]},{id:'b',name:'b',history:[['2026-01-02',50],['2026-01-03',55],['2026-01-04',60]]}]};
  const result=comparisonData(doc,['a','b'],{range:'all'});
  assert.equal(result.base,'2026-01-02');assert.deepEqual(result.series[0].values,[100,null,120]);
  const relative=comparisonData(doc,['a','b'],{range:'all'},'relative');
  assert(Math.abs(relative.series[0].values.at(-1)-120/1.1)<1e-8);assert.deepEqual(relative.series.at(-1).values,[100,100,100]);
  assert.equal(comparisonData(doc,['missing'],{range:'all'}).dates.length,0);
  assert.equal(comparisonData(doc,['a'],{range:'custom',rangeFrom:'2027-01-01'}).dates.length,0);
  for(const market of ['us','kr']){
    const published=JSON.parse(fs.readFileSync('data/momentum/momentum_'+market+'.json','utf8'));
    let candidates=published.rows.filter(r=>r.eligible);
    // On a failed benchmark refresh rankings must be empty. Still exercise the full chart
    // against the retained histories so the next scheduled refresh can recover.
    if(published.benchmark.ok===false){
      assert.equal(published.collection_status.ok,false);
      assert.equal(candidates.length,0);
      assert(published.rows.every(r=>r.status==='benchmark_error'));
      assert.equal(comparisonData(published,[],{range:'1y'}).dates.length,0);
      candidates=published.rows.filter(r=>r.history.length>100);
    }
    assert(candidates.length>0);
    const ids=candidates.slice(0,5).map(r=>r.id);
    const chart=comparisonData(published,ids,{range:'1y'});
    assert(chart.dates.length>100);assert(chart.series.every(s=>s.values[0]===100));
    assert(chart.series.every(s=>s.values.every(v=>v===null||Number.isFinite(v))));
  }
  const catalog=JSON.parse(fs.readFileSync('data/catalog.json','utf8'));
  const industry=catalog.industries.find(i=>i.id==='momentum');assert(industry);assert.deepEqual(industry.tabs.map(t=>t.id),['us','kr']);
  const breadthCode=fs.readFileSync('assets/momentum-breadth.js','utf8');
  const {breadthWindow}=await import('data:text/javascript;base64,'+Buffer.from(breadthCode).toString('base64'));
  const days=[
    ['2026-01-05',100,60,35,5,100],
    ['2026-01-06',101,30,60,10,100],
    ['2026-01-07',102,null,null,null,null],
    ['2026-01-08',103,50,49,1,100],
  ];
  assert.deepEqual(breadthWindow(days).cumulative,[25,-5,null,1]);
  assert.deepEqual(breadthWindow(days,{from:'2026-01-06',to:'2026-01-07'}).cumulative,[-30,null]);
  assert.deepEqual(industry.sections.filter(section=>section.table_kind==='momentum_breadth').map(section=>section.tab),['us']);
  const publishedBreadth=JSON.parse(fs.readFileSync('data/momentum/breadth_us.json','utf8'));
  for(const {history} of [publishedBreadth.sp500,publishedBreadth.nasdaq]){
    assert(history.length>60);
    assert(history.every(([date,close,up,down,flat,size],i)=>
      (i===0||date>history[i-1][0])&&date<=publishedBreadth.market_date&&close>0&&
      (up===null?[down,flat,size].every(value=>value===null):[up,down,flat,size].every(value=>Number.isInteger(value)&&value>=0)&&up+down+flat<=size)));
  }
  const app=fs.readFileSync('assets/app.js','utf8');
  const marketGroup=app.match(/\{name: "시장", ids: (\[[^\]]+\])\}/);
  const existingMarkets=['momentum','cycles','buybacks','commodities','macro','ppi'];
  assert(marketGroup);
  assert.deepEqual(JSON.parse(marketGroup[1]).filter(id=>existingMarkets.includes(id)),existingMarkets);
  const state={catalog,industry:null,subtab:null},location={hash:''};
  const document={querySelectorAll:()=>[],getElementById:()=>({querySelector:()=>null})};
  const route=new Function('state','location','history','document','setRange','renderIndustry',app.slice(app.indexOf('function route()'),app.indexOf('\nfunction setRange'))+'\nreturn route;')(state,location,{},document,()=>{},()=>{});
  for(const market of ['us','kr']){location.hash='#/momentum/'+market;route();assert.equal(state.industry.id,'momentum');assert.equal(state.subtab,market);}
  location.hash='#/momentum/unknown';route();assert.equal(state.subtab,'us');
  console.log('PASS momentum ranking, missing data, relative chart rebasing, market scopes and routes');
})().catch(error=>{console.error(error);process.exit(1);});
