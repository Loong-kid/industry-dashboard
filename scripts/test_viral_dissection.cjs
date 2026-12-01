const assert = require('node:assert/strict');
const fs = require('node:fs');
(async()=>{
  const m = await import('data:text/javascript;base64,'+Buffer.from(fs.readFileSync('assets/viral-dissection.js','utf8')).toString('base64'));
  // 등록부 형식: 새 게임을 추가할 때 틀이 깨지지 않게 막는다.
  const reg = JSON.parse(fs.readFileSync('manual/games/viral_games.json','utf8'));
  const s = reg.schema, ids = new Set();
  const enums = ['players','session','progression','solo_fun','depth','updates','streamer_fit'];
  for(const g of reg.games){
    assert(Number.isInteger(g.appid) && !ids.has(g.appid), `appid ${g.appid}`); ids.add(g.appid);
    for(const k of ['name','query','core_loop','clip_moment']) assert(typeof g[k]==='string' && g[k].length, `${g.name} ${k}`);
    assert(Array.isArray(g.match) && g.match.length, `${g.name} match`);
    assert(g.hooks.length && g.hooks.every(h=>s.hooks[h]), `${g.name} hooks`);
    for(const k of enums) assert(s[k].includes(g[k]), `${g.name} ${k}=${g[k]}`);
    assert(s.scope.includes(g.scope) || g.scope==='확인 필요', `${g.name} scope`);
    assert(typeof g.demo==='boolean' && Number.isInteger(g.max_players) && g.sources.length, `${g.name} demo/max/sources`);
  }
  assert(reg.games.length >= 23);
  // 계산
  assert.equal(m.frontShare([[0,'a',60],[1,'b',20],[2,'c',10],[3,'d',10]]),90);
  assert.equal(m.frontShare([[0,'a',1]]),null);
  assert.equal(m.afterPeak([[0,'a',50],[1,'b',100],[4,'e',25]],3),25);
  assert.equal(m.afterPeak([[0,'a',50],[1,'b',100]],3),null);
  const registry={games:[{appid:1,name:'A',hooks:['x','y'],session:'5~20분',demo:true},{appid:2,name:'B',hooks:['x'],session:'1시간 이상',demo:false}]};
  const trends={apps:{1:{reviews:{count:100},review_lifecycle:[[0,'a',80],[1,'b',10],[2,'c',5],[3,'d',5]]},2:{reviews:{count:10}}}};
  const youtube={games:{1:{views_total:1000,views_short:500,first_big:{day:2}}}};
  const rows=m.gameRows(registry,trends,youtube);
  assert.deepEqual(rows.map(r=>[r.g.appid,r.front,r.viewsPerReview,r.shortShare,r.firstBigDay]),[[1,95,10,50,2],[2,null,null,null,null]]);
  const hooks=m.groupRows(rows,'hooks');
  assert.deepEqual(hooks.map(g=>[g.key,g.n]),[['x',2],['y',1]]); // 여러 요소를 가진 게임은 각 묶음에 들어감
  assert.equal(hooks[0].front,95); // 값 없는 게임은 중앙값에서 빠짐
  assert.deepEqual(m.groupRows(rows,'session',['5~20분','1시간 이상']).map(g=>g.key),['5~20분','1시간 이상']);
  assert.deepEqual(m.groupRows(rows,'demo',['있음','없음']).map(g=>g.key),['있음','없음']);
  // 출시 달: 앞서 해보기면 launch·첫 리뷰 달 중 이른 쪽, 정식 달은 따로
  assert.equal(m.launchMonth({release:'2023-06-23',launch:'2022-10-01',review_months:[['2022-09',5,5]]}),'2022-09');
  assert.equal(m.fullReleaseMonth({release:'2023-06-23',launch:'2022-10-01'}),'2023-06');
  assert.equal(m.fullReleaseMonth({release:'2025-02-26',launch:'2025-02-26'}),null);
  assert.equal(m.launchMonth({}),null);
  const lr=m.gameRows({games:[{appid:1,name:'A',hooks:['x']},{appid:2,name:'B',hooks:['x']},{appid:3,name:'C',hooks:['x']}]},
    {apps:{1:{release:'2024-02-20'},2:{release:'2025-10-15'},3:{release:'2024-02-01'}}},null);
  assert.deepEqual(m.byLaunchMonth(lr).map(g=>[g.month,g.list.length]),[['2025-10',1],['2024-02',2]]);
  assert.deepEqual(m.groupRows(lr,'year',['2024','2025']).map(g=>[g.key,g.n]),[['2024',2],['2025',1]]);
  const catalog=JSON.parse(fs.readFileSync('data/catalog.json'));
  assert(catalog.industries.find(i=>i.id==='games').tabs.some(t=>t.id==='viral'));
  console.log('viral dissection ok');
})().catch(e=>{console.error(e);process.exit(1);});
