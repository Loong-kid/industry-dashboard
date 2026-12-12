const stateLabels = {
  AL: "앨라배마", AK: "알래스카", AZ: "애리조나", AR: "아칸소", CA: "캘리포니아",
  CO: "콜로라도", CT: "코네티컷", DE: "델라웨어", DC: "워싱턴 D.C.", FL: "플로리다",
  GA: "조지아", HI: "하와이", ID: "아이다호", IL: "일리노이", IN: "인디애나",
  IA: "아이오와", KS: "캔자스", KY: "켄터키", LA: "루이지애나", ME: "메인",
  MD: "메릴랜드", MA: "매사추세츠", MI: "미시간", MN: "미네소타", MS: "미시시피",
  MO: "미주리", MT: "몬태나", NE: "네브래스카", NV: "네바다", NH: "뉴햄프셔",
  NJ: "뉴저지", NM: "뉴멕시코", NY: "뉴욕", NC: "노스캐롤라이나", ND: "노스다코타",
  OH: "오하이오", OK: "오클라호마", OR: "오리건", PA: "펜실베이니아", RI: "로드아일랜드",
  SC: "사우스캐롤라이나", SD: "사우스다코타", TN: "테네시", TX: "텍사스", UT: "유타",
  VT: "버몬트", VA: "버지니아", WA: "워싱턴주", WV: "웨스트버지니아", WI: "위스콘신", WY: "와이오밍",
};
const metroLabels = {
  "Austin, TX": "오스틴", "Dallas, TX": "댈러스", "Fort Worth, TX": "포트워스",
  "Miami, FL": "마이애미", "Nashville, TN": "내슈빌", "San Antonio, TX": "샌안토니오",
  "Phoenix, AZ": "피닉스", "New York, NY": "뉴욕", "Los Angeles, CA": "로스앤젤레스",
  "Las Vegas, NV": "라스베이거스", "Houston, TX": "휴스턴", "San Francisco, CA": "샌프란시스코",
};
const prefs = {state: "TX", metric: "zhvi", priceSort: "name", priceQuery: "", metro: "Austin, TX", heat: "Austin, TX"};
const number = new Intl.NumberFormat("ko-KR", {maximumFractionDigits: 1});
const dollar = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 0});
const show = (value, format = number) => value == null ? "—" : format.format(value);
const signed = (value, unit = "%") => value == null ? "—" : `${value > 0 ? "+" : ""}${number.format(value)}${unit}`;
const difference = (a, b) => a == null || b == null ? null : a - b;
const rate = (a, b) => a == null || !b ? null : (a / b - 1) * 100;
const stateName = code => `${stateLabels[code]} (${code})`;
const metroName = name => metroLabels[name] ? `${metroLabels[name]} · ${name}` : name;

function element(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value != null) node.textContent = value;
  return node;
}

function select(parent, label, options, value, change) {
  const wrapper = element("label", "housing-control");
  wrapper.append(element("span", "", label));
  const input = element("select");
  for (const [key, title] of options) {
    const option = element("option", "", title);
    option.value = key;
    input.append(option);
  }
  if (options.some(([key]) => key === value)) input.value = value;
  input.addEventListener("change", () => change(input.value));
  wrapper.append(input);
  parent.append(wrapper);
  return input;
}

function search(parent, label, value, change) {
  const wrapper = element("label", "housing-control");
  const input = element("input");
  input.type = "search";
  input.placeholder = label;
  input.setAttribute("aria-label", label);
  input.value = value;
  input.addEventListener("input", () => change(input.value));
  wrapper.append(input);
  parent.append(wrapper);
}

function source(parent, label, url, period) {
  const foot = element("div", "housing-source");
  const link = element("a", "", label);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  foot.append(link);
  if (period) foot.append(element("span", "", period));
  parent.append(foot);
}

function table(headers, rows) {
  const scroller = element("div", "housing-table");
  const output = element("table");
  const head = output.createTHead().insertRow();
  headers.forEach(label => {
    const cell = element("th", "", label);
    cell.scope = "col";
    head.append(cell);
  });
  const body = output.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    row.forEach(value => {
      const cell = tr.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    });
  }
  if (!rows.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = headers.length;
    cell.textContent = "조건에 맞는 지역이 없습니다.";
  }
  scroller.tabIndex = 0;
  scroller.setAttribute("aria-label", headers[0] + " 비교표");
  scroller.append(output);
  return scroller;
}

function offsetMonth(day, monthsBack) {
  const [year, month] = day.slice(0, 7).split("-").map(Number);
  return new Date(Date.UTC(year, month - monthsBack, 0)).toISOString().slice(0, 10);
}

function ranked(rows, sort) {
  const byName = (a, b) => a.name.localeCompare(b.name, "en");
  return rows.sort(sort === "name" ? byName :
    (a, b) => (b[sort] ?? -Infinity) - (a[sort] ?? -Infinity) || byName(a, b));
}

