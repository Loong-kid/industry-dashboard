const assert = require('node:assert/strict');
const fs = require('node:fs');
const source = fs.readFileSync('assets/rare-prices.js', 'utf8');
const {compare, comparisonCards} = new Function(source.replaceAll('export function', 'function') + '\nreturn {compare, comparisonCards};')();
const spec = {basis: 'FOB', purity: '99.9', komisPurity: '99.9'};
const issue = {cny: {Sm: [12, 16]}, usd: {Sm: 3}, cnyPerUsd: 7};
assert.equal(compare(spec, issue, 'Sm').gap, 50);
const different = compare({...spec, purity: '99'}, issue, 'Sm');
assert.equal(different.gap, 50);
assert.equal(different.mismatch, true);
assert.equal(compare(spec, issue, 'Sm').mismatch, false);
assert.equal(compare(spec, {...issue, usd: {}}, 'Sm').gap, null);
assert.equal(compare(spec, {...issue, cnyPerUsd: undefined}, 'Sm').gap, null);
const exw = compare({...spec, basis: 'EXW'}, issue, 'Sm');
assert.equal(exw.fob, null);
assert.equal(exw.exw, 3);
assert.equal(exw.gap, null);
const doc = require('../data/commodities/comm_rare_prices.json');
const sections = require('../data/catalog.json').industries.find(i => i.id === 'commodities').sections;
const symbols = sections.filter(s => s.tab === 'rare_earth' && s.rare_symbol).map(s => s.rare_symbol);
assert.deepEqual(symbols.sort(), Object.keys(doc.specs).sort());
for (const sym of symbols) {
  const {basis, purity, komisPurity} = doc.specs[sym];
  const cards = comparisonCards(doc, sym);
  assert.equal(cards.length, basis === 'FOB' ? 2 : 1);
  assert.equal(cards[0].default_series.length, 2);
  assert(cards[0].default_series[1].includes(basis));
  for (const card of cards) {
    assert.equal(card.name.includes('(순도 다름)'), purity !== komisPurity);
    for (const points of Object.values(card.series)) {
      assert(points.length && points.every(([day, v], i) => Number.isFinite(v) && (!i || points[i-1][0] < day)));
    }
  }
}
const sparse = {specs: {Sm: spec}, history: {'2025-05-05': issue, '2025-04-01': {...issue, usd: {}}}};
const [prices, gap] = comparisonCards(sparse, 'Sm');
assert.deepEqual(prices.series['내수 중간값'], [['2025-04-01', 2], ['2025-05-05', 2]]);
assert.deepEqual(gap.series['FOB 차이'], [['2025-05-05', 50]]);
console.log('PASS: oxide prices by specification and delivery term');
