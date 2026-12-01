const assert = require('node:assert/strict');
const fs = require('node:fs');
(async()=>{
  const m = await import('data:text/javascript;base64,'+Buffer.from(fs.readFileSync('assets/steam-recent.js','utf8')).toString('base64'));
  assert.deepEqual([m.short(30185000),m.short(79161000),m.short(237000000),m.short(15600),m.short(950)],['3,019만','7,916만','2.4억','1.6만','950']);
  assert.equal(m.tierOf(150000),'100k'); assert.equal(m.tierOf(2000),'2k'); assert.equal(m.tierOf(499),null);
  const w = m.weekStats([10,40,20,10,5,5,5,5,5,2]);
  assert.deepEqual([w.peak,w.peakWeek,w.last4],[40,1,17]);
  assert.equal(Math.round(w.front4),75);            // 첫 4주 80 / 전체 107
  assert.equal(w.nowVsPeak,12.5);                    // 진행 중인 마지막 주(2)는 빼고 끝난 주 5 / 40
  assert.equal(m.weekStats([1,2,3]).front4,null);   // 9주가 안 되면 비중 계산 안 함
  assert.equal(m.weekStats(null).peak,null);         // 2년 넘은 게임(주별 없음)
  const recent = {date:'2026-12-01', games:{
    1:{name:'A',release:'2026-10-05',launch:'2026-10-05',reviews:20000,price:10,free:false,weeks:[100,50]},
    2:{name:'B',release:'2026-11-02',launch:'2026-11-02',reviews:600,free:true,weeks:[10]}}};
  const rows = m.recentRows(recent,{games:{1:{views_total:2e6,views_short:5e5,videos_matched:9},2:{views_total:0,videos_matched:0}}},{games:{}}, '2026-12-01');
  const a = rows.find(r=>r.id===1), b = rows.find(r=>r.id===2);
  assert.deepEqual([a.tier,a.sales,a.revenue,a.viewsPerReview,a.shortShare,a.age],['10k',[400000,1200000],[4000000,12000000],100,25,57]);
  assert.deepEqual([b.sales,b.revenue,b.views],[null,null,null]);   // 무료는 판매·매출 없음
  const c = m.cohorts(rows,{'2026-10':3000,'2026-11':2800},'2026-10');
  assert.deepEqual(c.map(x=>[x.month,x.released,x.n,x.byTier['10k'],x.byTier['500']]),[['2026-10',3000,1,1,0],['2026-11',2800,1,0,1]]);
  const vb = m.viewBuckets(rows);
  assert.deepEqual(vb.map(x=>x.n),[0,0,1,0]);
  // 실제 수집 파일로 화면 한 번 그려 보기(값이 비거나 null인 게임이 섞여도 깨지지 않게)
  const rd = n => fs.existsSync(`data/games/${n}.json`) ? JSON.parse(fs.readFileSync(`data/games/${n}.json`,'utf8')) : null;
  const id = x => String(x), root = {};
  global.getComputedStyle = () => ({getPropertyValue: () => ''}); global.document = {documentElement: {}};
  m.renderSteamRecent(root, {steam_recent: rd('steam_recent'), youtube_recent: rd('youtube_recent'), youtube_viral: rd('youtube_viral')},
    {header:id,panel:(t,b)=>b,table:(hd,r)=>String(r.length),stats:()=>'',note:id,link:(u,t)=>t,esc:id,num:id,compact:id,options:()=>'',chart(){},chartRaw(){},on(){},palette:['#000','#111','#222','#333'],rerender(){}});
  assert(root.innerHTML.length > 100);
  const catalog = JSON.parse(fs.readFileSync('data/catalog.json'));
  assert(catalog.industries.find(i=>i.id==='games').tabs.some(t=>t.id==='recent'));
  const games = fs.readFileSync('assets/games.js','utf8');
  assert(games.includes('recent:["steam_recent","youtube_recent","youtube_viral"]'));
  console.log('steam recent ok');
})().catch(e=>{console.error(e);process.exit(1);});
