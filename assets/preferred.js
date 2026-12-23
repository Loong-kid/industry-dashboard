// 자본시장활성화 TF > 우선주: 본주·우선주 가격과 괴리율 추이, 전 종목 괴리율 표.
const won = new Intl.NumberFormat("ko-KR");
const pct = new Intl.NumberFormat("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const RANGES = [["1y", "1년", 365], ["3y", "3년", 365 * 3], ["5y", "5년", 365 * 5], ["all", "전체", null]];
const DEFAULT_CODE = "005935";
const series = new Map(); // code -> Promise<doc>
let selected = DEFAULT_CODE;
let range = "3y";
let sortKey = "gap";
let sortDir = -1;

const fmtPct = (v) => v == null ? "—" : `${pct.format(v)}%`;
const fmtWon = (v) => v == null ? "—" : `${won.format(v)}원`;
const fmtCap = (eok) => eok == null ? "—" : eok >= 10000 ? `${pct.format(eok / 10000)}조원` : `${won.format(eok)}억원`;
const gapOf = (row) => Math.round(10000 * (row[1] - row[2]) / row[1]) / 100;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function token(name, fallback) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function loadSeries(code) {
  if (!series.has(code)) {
    series.set(code, fetch(`data/capital_market/preferred/${code}.json`).then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    }).catch((error) => { series.delete(code); throw error; }));
  }
  return series.get(code);
}

function metric(label, value, detail) {
  const item = el("div");
  const amount = el("dd", "cmt-metric-value");
  amount.append(value);
  item.append(el("dt", "", label), amount, el("dd", "cmt-muted", detail));
  return item;
}

function cutoff(rows) {
  const days = RANGES.find(([id]) => id === range)[2];
  if (!days || !rows.length) return rows;
  const last = Date.parse(rows.at(-1)[0] + "T00:00:00Z");
  const from = new Date(last - days * 864e5).toISOString().slice(0, 10);
  return rows.filter((r) => r[0] >= from);
}