function dataWindow(points, {from, to}) {
  return points.filter(([day]) => day >= from && (!to || day <= to));
}

function priceChart(canvas, points, colors) {
  const palette = getComputedStyle(canvas);
  const ink = palette.getPropertyValue("--muted").trim();
  const grid = palette.getPropertyValue("--grid").trim();
  const labels = points.map(([day]) => day.slice(0, 7));
  return new Chart(canvas, {
    type: "line",
    data: {labels, datasets: [{
      data: points.map(([, value]) => value), borderColor: colors[0],
      pointRadius: 0, pointHitRadius: 8, borderWidth: 1.5, tension: 0,
    }]},
    options: {
      animation: false, maintainAspectRatio: false, interaction: {mode: "index", intersect: false},
      plugins: {
        legend: {display: false},
        tooltip: {callbacks: {label: ctx => dollar.format(ctx.parsed.y)}},
      },
      scales: {
        x: {ticks: {color: ink, maxTicksLimit: 4, maxRotation: 0}, grid: {display: false}},
        y: {ticks: {color: ink, maxTicksLimit: 3, callback: v => `$${number.format(v / 1000)}k`}, grid: {color: grid}},
      },
    },
  });
}

function mountPrices(root, doc, options) {
  const controls = element("div", "housing-controls");
  const cards = element("div", "housing-price-grid");
  const headline = element("p", "housing-caption");
  const charts = [];
  let observer;
  function clear() {
    observer?.disconnect();
    charts.splice(0).forEach(chart => chart.destroy());
  }
  function render() {
    clear();
    cards.replaceChildren();
    const query = prefs.priceQuery.trim().toLowerCase();
    const stateRows = Object.entries(doc.series[prefs.metric]).map(([code, points]) => {
      const [day, value] = points.at(-1);
      const yearAgo = points.find(point => point[0] === offsetMonth(day, 12))?.[1];
      return {name: doc.states[code], code, points, day, value, yoy: rate(value, yearAgo)};
    }).filter(row => `${row.name} ${stateName(row.code)}`.toLowerCase().includes(query));
    ranked(stateRows, prefs.priceSort);
    headline.textContent = `${stateRows.length}개 지역 · ${prefs.metric === "zhvi" ? "단독주택의 전형적 가치, 평활·계절조정" : "단독주택·콘도 등의 실제 중위 거래가격, 비계절조정"}`;
    const plots = new Map();
    observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting || !entry.target.isConnected || !plots.has(entry.target)) continue;
        charts.push(priceChart(entry.target, plots.get(entry.target), options.colors));
        observer.unobserve(entry.target);
        plots.delete(entry.target);
      }
    }, {rootMargin: "320px"});
    for (const row of stateRows) {
      const card = element("article", "card housing-price-card");
      card.dataset.state = row.code;
      card.append(element("h3", "card-name", stateName(row.code)));
      const summary = element("div", "housing-price-summary");
      summary.append(element("span", "housing-latest", show(row.value, dollar)),
        element("span", row.yoy > 0 ? "housing-up" : row.yoy < 0 ? "housing-down" : "", signed(row.yoy)));
      card.append(summary, element("p", "housing-caption", `${row.day.slice(0, 7)} · 전년 동월 대비`));
      const points = dataWindow(row.points, options);
      if (points.length) {
        const plot = element("div", "housing-price-plot");
        const canvas = element("canvas");
        canvas.setAttribute("role", "img");
        canvas.setAttribute("aria-label", `${stateName(row.code)} 주택 가격 추이`);
        plot.append(canvas);
        card.append(plot);
        plots.set(canvas, points);
      } else {
        card.append(element("p", "housing-caption", "선택 기간에 관측값이 없습니다."));
      }
      cards.append(card);
    }
    if (!stateRows.length) cards.append(element("p", "housing-caption", "일치하는 주 이름이나 코드가 없습니다."));
    plots.forEach((_, canvas) => observer.observe(canvas));
  }
  select(controls, "가격 지표", [["zhvi", "단독주택 가치 (ZHVI)"], ["sales", "중위 거래가격"]], prefs.metric, value => {
    prefs.metric = value;
    render();
  });
  select(controls, "정렬", [["name", "주 이름 순"], ["value", "가격 높은 순"], ["yoy", "전년비 높은 순"]], prefs.priceSort, value => {
    prefs.priceSort = value;
    render();
  });
  search(controls, "주 이름·코드 검색", prefs.priceQuery, value => {
    prefs.priceQuery = value;
    render();
  });
  root.append(controls, headline, cards);
  source(root, "Data Provided by Zillow Group", doc.source, "월간");
  render();
  return clear;
}

