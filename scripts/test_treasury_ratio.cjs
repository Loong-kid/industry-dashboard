const assert = require('node:assert/strict');
const fs = require('node:fs');
(async () => {
  const m = await import('data:text/javascript;base64,' + fs.readFileSync('assets/treasury-ratio.js').toString('base64'));
  const rows = [
    {code:'000010', name:'테스트', market:'KOSPI', issued:1000, held:200, bought:35, cancelled:100},
    {code:'000020', name:'영', market:'KOSDAQ', issued:900, held:0},
    {code:'000030', name:'미확인', market:'KOSDAQ'},
  ].map(m.comparison);
  assert.equal(rows[0].ratio, 15);
  assert.equal(rows[2].ratio, null);
  const sort = {key:'ratio',dir:-1};
  assert.deepEqual(m.select(rows,'','',sort).map(r=>r.ratio), [15,0,null]);
  assert.deepEqual(m.select(rows,'','',{...sort,dir:1}).map(r=>r.ratio), [0,15,null]);
  assert.equal(m.select(rows,'테 스','',sort).length, 1);
  assert.equal(m.select(rows,'000010','KOSDAQ',sort).length, 0);
  assert.equal(m.select(rows,'000010','KOSPI',sort).length, 1);
  console.log('Treasury ratios, missing values and selection passed');
})().catch(e=>{console.error(e);process.exit(1)});
