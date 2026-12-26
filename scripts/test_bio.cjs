// 바이오 탭 화면 계산 시험 (DOM 없이 순수 함수만)
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const root = path.join(__dirname, "..");
(async () => {
  const src = fs.readFileSync(path.join(root, "assets/bio.js"), "utf8");
  const m = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
  const t = (o) => ({id: "NCT1", t: "", s: "R", ind: 1, c: "a", cn: "A", a: "암", pc: "2027-03", ...o});
  assert.equal(m.conditionKo("Non-small Cell Lung Cancer"), "비소세포폐암");
  assert.equal(m.conditionKo("Unknown thing"), "Unknown thing");
  // 비슷한 이름에 잘못 걸리던 것들
  for (const [en, ko] of [["Benign Prostatic Hyperplasia", "전립선 비대증"], ["Human Immunodeficiency Virus Type 1 (HIV-1)", "HIV"], ["Gaucher Disease Type 1", "고셔병"], ["Spinal Muscular Atrophy Type 2", "척수성 근위축증"], ["Diabetes Mellitus, Type 2", "2형 당뇨"], ["Type 1 Diabetes", "1형 당뇨"], ["Type II Diabetes", "2형 당뇨"], ["Mycobacterium Infections, Nontuberculous", "비결핵 항산균 감염"], ["Refractory Meningioma", "수막종"], ["Hypertension, Pulmonary", "폐동맥 고혈압"], ["Postmenopausal Osteoporosis", "골다공증"], ["Estrogen Receptor Positive (ER+), Human Epidermal Growth Factor Receptor 2 Negative", "유방암"]]) assert.equal(m.conditionKo(en), ko, en);
  assert.equal(m.drugName("ly-3502970"), "LY-3502970"); assert.equal(m.drugName("orforglipron"), "Orforglipron");
  const list = [t({id: "NCT1", d: ["retatrutide"], cd: ["Obesity"], vs: ["tirzepatide"], co: [["South Korea", 3]]}), t({id: "NCT2", s: "T"}), t({id: "NCT3", s: "C"})];
  assert.deepEqual(m.filterTrials(list, {query: "비만 reta"}).map(x => x.id), ["NCT1"]);
  assert.deepEqual(m.filterTrials(list, {status: "stop"}).map(x => x.id), ["NCT2"]);
  assert.deepEqual(m.filterTrials(list, {status: "live", head: true, korea: true}).map(x => x.id), ["NCT1"]);
  const base = 2026 * 12 + 11;
  assert.equal(m.isSoon(t({}), base), true); assert.equal(m.isSoon(t({pc: "2028-03"}), base), false); assert.equal(m.isSoon(t({s: "C"}), base), false);
  assert.deepEqual(m.byNextReadout([t({id: "past", pc: "2020-01"}), t({id: "done", s: "C", pc: "2026-01"}), t({id: "far", pc: "2029-01"}), t({id: "near", pc: "2027-01"})], base).map(x => x.id), ["near", "far", "past", "done"]);
  assert.equal(m.outsideFdaList("shingrix"), true); assert.equal(m.outsideFdaList("retatrutide"), false);
  const ranked = m.rankCompanies([t({}), t({id: "NCT4", c: "b", cn: "B"}), t({id: "NCT5", c: "b", cn: "B"}), t({id: "NCT6", ind: 0})], [{c: "b", name: "x", ids: ["NCT4"]}]);
  assert.deepEqual(ranked.map(r => [r.id, r.n, r.drugs || 0]), [["b", 2, 1], ["a", 1, 0]]);
  assert.equal(m.benchValue({value: -80, control: -6}, {use: "diff"}), -74);
  assert.equal(m.money(36508), "365억 달러"); assert.equal(m.money(250), "2.5억 달러"); assert.equal(m.money(12.3), "1,230만 달러"); assert.equal(m.money(null), "—");
  const grown = {y: {2024: 100, 2025: 150}, ls: [2025, 150], pk: [2025, 150]};
  assert.equal(Math.round(m.growthOf(grown, 2026).v), 50); assert.equal(Math.round(m.growthOf({...grown, ytd: [180, 120, "2026-09-30"]}, 2026).v), 50); assert.equal(m.growthOf(grown, 2028), null);
  const old = [{k: "a", b: "Alpha", o: "sold", cd: ["Obesity"], fda: ["2014-01-01", "Alpha", 1], s: {y: {2017: 9000}, ls: [2017, 9000], pk: [2017, 9000]}}, {k: "b", o: "sold", ema: ["2024-01-01", "B", 1], s: grown}, {k: "c", o: "met"}];
  assert.deepEqual(m.filterPast(old, {year: 2025}).map(d => d.k), ["b", "a", "c"]); assert.deepEqual(m.filterPast(old, {year: 2025, sort: "peak"}).map(d => d.k), ["a", "b", "c"]);
  assert.deepEqual(m.filterPast(old, {query: "비만 alpha"}).map(d => d.k), ["a"]); assert.deepEqual(m.filterPast(old, {since: "2020-01-01"}).map(d => d.k), ["b"]); assert.deepEqual(m.filterPast(old, {outcome: "met"}).map(d => d.k), ["c"]);
  const catalog = JSON.parse(fs.readFileSync(path.join(root, "data/catalog.json"), "utf8")).industries.find(i => i.id === "bio");
  assert.equal(catalog.tabs[0].id, "bigpharma");
  assert.ok(!/[\u{1F300}-\u{1FAFF}]/u.test(src), "이모지 금지");
  console.log("bio ok");
})().catch(e => { console.error(e); process.exit(1); });
