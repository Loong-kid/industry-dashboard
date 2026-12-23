// 자본시장활성화 TF > 모회사·자회사 시총: 단순 비율·지분 반영 비율 순위, 종목별 추이와 보유 상장사.
const int = new Intl.NumberFormat("ko-KR");
const dec1 = new Intl.NumberFormat("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const dec2 = new Intl.NumberFormat("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const RANGES = [["1y", "1년", 365], ["3y", "3년", 365 * 3], ["all", "5년", null]];
const DEFAULT_CODE = "060980"; // HL홀딩스
const PAGE_SIZE = 30;
const series = new Map(); // code -> Promise<doc>
let selected = DEFAULT_CODE;
let range = "3y";
let sortKey = "weighted";
let sortDir = -1;

export const fmtTimes = (v) => v == null ? "—" : `${dec2.format(v)}배`;
const fmtPct = (v) => v == null ? "—" : `${dec1.format(v)}%`;
const fmtCap = (eok) => eok == null ? "—" : eok >= 10000 ? `${dec1.format(eok / 10000)}조원` : `${int.format(eok)}억원`;
export const subsLabel = (row) => row.subs[0].name + (row.subs.length > 1 ? ` 외 ${row.subs.length - 1}` : "");
const quoteUrl = (code) => `https://finance.naver.com/item/main.naver?code=${encodeURIComponent(code)}`;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function external(text, href) {
  const a = el("a", "", text);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function button(text, className) {
  const b = el("button", className, text);
  b.type = "button";
  return b;
}

function select(label, options) {
  const s = el("select");
  s.setAttribute("aria-label", label);
  for (const [value, text] of options) {
    const o = el("option", "", text);
    o.value = value;
    s.append(o);
  }
  return s;
}

function token(name, fallback) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function metric(label, value, detail) {
  const item = el("div");
  item.append(el("dt", "", label), el("dd", "cmt-metric-value", value), el("dd", "cmt-muted", detail));
  return item;
}

function loadSeries(code) {
  if (!series.has(code)) {
    series.set(code, fetch(`data/capital_market/parent_ratio/${code}.json`).then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    }).catch((error) => { series.delete(code); throw error; }));
  }
  return series.get(code);
}

function cutoff(rows) {
  const days = RANGES.find(([id]) => id === range)[2];
  if (!days || !rows.length) return rows;
  const from = new Date(Date.parse(rows.at(-1)[0] + "T00:00:00Z") - days * 864e5).toISOString().slice(0, 10);
  return rows.filter((r) => r[0] >= from);
}