function pointsOf(rows, column) {
  return rows.filter(row => row[column] != null).map(row => [row[0], row[column]]);
}

function makeCard(options, name, unit, series, label, url, id) {
  return options.renderCard({
    name, unit, series, source: label, source_url: url,
    default_series: Object.keys(series),
    ...(unit === "%" ? {change_mode: "percentage_points"} : {}),
    frequency: "monthly", month_labels: true, monthly_axis: true, span_gaps: false, strict_range: true,
    updated: Object.values(series).flatMap(points => points.slice(-1)).map(([day]) => day).sort().at(-1),
  }, id);
}

function chartPanel(root, options) {
  const grid = element("div", "grid");
  root.append(grid);
  let owned = [];
  return cards => {
    for (const chart of owned) {
      chart.destroy();
      const index = options.charts.indexOf(chart);
      if (index >= 0) options.charts.splice(index, 1);
    }
    const start = options.charts.length;
    const nodes = cards.map(args => makeCard(options, ...args));
    owned = options.charts.slice(start);
    grid.replaceChildren(...nodes);
  };
}

function permitRows(rows) {
  const byMonth = new Map(rows.map(row => [row[0], row]));
  return rows.flatMap(([day]) => {
    const months = Array.from({length: 12}, (_, i) => byMonth.get(offsetMonth(day, i)));
    if (months.some(row => !row)) return [];
    const [single, multi] = months.reduce(([s, m], row) => [s + row[1], m + row[2]], [0, 0]);
    return [[day, single, multi]];
  });
}

function mountStates(root, doc, view, options) {
  const permits = view === "permits";
  const controls = element("div", "housing-controls");
  root.append(controls);
  const renderCharts = chartPanel(root, options);
  const comparison = element("div");
  root.append(element("h2", "section-title", permits ? "최근 12개월 주별 허가 세대수" : "주별 매물 현황"), comparison);
  const allStates = Object.keys(doc.states).sort((a, b) => doc.states[a].localeCompare(doc.states[b], "en"));
  const annual = permits ? Object.fromEntries(allStates.map(code => [code, permitRows(doc.series[code])])) : null;
  const label = permits ? "U.S. Census Bureau · BPS" : "Realtor.com Research";
  const stateSelect = select(controls, "주 선택", allStates.map(code => [code, stateName(code)]), prefs.state, showState);
  let sortKey = "value";
  select(controls, "비교표 정렬", [
    ["value", permits ? "누적 허가 많은 순" : "활성 매물 많은 순"],
    ["yoy", "전년비 높은 순"],
    ...(permits ? [] : [["cut", "가격 인하율 높은 순"]]),
    ["name", "주 이름 순"],
  ], sortKey, value => {
    sortKey = value;
    showTable();
  });
  function showState(code) {
    prefs.state = code;
    const rows = doc.series[code];
    const region = stateName(code);
    const cards = permits ? [
      [`${region} · 건축허가 월간`, "세대", {"단독주택": pointsOf(rows, 1), "다가구": pointsOf(rows, 2)}, label, doc.source, "housing-permit-month"],
      [`${region} · 건축허가 최근 12개월 누적`, "세대", {"단독주택": pointsOf(annual[code], 1), "다가구": pointsOf(annual[code], 2)}, label, doc.source, "housing-permit-annual"],
    ] : [
      [`${region} · 매물 건수`, "건", {"활성 매물": pointsOf(rows, 1), "신규 매물": pointsOf(rows, 2), "계약 대기 매물": pointsOf(rows, 3)}, label, doc.source, "housing-listings-count"],
      [`${region} · 가격 인하 매물 비율`, "%", {"가격 인하 매물": pointsOf(rows, 4)}, label, doc.source, "housing-listings-cut"],
    ];
    renderCharts(cards);
  }
  function showTable() {
    const rows = allStates.map(code => {
      const history = permits ? annual[code] : doc.series[code];
      const latest = history.find(row => row[0] === doc.updated);
      const prior = history.find(row => row[0] === offsetMonth(doc.updated, 12));
      const total = row => row ? permits ? row[1] + row[2] : row[1] : null;
      return {code, name: doc.states[code], latest, value: total(latest), yoy: rate(total(latest), total(prior)), cut: latest?.[4]};
    });
    const headers = permits ? ["주", "전체 허가", "전년비", "단독주택", "다가구"] :
      ["주", "활성 매물", "활성 전년비", "신규 매물", "계약 대기", "인하 비율", "게시 기간"];
    comparison.replaceChildren(table(headers, ranked(rows, sortKey).map(row => {
      const button = element("button", "housing-table-link", stateName(row.code));
      button.type = "button";
      button.addEventListener("click", () => {
        stateSelect.value = row.code;
        showState(row.code);
        stateSelect.focus();
      });
      const latest = row.latest;
      return [button, show(row.value), signed(row.yoy), show(latest?.[permits ? 1 : 2]), show(latest?.[permits ? 2 : 3]),
        ...(permits ? [] : [row.cut == null ? "—" : `${show(row.cut)}%`, latest?.[5] == null ? "—" : `${show(latest[5])}일`])];
    })));
  }
  showState(stateSelect.value);
  showTable();
  source(root, label, doc.source, doc.updated.slice(0, 7));
}

