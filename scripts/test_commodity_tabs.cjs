const fs = require('node:fs');
const assert = require('node:assert/strict');
const source = fs.readFileSync('assets/app.js', 'utf8');
const catalog = JSON.parse(fs.readFileSync('data/catalog.json', 'utf8'));
const state = {catalog, industry: null, subtab: null, charts: [], docErrors: new Map()};
class Element {
  constructor() { this.children = []; this.style = {}; this.dataset = {}; this.classList = {toggle(){},add(){}}; }
  set innerHTML(value) { this.children = []; }
  appendChild(child) { this.children.push(child); }
  setAttribute() {}
  querySelector() { return null; }
  remove() {}
}
const elements = new Map();
const document = {createElement: () => new Element(), querySelectorAll: () => [],
  getElementById: (id) => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); },
  querySelector: () => new Element()};
const location = {hash: '#/commodities/copper'};
const loaded = [];
const valuations = [];
const valuationModule = {createSession(doc, options) {
  assert.equal(options.dataPath, ['aluminum','tungsten','bismuth','antimony','tin'].includes(state.subtab) ? 'commodities/specialty-valuation' : state.subtab === 'mining' ? 'commodities/mining-valuation' : 'commodities/valuation');
  return {summary(ids) { valuations.push(['summary', ...ids]); return new Element(); },
    company(id) { valuations.push(['company', id]); return new Element(); }, destroy() {}};
}};
const renderCode = source.slice(source.indexOf('let renderSeq = 0;'), source.indexOf('\nfunction renderFootStatus'))
  .replace('import("./rare-prices.js")', 'Promise.resolve({comparisonCards: () => [], renderRarePrices: () => document.createElement("div")})')
  .replace('import(shippingValuation ? "./shipping-nav.js" : "./semicon-valuation.js")', 'Promise.resolve(valuationModule)');
const routeCode = source.slice(source.indexOf('function route()'), source.indexOf('\nfunction setRange'));
const api = new Function('state', 'document', 'window', 'location', 'loadDoc', 'docError', 'renderCard', 'staleDays',
  'renderFootStatus', 'setRange', 'renderMineralSupply', 'renderKoreaMineralTrade', 'renderCopperMines', 'dismissFinancialMemo', 'renderMiningCompanies', 'renderGoldMiners', 'renderMinePortfolios', 'valuationModule', renderCode + '\n' + routeCode + '\nreturn {route, renderIndustry};')(
  state, document, {}, location, async (industry, id) => {loaded.push(id); return {name:id, updated:'2026-10-01'};},
  () => undefined, () => new Element(), () => null, () => {}, () => {}, () => new Element(), () => new Element(), () => new Element(), () => {}, () => new Element(), () => new Element(), () => new Element(), valuationModule);
