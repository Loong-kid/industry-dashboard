// 표 정렬 3단계: 한 방향 → 반대 방향 → 처음 화면의 기본 순서.
const assert = require('node:assert/strict');
const fs = require('node:fs');
require('../assets/table-sort.js');

const click = (state, key, first, initial) => nextTableSort(state, key, first, initial);
const cycle = (initial, key, first) => {
  const states = []; let state = initial;
  for (let i = 0; i < 4; i++) { state = click(state, key, first, initial); states.push(`${state.key}:${state.dir}`); }
  return states;
};
const gap = { key: 'gap', dir: -1 }, none = { key: null, dir: 1 };
// 기본 정렬이 다른 열이거나 없을 때: 세 번째 클릭에 기본으로 돌아간다.
assert.deepEqual(cycle(gap, 'pbr', 1), ['pbr:1', 'pbr:-1', 'gap:-1', 'pbr:1']);
assert.deepEqual(cycle(none, 'per', -1), ['per:-1', 'per:1', 'null:1', 'per:-1']);
// 기본 정렬 열을 누르면 반대 방향과 기본 순서를 오간다(멈추는 클릭이 없다).
assert.deepEqual(cycle(gap, 'gap', -1), ['gap:1', 'gap:-1', 'gap:1', 'gap:-1']);
assert.deepEqual(cycle(gap, 'gap', 1), ['gap:1', 'gap:-1', 'gap:1', 'gap:-1']);
// 다른 열을 보다가 기본 열로 옮겨도 세 번 안에 기본 순서가 나온다.
assert.deepEqual(click({ key: 'pbr', dir: 1 }, 'gap', -1, gap), gap);
// 저장된 정렬로 시작해도 기본으로 돌아가고, 기본값 객체는 바뀌지 않는다.
const reset = click({ key: 'mw', dir: 1 }, 'mw', -1, gap);
assert.deepEqual(reset, gap); reset.key = 'x'; assert.equal(gap.key, 'gap');

// 머리글로 정렬하는 파일은 모두 공통 규칙을 쓰고, index.html이 먼저 불러온다.
const sortable = fs.readdirSync('assets').filter(f => f.endsWith('.js') && f !== 'table-sort.js')
  .filter(f => /data-sort[=\]>"]|dataset\.sort|cycleSortState\(|["']aria-sort["']/.test(fs.readFileSync(`assets/${f}`, 'utf8')));
assert(sortable.length >= 15, `정렬 표 파일 ${sortable.length}개`);
for (const file of sortable) assert(fs.readFileSync(`assets/${file}`, 'utf8').includes('nextTableSort('), `${file}: nextTableSort를 쓰지 않음`);
const html = fs.readFileSync('index.html', 'utf8');
for (const file of sortable.filter(f => html.includes(`assets/${f}`))) assert(html.indexOf('assets/table-sort.js') < html.indexOf(`assets/${file}`), file);
console.log(`PASS: 정렬 3단계, 기본 열 순환, 공통 규칙 연결 ${sortable.length}개 파일`);