export function renderPreferred(doc, { colors = ["#2a78d6", "#1baf7a", "#eda100", "#008300", "#4a3aa7"], registerChart = () => {} } = {}) {
  // 현재 시가총액: 본주 + 그 회사 우선주 전부(현대차처럼 우선주가 여러 종류면 모두 더함).
  const prefTotal = new Map();
  for (const p of doc.rows) prefTotal.set(p.common_code, (prefTotal.get(p.common_code) || 0) + (p.pref_cap_eok || 0));
  const pairs = doc.rows.map((p) => {
    const total = p.common_cap_eok == null ? null : p.common_cap_eok + prefTotal.get(p.common_code);
    return { ...p, total_cap_eok: total, other_pref_cap_eok: prefTotal.get(p.common_code) - (p.pref_cap_eok || 0),
      pref_share: total && p.pref_cap_eok != null ? Math.round(1000 * p.pref_cap_eok / total) / 10 : null };
  });
  const byCode = new Map(pairs.map((p) => [p.code, p]));
  if (!byCode.has(selected)) selected = byCode.has(DEFAULT_CODE) ? DEFAULT_CODE : pairs[0]?.code;
  const root = el("div", "card cmt-card pfd-card");

  // ── 종목·기간 선택 ──
  const tools = el("div", "cmt-tools pfd-tools");
  const search = el("input");
  search.type = "search";
  search.placeholder = "종목명·코드 검색";
  search.setAttribute("aria-label", "우선주 검색");
  const picker = el("select");
  picker.setAttribute("aria-label", "우선주 선택");
  const ranges = el("div", "pfd-ranges");
  ranges.setAttribute("role", "group");
  ranges.setAttribute("aria-label", "기간");
  for (const [id, label] of RANGES) {
    const b = el("button", "", label);
    b.type = "button";
    b.dataset.range = id;
    ranges.append(b);
  }
  tools.append(search, picker, ranges);

  const metrics = el("dl", "cmt-metrics pfd-metrics");
  const priceBox = el("div", "pfd-chart");
  const gapBox = el("div", "pfd-chart pfd-chart-gap");
  const priceCanvas = el("canvas");
  const gapCanvas = el("canvas");
  priceCanvas.setAttribute("role", "img");
  gapCanvas.setAttribute("role", "img");
  priceBox.append(el("h3", "pfd-chart-title", "본주·우선주 종가"), el("div", "pfd-legend"), el("div", "pfd-canvas"));
  priceBox.querySelector(".pfd-canvas").append(priceCanvas);
  gapBox.append(el("h3", "pfd-chart-title", "괴리율 (본주 대비 우선주 할인율)"), el("div", "pfd-canvas"));
  gapBox.querySelector(".pfd-canvas").append(gapCanvas);
  const status = el("p", "cmt-muted pfd-status");
  status.setAttribute("role", "status");

  // ── 전 종목 표 ──
  const tableTitle = el("h3", "pfd-table-title", "전 종목 괴리율");
  const scroll = el("div", "cmt-scroll");
  scroll.tabIndex = 0;
  const table = el("table", "cmt-table pfd-table");
  const columns = [
    ["name", "우선주", false], ["common_name", "본주", false], ["gap", "현재 괴리율", true], ["gap_1y_avg", "1년 평균", true],
    ["gap_1y_range", "1년 범위", true], ["gap_3y_pctile", "3년 백분위", true], ["pref_close", "우선주 종가", true],
    ["common_cap_eok", "본주 시총", true], ["pref_cap_eok", "우선주 시총", true], ["total_cap_eok", "합계 시총", true], ["pref_share", "우선주 비중", true],
  ];
  const thead = el("thead");
  const headRow = el("tr");
  for (const [key, label, num] of columns) {
    const th = el("th", num ? "cmt-number" : "");
    th.scope = "col";
    if (key === "gap_1y_range") th.textContent = label;
    else {
      const b = el("button", "", label);
      b.type = "button";
      b.dataset.sort = key;
      th.append(b);
    }
    headRow.append(th);
  }
  thead.append(headRow);
  const tbody = el("tbody");
  table.append(thead, tbody);
  scroll.append(table);
  const note = el("p", "cmt-muted cmt-note",
    `${doc.note} 괴리율 = ${doc.gap_formula}. 시가총액은 현재 기준(네이버페이 증권)이고 합계는 본주와 그 회사 우선주 전부를 더한 값, 우선주 비중은 합계 중 해당 우선주의 몫입니다. 3년 백분위는 최근 3년 중 오늘보다 괴리율이 작거나 같았던 날의 비율입니다(100이면 3년 중 가장 크게 벌어진 상태). 기준일 ${doc.updated} · 출처 ${doc.source}.`);

  root.append(tools, metrics, priceBox, gapBox, status, tableTitle, scroll, note);

  function filtered() {
    const q = search.value.trim().toLowerCase();
    return pairs.filter((p) => !q || p.name.toLowerCase().includes(q) || p.common_name.toLowerCase().includes(q) || p.code.toLowerCase().includes(q));
  }

  function fillPicker() {
    const list = filtered();
    picker.innerHTML = "";
    for (const p of (list.length ? list : pairs)) {
      const o = el("option", "", `${p.name} (${p.code}) · 괴리율 ${fmtPct(p.gap)}`);
      o.value = p.code;
      picker.append(o);
    }
    picker.value = byCode.has(selected) && [...picker.options].some((o) => o.value === selected) ? selected : picker.options[0]?.value;
  }

  function drawTable() {
    const value = (p) => sortKey === "name" || sortKey === "common_name" ? p[sortKey] : (p[sortKey] ?? -Infinity);
    const rows = filtered().slice().sort((a, b) => {
      const x = value(a), y = value(b);
      return (typeof x === "string" ? x.localeCompare(y, "ko") : x - y) * sortDir;
    });
    tbody.innerHTML = "";
    for (const p of rows) {
      const tr = el("tr", p.code === selected ? "pfd-selected" : "");
      tr.dataset.code = p.code;
      const name = el("th");
      name.scope = "row";
      const pick = el("button", "pfd-pick", p.name);
      pick.type = "button";
      pick.dataset.code = p.code;
      name.append(pick, el("small", "", `${p.code} · ${p.market}`));
      tr.append(name, el("td", "", p.common_name),
        el("td", "cmt-number", fmtPct(p.gap)), el("td", "cmt-number", fmtPct(p.gap_1y_avg)),
        el("td", "cmt-number", `${fmtPct(p.gap_1y_min)} ~ ${fmtPct(p.gap_1y_max)}`),
        el("td", "cmt-number", p.gap_3y_pctile == null ? "—" : String(p.gap_3y_pctile)),
        el("td", "cmt-number", fmtWon(p.pref_close)), el("td", "cmt-number", fmtCap(p.common_cap_eok)),
        el("td", "cmt-number", fmtCap(p.pref_cap_eok)), el("td", "cmt-number", fmtCap(p.total_cap_eok)), el("td", "cmt-number", fmtPct(p.pref_share)));
      tbody.append(tr);
    }
    for (const th of headRow.children) {
      const b = th.querySelector("button");
      if (b && b.dataset.sort === sortKey) th.setAttribute("aria-sort", sortDir > 0 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    }
  }

  let priceChart = null;
  let gapChart = null;
  let drawSeq = 0;

  function capMetric(pair) {
    const item = metric("시가총액 (현재)", fmtCap(pair.total_cap_eok), "");
    const detail = item.lastChild;
    detail.textContent = `본주 ${fmtCap(pair.common_cap_eok)} · ${pair.name} ${fmtCap(pair.pref_cap_eok)}`
      + (pair.other_pref_cap_eok > 0 ? ` · 다른 우선주 ${fmtCap(pair.other_pref_cap_eok)}` : "")
      + ` · 우선주 비중 ${fmtPct(pair.pref_share)}`;
    if (pair.total_cap_eok) {
      const bar = el("div", "pfd-capbar");
      bar.setAttribute("role", "img");
      bar.setAttribute("aria-label", `합계 시가총액 중 본주 ${fmtPct(100 * pair.common_cap_eok / pair.total_cap_eok)}, ${pair.name} ${fmtPct(pair.pref_share)}`);
      for (const [value, color] of [[pair.common_cap_eok, colors[0]], [pair.pref_cap_eok, colors[1]], [pair.other_pref_cap_eok, null]]) {
        if (!value) continue;
        const seg = el("i", color ? "" : "pfd-capbar-other");
        seg.style.width = `${100 * value / pair.total_cap_eok}%`;
        if (color) seg.style.background = color;
        bar.append(seg);
      }
      item.insertBefore(bar, detail);
    }
    return item;
  }

  function makeCharts() {
    if (priceChart || !globalThis.Chart || !root.isConnected) return Boolean(priceChart);
    const ink = token("--ink-2", "#52514e");
    const grid = token("--grid", "#e1e0d9");
    const base = (yFormat) => ({
      responsive: true, maintainAspectRatio: false, animation: false, normalized: true, parsing: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { type: "linear", grid: { display: false }, ticks: { color: ink, maxTicksLimit: 6, callback: (v) => new Date(v).toISOString().slice(0, 7) } },
        y: { grid: { color: grid }, border: { display: false }, ticks: { color: ink, maxTicksLimit: 5, callback: yFormat } },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { title: (items) => items[0] ? new Date(items[0].parsed.x).toISOString().slice(0, 10) : "" } },
      },
      elements: { point: { radius: 0, hoverRadius: 4, hitRadius: 8 }, line: { borderWidth: 2, tension: 0 } },
    });
    const priceOptions = base((v) => won.format(v));
    priceOptions.plugins.tooltip.callbacks.label = (item) => `${item.dataset.label}: ${fmtWon(item.parsed.y)}`;
    priceChart = new globalThis.Chart(priceCanvas, { type: "line", data: { datasets: [] }, options: priceOptions });
    const gapOptions = base((v) => `${v}%`);
    gapOptions.plugins.tooltip.callbacks.label = (item) => `${item.dataset.label}: ${fmtPct(item.parsed.y)}`;
    gapChart = new globalThis.Chart(gapCanvas, { type: "line", data: { datasets: [] }, options: gapOptions });
    registerChart(priceChart);
    registerChart(gapChart);
    return true;
  }

  async function drawPair() {
    const seq = ++drawSeq;
    const pair = byCode.get(selected);
    if (!pair) return;
    metrics.innerHTML = "";
    metrics.append(
      metric("본주 종가", fmtWon(pair.common_close), `${pair.common_name} · ${pair.date}`),
      metric("우선주 종가", fmtWon(pair.pref_close), `${pair.name}`),
      metric("현재 괴리율", fmtPct(pair.gap), `3년 백분위 ${pair.gap_3y_pctile ?? "—"}`),
      metric("1년 평균 괴리율", fmtPct(pair.gap_1y_avg), `범위 ${fmtPct(pair.gap_1y_min)} ~ ${fmtPct(pair.gap_1y_max)}`),
      capMetric(pair),
    );
    for (const b of ranges.children) b.setAttribute("aria-pressed", String(b.dataset.range === range));
    status.textContent = "가격 추이를 불러오는 중입니다.";
    let data;
    try {
      data = await loadSeries(pair.code);
    } catch (error) {
      if (seq === drawSeq) status.textContent = `가격 추이를 불러오지 못했습니다 (${error.message}). 표의 최신 값은 그대로 볼 수 있습니다.`;
      return;
    }
    if (seq !== drawSeq || !root.isConnected) return;
    if (!makeCharts()) {
      status.textContent = "차트 도구를 불러오지 못했습니다. 표에서 수치를 확인하세요.";
      return;
    }
    const rows = cutoff(data.rows);
    const t = (d) => Date.parse(d + "T00:00:00Z");
    priceChart.data.datasets = [
      { label: pair.common_name, data: rows.map((r) => ({ x: t(r[0]), y: r[1] })), borderColor: colors[0], backgroundColor: colors[0] },
      { label: pair.name, data: rows.map((r) => ({ x: t(r[0]), y: r[2] })), borderColor: colors[1], backgroundColor: colors[1] },
    ];
    const gaps = rows.map((r) => ({ x: t(r[0]), y: gapOf(r) }));
    const avg = gaps.reduce((s, p) => s + p.y, 0) / (gaps.length || 1);
    gapChart.data.datasets = [
      { label: "괴리율", data: gaps, borderColor: colors[4], backgroundColor: colors[4] },
      { label: "기간 평균", data: gaps.length ? [{ x: gaps[0].x, y: avg }, { x: gaps.at(-1).x, y: avg }] : [],
        borderColor: token("--muted", "#8a8985"), borderDash: [4, 4], borderWidth: 1, pointHitRadius: 0 },
    ];
    priceChart.update("none");
    gapChart.update("none");
    const legend = priceBox.querySelector(".pfd-legend");
    legend.innerHTML = "";
    for (const ds of priceChart.data.datasets) {
      const item = el("span", "pfd-key");
      const swatch = el("i");
      swatch.style.background = ds.borderColor;
      item.append(swatch, ds.label);
      legend.append(item);
    }
    priceCanvas.setAttribute("aria-label", `${pair.common_name}와 ${pair.name}의 일별 종가 추이`);
    gapCanvas.setAttribute("aria-label", `${pair.name} 괴리율 추이, 기간 평균 ${fmtPct(avg)}`);
    status.textContent = rows.length
      ? `${rows[0][0]} ~ ${rows.at(-1)[0]} · ${won.format(rows.length)}거래일 · 기간 평균 괴리율 ${fmtPct(avg)} · 자료 시작 ${data.rows[0][0]}`
      : "선택한 기간에 거래일이 없습니다.";
  }

  function choose(code) {
    if (!byCode.has(code)) return;
    selected = code;
    picker.value = code;
    for (const tr of tbody.children) tr.classList.toggle("pfd-selected", tr.dataset.code === code);
    drawPair();
  }

  search.addEventListener("input", () => {
    fillPicker();
    drawTable();
    // 검색으로 목록이 바뀌면 선택 칸에 보이는 종목과 차트를 맞춘다.
    if (picker.value && picker.value !== selected) choose(picker.value);
  });
  picker.addEventListener("change", () => choose(picker.value));
  ranges.addEventListener("click", (event) => {
    const b = event.target.closest("[data-range]");
    if (b) { range = b.dataset.range; drawPair(); }
  });
  headRow.addEventListener("click", (event) => {
    const b = event.target.closest("[data-sort]");
    if (!b) return;
    ({ key: sortKey, dir: sortDir } = nextTableSort({ key: sortKey, dir: sortDir }, b.dataset.sort,
      b.dataset.sort.includes("name") ? 1 : -1, { key: "gap", dir: -1 }));
    drawTable();
  });
  tbody.addEventListener("click", (event) => {
    const b = event.target.closest(".pfd-pick");
    if (!b) return;
    choose(b.dataset.code);
    tools.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  fillPicker();
  drawTable();
  queueMicrotask(drawPair);
  return root;
}