function mountMetros(root, {metro_balance: balance, metro_heat: heat}, options) {
  const reports = Object.keys(balance.reports).sort();
  const metros = [...new Set(Object.values(balance.reports).flatMap(report => Object.keys(report.metros)))].sort();
  let month = reports.at(-1);
  let sortKey = "change";
  let query = "";
  const controls = element("div", "housing-controls");
  const summary = element("p", "housing-caption");
  const comparison = element("div");
  root.append(controls, summary, comparison);
  const chartControls = element("div", "housing-controls");
  root.append(element("h2", "section-title", "광역권별 추이"), chartControls);
  const renderCharts = chartPanel(root, options);
  const metroOptions = metros.map(name => [name, metroName(name)]);
  const heatOptions = Object.keys(heat.series).sort().map(name => [name, metroName(name)]);
  select(controls, "Redfin 관측월", [...reports].reverse().map(day => [day, day]), month, value => {
    month = value;
    showTable();
  });
  select(controls, "정렬", [["change", "매수자 협상력 상승 순"], ["gap", "매도자 초과율 높은 순"], ["name", "광역권 이름 순"]], sortKey, value => {
    sortKey = value;
    showTable();
  });
  search(controls, "광역권 검색", query, value => {
    query = value.trim().toLowerCase();
    showTable();
  });
  const metroSelect = select(chartControls, "Redfin 광역권", metroOptions, prefs.metro, value => {
    prefs.metro = value;
    if (heat.series[value]) {
      prefs.heat = value;
      heatSelect.value = value;
    }
    showCharts();
  });
  const heatSelect = select(chartControls, "Zillow 광역권", heatOptions, prefs.heat, value => {
    prefs.heat = value;
    showCharts();
  });
  function showTable() {
    const current = balance.reports[month];
    const prior = balance.reports[offsetMonth(month + "-01", 1).slice(0, 7)];
    const rows = Object.entries(current.metros).map(([name, row]) => ({
      name, ...row, change: difference(row.gap, prior?.metros[name]?.gap),
    }));
    const buyers = rows.filter(row => row.gap > 10).length;
    const sellers = rows.filter(row => row.gap < -10).length;
    summary.textContent = `${month} · ${rows.length}개 광역권 · 매수 우위 ${buyers}곳 · 균형 ${rows.length - buyers - sellers}곳 · 매도 우위 ${sellers}곳`;
    const visible = rows.filter(row => metroName(row.name).toLowerCase().includes(query));
    const ranking = table(["광역권", "초과율", "전월비", "추정 매수자", "추정 매도자"], ranked(visible, sortKey).map(row => {
      const button = element("button", "housing-table-link", metroName(row.name));
      button.type = "button";
      button.addEventListener("click", () => {
        metroSelect.value = row.name;
        metroSelect.dispatchEvent(new Event("change"));
        metroSelect.focus();
      });
      return [button, signed(row.gap), signed(row.change, "%p"), show(row.buyers), show(row.sellers)];
    }));
    ranking.classList.add("housing-metro-table");
    comparison.replaceChildren(ranking);
    source(comparison, "Redfin · 해당 월 발표표", current.source);
  }
  function showCharts() {
    const history = reports.flatMap(report => {
      const observation = balance.reports[report].metros[metroSelect.value];
      const day = offsetMonth(report + "-01", 0);
      return observation ? [[day, observation.gap]] : [];
    });
    renderCharts([
      [`${metroName(metroSelect.value)} · 매도자 초과율`, "%", {"매도자 초과율": history}, "Redfin", balance.source, "housing-metro-balance"],
      [`${metroName(heatSelect.value)} · 시장 강도`, "점", {"시장 강도": heat.series[heatSelect.value]}, "Data Provided by Zillow Group", heat.source, "housing-metro-heat"],
    ]);
  }
  showTable();
  showCharts();
  root.append(element("p", "housing-caption",
    "Redfin은 매도자 ÷ 매수자 기준입니다. +10% 초과는 매수자 우위, −10% 미만은 매도자 우위입니다. Zillow는 매물 반응과 거래 속도 등을 종합하며, 낮을수록 매수자에게 유리합니다."));
}

export function mount(root, view, docs, options) {
  root.classList.add("housing-regions");
  if (view === "prices") return mountPrices(root, docs.prices, options);
  if (view === "metros") mountMetros(root, docs, options);
  else mountStates(root, docs[view], view, options);
  return null;
}