(async () => {
  const commodities = catalog.industries.find(i => i.id === 'commodities');
  assert.deepEqual(commodities.tabs.slice(0, 2).map(t => t.id), ['normal', 'rare_earth']);
  assert.deepEqual(commodities.sections.filter(s => s.indicators?.includes('comm_rare_prices')).map(s => s.tab), ['rare_earth']);
  api.route();
  await api.renderIndustry();
  assert.equal(state.subtab, 'copper');
  assert(loaded.includes('comm_copper_total_inventory'));
  assert(loaded.every(id => id.startsWith('comm_copper') || id.startsWith('comm_komis_copper') || id === 'comm_mineral_supply'));
  assert(!loaded.some(id => id.startsWith('comm_company_') || id.startsWith('company_mining_') || id.endsWith('_mine_portfolios')));
  assert(loaded.includes('comm_komis_copper_501') && loaded.includes('comm_mineral_supply'));
  loaded.length = 0;
  location.hash = '#/commodities/unknown';
  api.route();
  await api.renderIndustry();
  assert.equal(state.subtab, 'normal');
  assert(!loaded.some(id => id.startsWith('comm_copper')));
  assert(!loaded.some(id => id.startsWith('comm_gold') || id.startsWith('comm_komis_gold') || id.startsWith('gold_')));
  assert(loaded.includes('comm_silver'));
  for (const tab of ['normal', 'copper', 'gold', 'mining', 'rare_earth', 'korea_trade', 'aluminum', 'tungsten', 'bismuth', 'antimony', 'tin']) {
    loaded.length = 0;
    location.hash = '#/commodities/' + tab;
    api.route();
    await api.renderIndustry();
    assert.equal(state.subtab, tab);
    const expected = catalog.industries.find(i => i.id === 'commodities').sections
      .filter(section => section.tab === tab && (tab !== 'copper' || section.view === 'indicators')).flatMap(section => [...(section.type === 'valuation_summary' ? [tab === 'mining' ? 'mining_valuation_index' : 'specialty_valuation_index'] : []), ...section.indicators, ...(section.minerals?.length ? ['comm_mineral_supply'] : []), ...(section.minerals?.includes('MNRL0008') ? ['comm_copper_world_supply'] : []), ...(section.companies || []).flatMap(c => c.indicators)]);
    assert.deepEqual([...new Set(loaded)], [...new Set(expected)], 'Each tab must load only its own prices and supply');
    assert(expected.length > 0);
    assert(elements.get('content').children.some(child => child.className === 'tab-description'));
    if (tab === 'gold') {
      for (const id of ['comm_gold', 'comm_komis_gold_701', 'comm_gold_silver_ratio', 'comm_mineral_supply', 'gold_miners', 'gold_mine_portfolios', 'gold_quote_kgc']) {
        assert(loaded.includes(id), `Gold tab must load ${id}`);
      }
      const goldSupply = catalog.industries.find(i => i.id === 'commodities').sections.filter(s => s.minerals?.includes('MNRL0046'));
      assert.deepEqual(goldSupply.map(s => s.tab), ['gold']);
    }
  }
  loaded.length=0;valuations.length=0;
  location.hash='#/commodities/copper/miners';api.route();await api.renderIndustry();
  assert.equal(state.copperView,'miners');
  assert(loaded.includes('copper_mine_portfolios') && loaded.includes('comm_copper_mines'));
  assert(!loaded.includes('gold_mine_portfolios'));
  assert(loaded.includes('company_mining_ero_revenue'));
  assert(loaded.includes('comm_company_scco_profit') && loaded.includes('comm_company_fcx_profit'));
  assert(loaded.includes('copper_valuation_index'));
  assert.deepEqual(valuations, [['summary','scco','fcx','ero'], ['company','scco'], ['company','fcx'], ['company','ero']]);
  assert(!loaded.includes('comm_company_scco_price') && !loaded.includes('comm_company_fcx_price'), 'One shared price chart per company');
  assert(!loaded.includes('comm_copper_total_inventory'));
  location.hash='#/commodities/copper/invalid';api.route();assert.equal(state.copperView,'indicators');
  const aliases = {overview:'normal', komis_base:'normal', komis_minor:'rare_earth', komis_energy:'normal', komis_other:'normal', mineral_supply:'copper'};
  for (const [old, target] of Object.entries(aliases)) {
    location.hash = '#/commodities/' + old;
    api.route();
    await api.renderIndustry();
    assert.equal(state.subtab, target, 'Old deep links should remain usable');
  }
  const commodity = catalog.industries.find(i => i.id === 'commodities');
  assert(commodity.sections.every(s => commodity.tabs.some(t => t.id === s.tab)));
  for (const section of commodity.sections) for (const id of [...section.indicators, ...(section.companies || []).flatMap(c => c.indicators)])
    assert(fs.existsSync(`data/commodities/${id}.json`));
  // Navigation keeps the document cache, so URLs must retain their namespaces.
  const settings = new Function('ind', 'state', source.slice(source.indexOf('  const miningValuation ='), source.indexOf('  const valuationNode =')) + '\nreturn {valuationPath, valuationIndex};');
  const cachedState = {docs: new Map(), docErrors: new Map()};
  const cachedLoader = new Function('state', 'fetch', source.slice(source.indexOf('async function loadDoc('), source.indexOf('// refresh.js')) + '\nreturn loadDoc;')(
    cachedState, async url => ({ok:true, json:async()=>({url})}));
  for (const [industry, subtab] of [['commodities','copper'],['commodities','mining'],['commodities','aluminum'],['commodities','tin'],['semicon','memory'],['commodities','copper']]) {
    const {valuationPath, valuationIndex} = settings({id:industry}, {subtab});
    const doc = await cachedLoader(valuationPath, valuationIndex);
    assert.equal(doc.url, `data/${valuationPath}/${valuationIndex}.json`);
  }
  for (const [namespace, unit] of [['telecom', '백만 USD'], ['quantum', '백만 KRW'], ['telecom', '백만 USD']]) {
    for (const metric of ['revenue', 'profit']) {
      const id = 'company_kt_' + metric;
      const actual = fs.readFileSync(`data/${namespace}/${id}.json`, 'utf8');
      assert.equal(JSON.parse(actual).unit, unit);
      assert.equal((await cachedLoader(namespace, id)).url, `data/${namespace}/${id}.json`);
    }
  }
  const errorState = {docs: new Map(), docErrors: new Map()};
  const errorApi = new Function('state', 'fetch', source.slice(source.indexOf('async function loadDoc('), source.indexOf('// refresh.js')) +
    '\nreturn {loadDoc, docError};')(errorState, async path => path.includes('/telecom/') ?
    {ok:false,status:503} : {ok:true,json:async()=>({unit:'백만 KRW'})});
  const ktId = 'company_kt_revenue';
  assert.equal(await errorApi.loadDoc('telecom', ktId), null);
  assert.equal(errorApi.docError('telecom', ktId), 'HTTP 503');
  assert.equal((await errorApi.loadDoc('quantum', ktId)).unit, '백만 KRW');
  assert.equal(errorApi.docError('quantum', ktId), undefined);
  console.log('PASS: commodity tabs, isolated gold and copper views, Ero and old links');
})().catch(e => { console.error(e); process.exitCode = 1; });