export function renderParentRatio(doc, { colors = ["#2a78d6", "#1baf7a"], registerChart = () => {} } = {}) {
  const byCode = new Map(doc.rows.map((r) => [r.code, r]));
  if (!byCode.has(selected)) selected = byCode.has(DEFAULT_CODE) ? DEFAULT_CODE : doc.rows[0]?.code;
  const root = el("div", "card cmt-card pfd-card prt-card");
  const threshold = doc.subsidiary_pct;

  // ── 종목·기간 선택 ──
  const tools = el("div", "cmt-tools pfd-tools");
  const search = el("input");
  search.type = "search";
  search.placeholder = "모회사·자회사·코드 검색";
  search.setAttribute("aria-label", "모회사 또는 자회사 검색");
  const picker = select("모회사 선택", []);
  const ranges = el("div", "pfd-ranges");
  ranges.setAttribute("role", "group");
  ranges.setAttribute("aria-label", "기간");
  for (const [id, label] of RANGES) {
    const b = button(label);
    b.dataset.range = id;
    ranges.append(b);
  }
  tools.append(search, picker, ranges);

  const metrics = el("dl", "cmt-metrics prt-metrics");
  const chartBox = el("div", "pfd-chart");
  const canvas = el("canvas");
  canvas.setAttribute("role", "img");
  const legend = el("div", "pfd-legend");
  const holder = el("div", "pfd-canvas");
  holder.append(canvas);
  chartBox.append(el("h3", "pfd-chart-title", "모회사 시총 대비 자회사 시총 비율"), legend, holder);
  const status = el("p", "cmt-muted pfd-status");
  status.setAttribute("role", "status");

  // ── 보유 상장사 ──
  const heldTitle = el("h3", "pfd-table-title");
  const heldScroll = el("div", "cmt-scroll");
  heldScroll.tabIndex = 0;
  const heldTable = el("table", "cmt-table prt-held");
  const heldHead = heldTable.createTHead().insertRow();
  for (const [label, num] of [["보유 상장사"], ["지분율", 1], ["시가총액", 1], ["지분 가치", 1], ["모회사 시총 대비", 1], ["비율 반영"], ["공시 기준일", 1]]) {
    const th = el("th", num ? "cmt-number" : "", label);
    th.scope = "col";
    heldHead.append(th);
  }
  const heldBody = heldTable.createTBody();
  heldScroll.append(heldTable);

  // ── 전 종목 표 ──
  const rankTitle = el("h3", "pfd-table-title", "전 종목 비율");
  const filters = el("div", "cmt-tools");
  const group = select("모회사 구분", [["", "모회사 전체"], ["holding", "지주사만"], ["other", "지주사 제외"]]);
  const market = select("시장", [["", "전체 시장"], ["KOSPI", "코스피"], ["KOSDAQ", "코스닥"]]);
  const pbr = select("PBR", [["", "PBR 전체"], ["0.5", "0.5배 미만"], ["0.8", "0.8배 미만"], ["1", "1.0배 미만"]]);
  const over = select("지분 반영 비율", [["", "비율 전체"], ["1", "지분 반영 1배 이상"], ["2", "지분 반영 2배 이상"]]);
  filters.append(group, market, pbr, over);
  const scroll = el("div", "cmt-scroll");
  scroll.tabIndex = 0;
  const table = el("table", "cmt-table pfd-table prt-table");
  const columns = [["name", "모회사"], ["cap_eok", "시가총액", 1], ["pbr", "PBR", 1], ["subs", "상장 자회사"],
    ["sub_cap_eok", "자회사 시총", 1], ["simple", "단순 비율", 1], ["weighted", "지분 반영 비율", 1],
    ["weighted_1y_avg", "지분 반영 1년 평균", 1], ["weighted_3y_pctile", "3년 백분위", 1]];
  const headRow = table.createTHead().insertRow();
  for (const [key, label, num] of columns) {
    const th = el("th", num ? "cmt-number" : "");
    th.scope = "col";
    const b = button(label);
    b.dataset.sort = key;
    th.append(b);
    headRow.append(th);
  }
  const tbody = table.createTBody();
  scroll.append(table);
  const pager = el("div", "cmt-pagination");
  const count = el("span", "cmt-muted");
  count.setAttribute("aria-live", "polite");
  const prev = button("이전"), next = button("다음");
  pager.append(count, prev, next);
  let page = 0;

  const note = el("ul", "cmt-muted cmt-note prt-note");
  for (const line of [
    `코스피·코스닥 상장사 ${int.format(doc.listed_total)}곳의 최신 정기보고서를 읽어, 다른 상장사 지분을 ${threshold}% 이상 직접 가진 ${int.format(doc.rows.length)}곳을 모두 실었습니다.`,
    "단순 비율 = 자회사 시총 합 ÷ 모회사 시총. 지분 반영 비율 = (자회사 시총 × 지분율)의 합 ÷ 모회사 시총이며, 1배를 넘으면 자회사 지분 가치가 모회사 시총보다 큽니다.",
    "시가총액은 보통주 기준입니다. 비상장 자회사, 순차입금, 지분을 팔 때 내는 세금은 넣지 않았습니다. 자회사가 가진 손자회사는 이중 계산을 피하려고 더하지 않았습니다.",
    "지분율은 자회사가 공시한 최대주주 현황(분기마다)을 먼저 쓰고, 거기에 없는 지분은 모회사의 타법인 출자현황(반기마다)에서 가져옵니다. 보고서 이후의 지분 변동은 다음 보고서 때 반영됩니다.",
    "차트의 과거 구간은 수정주가에 지금의 주식 수와 지분율을 곱한 주간 근사치입니다. 증자·소각·지분 변동이 있었던 시기에는 실제와 다를 수 있습니다. 자회사는 상장한 주부터 더하므로 그때 비율이 한 번에 뜁니다. 기록 시작일부터는 매일 실제 값을 쌓습니다.",
    `3년 백분위는 최근 3년 주말 값 중 지금보다 지분 반영 비율이 낮거나 같았던 비율입니다(100이면 3년 중 가장 높은 상태). 기준일 ${doc.updated} · 출처 ${doc.source}.`,
  ]) note.append(el("li", "", line));

  root.append(tools, metrics, chartBox, status, heldTitle, heldScroll, rankTitle, filters, scroll, pager, note);

  const compact = (s) => s.replace(/\s/g, "").toLowerCase();
  const haystack = new Map(doc.rows.map((r) => [r.code, compact([r.name, r.code, ...r.subs.flatMap((s) => [s.name, s.code])].join("|"))]));

  function found() {
    const q = compact(search.value);
    // 모회사 이름이 맞는 종목을 자회사 이름만 맞는 종목보다 먼저 보여 준다.
    return doc.rows.filter((r) => !q || haystack.get(r.code).includes(q))
      .sort((a, b) => Number(compact(b.name).includes(q)) - Number(compact(a.name).includes(q)));
  }

  function fillPicker() {
    const list = found();
    picker.replaceChildren();
    for (const r of (list.length ? list : doc.rows)) {
      const o = el("option", "", `${r.name} (${r.code}) · 지분 반영 ${fmtTimes(r.weighted)}`);
      o.value = r.code;
      picker.append(o);
    }
    picker.value = [...picker.options].some((o) => o.value === selected) ? selected : picker.options[0]?.value;
  }

  function drawTable() {
    const rows = found().filter((r) => (!group.value || (group.value === "holding") === Boolean(r.holding)) &&
      (!market.value || r.market === market.value) && (!pbr.value || (r.pbr != null && r.pbr < Number(pbr.value))) &&
      (!over.value || r.weighted >= Number(over.value)));
    const value = (r) => sortKey === "subs" ? r.subs[0].name : r[sortKey];
    rows.sort((a, b) => {
      const x = value(a), y = value(b);
      if (x == null || y == null) return Number(x == null) - Number(y == null);
      return (typeof x === "string" ? x.localeCompare(y, "ko") : x - y) * sortDir;
    });
    page = Math.min(page, Math.max(0, Math.ceil(rows.length / PAGE_SIZE) - 1));
    const offset = page * PAGE_SIZE;
    tbody.replaceChildren();
    for (const r of rows.slice(offset, offset + PAGE_SIZE)) {
      const tr = tbody.insertRow();
      tr.dataset.code = r.code;
      tr.classList.toggle("pfd-selected", r.code === selected);
      const name = el("th");
      name.scope = "row";
      name.append(button(r.name, "pfd-pick"), el("small", "", `${r.code} · ${r.market}${r.holding ? " · 지주사" : ""}`));
      const subs = el("td", "prt-subs", subsLabel(r));
      subs.title = r.subs.map((s) => `${s.name} ${fmtPct(s.pct)}`).join(", ");
      tr.append(name, el("td", "cmt-number", fmtCap(r.cap_eok)), el("td", "cmt-number", fmtTimes(r.pbr)), subs,
        el("td", "cmt-number", fmtCap(r.sub_cap_eok)), el("td", "cmt-number", fmtTimes(r.simple)),
        el("td", "cmt-number prt-strong", fmtTimes(r.weighted)), el("td", "cmt-number", fmtTimes(r.weighted_1y_avg)),
        el("td", "cmt-number", r.weighted_3y_pctile == null ? "—" : String(r.weighted_3y_pctile)));
    }
    if (!rows.length) {
      const empty = tbody.insertRow().insertCell();
      empty.colSpan = columns.length;
      empty.textContent = "조건에 맞는 종목이 없습니다.";
    }
    count.textContent = rows.length ? `${offset + 1}–${Math.min(offset + PAGE_SIZE, rows.length)} / ${rows.length}개` : "0개";
    prev.disabled = page === 0;
    next.disabled = offset + PAGE_SIZE >= rows.length;
    for (const th of headRow.children) {
      if (th.firstChild.dataset.sort === sortKey) th.setAttribute("aria-sort", sortDir > 0 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    }
  }

  function drawHeld(row) {
    heldTitle.textContent = `${row.name} 보유 상장사`;
    heldBody.replaceChildren();
    for (const [list, included] of [[row.subs, true], [row.others, false]]) {
      for (const h of list) {
        const tr = heldBody.insertRow();
        if (!included) tr.className = "prt-out";
        const name = el("th");
        name.scope = "row";
        name.append(external(h.name, quoteUrl(h.code)), el("small", "", h.code));
        const worth = h.cap_eok * h.pct / 100;
        const source = el("td", "cmt-number");
        source.append(external(h.asof, `https://dart.fss.or.kr/dsaf001/main.do?rcpNo=${h.rcept_no}`));
        tr.append(name, el("td", "cmt-number", `${dec2.format(h.pct)}%`), el("td", "cmt-number", fmtCap(h.cap_eok)),
          el("td", "cmt-number", fmtCap(Math.round(worth))), el("td", "cmt-number", fmtTimes(worth / row.cap_eok)),
          el("td", "", included ? "반영" : `제외 (${threshold}% 미만)`), source);
      }
    }
  }

  let chart = null;
  let drawSeq = 0;

  function makeChart() {
    if (chart || !globalThis.Chart || !root.isConnected) return Boolean(chart);
    const ink = token("--ink-2", "#52514e");
    chart = new globalThis.Chart(canvas, { type: "line", data: { datasets: [] }, options: {
      responsive: true, maintainAspectRatio: false, animation: false, normalized: true, parsing: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { type: "linear", grid: { display: false }, ticks: { color: ink, maxTicksLimit: 6, callback: (v) => new Date(v).toISOString().slice(0, 7) } },
        y: { beginAtZero: true, grid: { color: token("--grid", "#e1e0d9") }, border: { display: false }, ticks: { color: ink, maxTicksLimit: 6, callback: (v) => `${dec1.format(v)}배` } },
      },
      plugins: { legend: { display: false }, tooltip: {
        filter: (item) => !item.dataset.reference,
        callbacks: { title: (items) => items[0] ? new Date(items[0].parsed.x).toISOString().slice(0, 10) : "",
          label: (item) => `${item.dataset.label}: ${fmtTimes(item.parsed.y)}` } } },
      elements: { point: { radius: 0, hoverRadius: 4, hitRadius: 8 }, line: { borderWidth: 2, tension: 0 } },
    } });
    registerChart(chart);
    return true;
  }

  async function drawParent() {
    const seq = ++drawSeq;
    const row = byCode.get(selected);
    if (!row) return;
    metrics.replaceChildren(
      metric("모회사 시가총액", fmtCap(row.cap_eok), `${row.name} · PBR ${fmtTimes(row.pbr)} · ${doc.updated}`),
      metric("상장 자회사 시총 합", fmtCap(row.sub_cap_eok), row.subs.map((s) => s.name).slice(0, 3).join(", ") + (row.subs.length > 3 ? ` 외 ${row.subs.length - 3}` : "")),
      metric("단순 비율", fmtTimes(row.simple), "자회사 시총 합 ÷ 모회사 시총"),
      metric("지분 반영 비율", fmtTimes(row.weighted), row.others.length ? `${threshold}% 미만 지분까지 더하면 ${fmtTimes(row.weighted_all)}` : "보유 지분 가치 ÷ 모회사 시총"),
      metric("지분 반영 1년 평균", fmtTimes(row.weighted_1y_avg), `범위 ${dec2.format(row.weighted_1y_min)}~${fmtTimes(row.weighted_1y_max)} · 3년 백분위 ${row.weighted_3y_pctile}`),
    );
    drawHeld(row);
    for (const b of ranges.children) b.setAttribute("aria-pressed", String(b.dataset.range === range));
    status.textContent = "비율 추이를 불러오는 중입니다.";
    let data;
    try {
      data = await loadSeries(row.code);
    } catch (error) {
      if (seq === drawSeq) status.textContent = `비율 추이를 불러오지 못했습니다 (${error.message}). 표의 최신 값은 그대로 볼 수 있습니다.`;
      return;
    }
    if (seq !== drawSeq || !root.isConnected) return;
    if (!makeChart()) {
      status.textContent = "차트 도구를 불러오지 못했습니다. 표에서 수치를 확인하세요.";
      return;
    }
    const rows = cutoff(data.rows);
    const t = (d) => Date.parse(d + "T00:00:00Z");
    const radius = rows.length < 3 ? 3 : 0; // 점이 한두 개뿐이면 선이 안 보인다.
    const line = (label, i, color) => ({ label, data: rows.map((r) => ({ x: t(r[0]), y: r[i] })), borderColor: color, backgroundColor: color, pointRadius: radius });
    chart.data.datasets = [line("지분 반영 비율", 2, colors[0]), line("단순 비율", 1, colors[1]),
      { label: "1배", reference: true, data: rows.length ? [{ x: t(rows[0][0]), y: 1 }, { x: t(rows.at(-1)[0]), y: 1 }] : [],
        borderColor: token("--muted", "#8a8985"), borderDash: [4, 4], borderWidth: 1, pointHitRadius: 0, pointHoverRadius: 0 }];
    chart.update("none");
    legend.replaceChildren(...chart.data.datasets.map((ds) => {
      const item = el("span", "pfd-key");
      const swatch = el("i", ds.reference ? "prt-ref" : "");
      if (!ds.reference) swatch.style.background = ds.borderColor;
      item.append(swatch, ds.reference ? "1배 (모회사 시총과 같음)" : ds.label);
      return item;
    }));
    canvas.setAttribute("aria-label", `${row.name}의 단순 비율과 지분 반영 비율 추이`);
    status.textContent = `${rows[0][0]} ~ ${rows.at(-1)[0]} · ${data.live_from}부터 매일 실제 값 기록, 그 전은 주간 근사치`;
  }

  function choose(code) {
    if (!byCode.has(code)) return;
    selected = code;
    picker.value = code;
    for (const tr of tbody.children) tr.classList.toggle("pfd-selected", tr.dataset.code === code);
    drawParent();
  }

  search.addEventListener("input", () => {
    page = 0;
    fillPicker();
    drawTable();
    // 선택 칸에 보이는 종목과 차트를 항상 맞춘다.
    if (picker.value && picker.value !== selected) choose(picker.value);
  });
  picker.addEventListener("change", () => choose(picker.value));
  ranges.addEventListener("click", (event) => {
    const b = event.target.closest("[data-range]");
    if (b) { range = b.dataset.range; drawParent(); }
  });
  for (const control of [group, market, pbr, over]) control.addEventListener("change", () => { page = 0; drawTable(); });
  prev.addEventListener("click", () => { page--; drawTable(); });
  next.addEventListener("click", () => { page++; drawTable(); });
  headRow.addEventListener("click", (event) => {
    const key = event.target.closest("[data-sort]")?.dataset.sort;
    if (!key) return;
    ({ key: sortKey, dir: sortDir } = nextTableSort({ key: sortKey, dir: sortDir }, key,
      ["name", "subs", "pbr"].includes(key) ? 1 : -1, { key: "weighted", dir: -1 }));
    page = 0;
    drawTable();
  });
  tbody.addEventListener("click", (event) => {
    if (!event.target.closest(".pfd-pick")) return;
    const code = event.target.closest("tr").dataset.code;
    if (![...picker.options].some((o) => o.value === code)) { search.value = ""; fillPicker(); }
    choose(code);
    tools.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  fillPicker();
  drawTable();
  queueMicrotask(drawParent);
  return root;
}
