const number = new Intl.NumberFormat("ko-KR");
const ratio = new Intl.NumberFormat("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signed = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
const fmtMultiple = (value) => value == null ? "—" : `${ratio.format(value)}배`;
const fmtPct = (value) => value == null ? "—" : `${signed.format(value)}%`;
const holdingNames = { nonfinancial: "비금융 지주", financial: "금융지주" };
const quoteUrl = (code) => `https://finance.naver.com/item/main.naver?code=${encodeURIComponent(code)}`;
const PAGE_SIZE = 20;

function el(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text != null) element.textContent = text;
  return element;
}

function external(text, href) {
  const link = el("a", "", text);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function button(label) {
  const control = el("button", "", label);
  control.type = "button";
  return control;
}

function trend(value) {
  return el("span", value > 0 ? "cmt-up" : value < 0 ? "cmt-down" : "", fmtPct(value));
}

function formatMarketCap(value) {
  if (value == null) return "—";
  return value >= 1e12 ? `${ratio.format(value / 1e12)}조원` : `${number.format(Math.round(value / 1e8))}억원`;
}

function select(label, options) {
  const control = el("select");
  control.setAttribute("aria-label", label);
  for (const [value, text] of options) {
    const option = el("option", "", text);
    option.value = value;
    control.append(option);
  }
  return control;
}

function metric(label, value, detail) {
  const item = el("div");
  const amount = el("dd", "cmt-metric-value");
  amount.append(value);
  item.append(el("dt", "", label), amount, el("dd", "cmt-muted", detail));
  return item;
}

function tableHeader(table, title, { numerical = false, sort = false } = {}) {
  const th = el("th", numerical ? "cmt-number" : "");
  th.scope = "col";
  const content = sort ? button(title) : title;
  th.append(content);
  table.tHead.rows[0].append(th);
  return [th, content];
}

function priceTable(doc, tab) {
  const disclosed = tab === "low_pbr";
  const title = disclosed ? "KRX 저PBR 공표기업" : "관심 지주사";
  const cohort = doc.rows.filter((row) => disclosed ? row.krx : row.holding);
  const card = el("div", `card cmt-card cmt-market cmt-${tab}`);
  const latest = (row) => row.quote && !row.retained && row.quote.date === doc.benchmarks[row.market]?.date;
  const below = (row, limit) => latest(row) && row.quote.pbr != null && row.quote.pbr < limit;
  const summary = el("dl", "cmt-metrics");
  const countBy = (key, value) => cohort.filter((row) => row[key] === value).length;
  const breakdown = disclosed ? `코스피 ${countBy("market", "KOSPI")}개 · 코스닥 ${countBy("market", "KOSDAQ")}개`
    : `비금융 ${countBy("holding", "nonfinancial")}개 · 금융 ${countBy("holding", "financial")}개`;
  summary.append(metric(title, `${number.format(cohort.length)}개`, breakdown),
    metric("최신 PBR 0.8배 미만", `${cohort.filter((row) => below(row, 0.8)).length}개`, "표의 최신 종가 기준"),
    ...Object.entries(doc.benchmarks).map(([index, quote]) =>
      metric(`${index} · 출범 이후`, trend(quote.event_pct), `${quote.date} 종가 ${ratio.format(quote.close)}`)));

  const source = el("p", "cmt-muted cmt-source", `정규장 종가 ${doc.updated}`);
  if (disclosed) {
    source.append(` · KRX 공표일 ${doc.official.published} · `, external("KRX 원문", doc.source_url));
    if (doc.official.retained) source.append(" · 마지막 확인 명단 사용 중");
  }

  const tools = el("div", "cmt-tools");
  const query = el("input");
  query.type = "search";
  query.setAttribute("aria-label", "종목명 또는 코드 검색");
  query.placeholder = "종목명·코드 검색";
  const sectors = [...new Set(cohort.map((row) => row.krx?.sector).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ko"));
  const group = disclosed ? select("업종", [["", "전체 업종"], ...sectors.map(sector => [sector, sector])])
    : select("지주사 구분", [["", "지주사 전체"], ["nonfinancial", "비금융 지주"], ["financial", "금융지주"], ["krx", "KRX 공표 지주사"]]);
  const market = select("시장", [["", "전체 시장"], ["KOSPI", "코스피"], ["KOSDAQ", "코스닥"]]);
  const pbr = select("최신 PBR", [["", "PBR 전체"], ["0.5", "0.5배 미만"], ["0.8", "0.8배 미만"], ["1", "1.0배 미만"]]);
  tools.append(query, group, market, pbr);

  const wrapper = el("div", "cmt-scroll");
  wrapper.tabIndex = 0;
  wrapper.setAttribute("role", "region");
  wrapper.setAttribute("aria-label", `${title} 비교표, 가로 스크롤 가능`);
  const table = el("table", "cmt-table");
  table.createTHead().insertRow();
  tableHeader(table, "종목");
  const sortable = [
    ["close", "종가 (원)", (row) => row.quote?.close],
    ["pbr", "최신 PBR", (row) => row.quote?.pbr],
    ["per", "PER", (row) => row.quote?.per],
    ["market_cap", "시가총액", (row) => row.quote?.market_cap_krw],
    ["day_pct", "일간", (row) => row.quote?.day_pct],
    ["month_pct", "20거래일", (row) => row.quote?.month_pct],
    ["event_pct", "출범 이후", (row) => row.quote?.event_pct],
  ];
  if (disclosed) sortable.push(["krx_pbr", "KRX 공표 PBR", (row) => row.krx?.pbr]);
  const headers = new Map();
  let sort = sortable[1], ascending = true, page = 0;
  sortable.forEach((column) => {
    const [head, control] = tableHeader(table, column[1], { numerical: true, sort: true });
    headers.set(column[0], head);
    control.addEventListener("click", () => {
      ascending = sort === column ? !ascending : ["per", "pbr", "krx_pbr"].includes(column[0]);
      sort = column;
      reset();
    });
  });
  tableHeader(table, disclosed ? "시장·업종" : "시장·분류");
  const body = table.createTBody();
  wrapper.append(table);

  const pagination = el("div", "cmt-pagination");
  const prev = button("이전"), next = button("다음"), count = el("span", "cmt-muted");
  count.setAttribute("aria-live", "polite");
  prev.addEventListener("click", () => { page--; render(); });
  next.addEventListener("click", () => { page++; render(); });
  pagination.append(count, prev, next);

  function renderRow(row) {
    const tr = body.insertRow();
    const stock = el("th");
    stock.scope = "row";
    stock.append(row.quote ? external(row.name, quoteUrl(row.code)) : el("span", "", row.name), el("small", "", row.code));
    tr.append(stock);
    const quote = row.quote;
    const per = quote?.eps != null && quote.eps <= 0 ? "N/M" : fmtMultiple(quote?.per);
    const cells = [
      [quote ? number.format(quote.close) : "—", quote ? `${quote.date}${latest(row) ? "" : " · 이전 종가"}` : "시세 미확보"],
      [fmtMultiple(quote?.pbr), quote?.bps_month && quote.bps > 0 ? `BPS ${quote.bps_month}` : ""],
      [per, quote?.eps != null && quote.eps_month ? `EPS ${quote.eps_month}` : ""],
      [formatMarketCap(quote?.market_cap_krw)],
      [trend(quote?.day_pct)], [trend(quote?.month_pct)], [trend(quote?.event_pct)],
    ];
    if (disclosed) cells.push([fmtMultiple(row.krx.pbr), row.krx.basis]);
    for (const [value, caption] of cells) {
      const td = tr.insertCell();
      td.className = "cmt-number";
      td.append(value);
      if (caption) td.append(el("small", "", caption));
    }
    const group = tr.insertCell();
    const holding = holdingNames[row.holding];
    group.append([row.market, disclosed ? row.krx.sector : holding].filter(Boolean).join(" · ") || "—");
    const label = disclosed ? holding : row.krx && "KRX 공표";
    if (label) group.append(el("small", "", label));
  }

  function render() {
    const term = query.value.trim().replace(/\s/g, "").toLowerCase();
    const selection = group.value;
    const rows = cohort.filter((row) => {
      const matchGroup = !selection || (disclosed ? row.krx.sector === selection
        : selection === "krx" ? row.krx : row.holding === selection);
      const matchTerm = !term || `${row.name}${row.code}`.replace(/\s/g, "").toLowerCase().includes(term);
      return matchGroup && matchTerm && (!market.value || row.market === market.value) && (!pbr.value || below(row, Number(pbr.value)));
    });
    const value = sort[2];
    rows.sort((a, b) => {
      const x = value(a), y = value(b);
      if (x == null || y == null) return Number(x == null) - Number(y == null) || a.code.localeCompare(b.code);
      return (ascending ? x - y : y - x) || a.code.localeCompare(b.code);
    });
    for (const [key, head] of headers) {
      if (key === sort[0]) head.setAttribute("aria-sort", ascending ? "ascending" : "descending");
      else head.removeAttribute("aria-sort");
    }
    const offset = page * PAGE_SIZE;
    body.replaceChildren();
    rows.slice(offset, offset + PAGE_SIZE).forEach(renderRow);
    if (!rows.length) {
      const empty = body.insertRow().insertCell();
      empty.colSpan = table.tHead.rows[0].cells.length;
      empty.textContent = "조건에 맞는 종목이 없습니다.";
    }
    count.textContent = rows.length ? `${offset + 1}–${Math.min(offset + PAGE_SIZE, rows.length)} / ${rows.length}개` : "0개";
    prev.disabled = page === 0;
    next.disabled = offset + PAGE_SIZE >= rows.length;
  }

  function reset() { page = 0; render(); }
  query.addEventListener("input", reset);
  for (const control of [group, market, pbr]) control.addEventListener("change", reset);
  render();

  const note = el("p", "cmt-muted cmt-note", `시가총액은 종가 × 해당 종목 상장주식수입니다. PER은 종가 ÷ 실적 EPS, PBR은 종가 ÷ BPS입니다. 시세·상장주식수·EPS·BPS는 네이버페이 증권 기준이며, PER은 EPS가 0 이하일 때 N/M, 미확인일 때 —로 표시합니다. 출범 이후 수익률은 ${doc.event_base} 종가 대비이며 배당은 포함하지 않습니다. PBR 필터는 기준일 종가가 확인된 종목에 적용합니다.`);
  if (!disclosed) note.append(" 관심 지주사는 대시보드에서 선정했습니다.");
  card.append(summary, source, tools, wrapper, pagination, note);
  return card;
}

function sources(items) {
  const links = el("div", "cmt-links");
  for (const item of items) links.append(external(item.name, item.url));
  return links;
}

function policyCard(doc) {
  const card = el("div", "card cmt-card cmt-policy");
  const current = el("div", "cmt-rules");
  for (const rule of doc.low_pbr_rules) {
    const panel = el("div");
    panel.append(el("h3", "", rule.title), el("span", "cmt-status", rule.status),
      el("p", "", rule.detail), sources(rule.sources));
    current.append(panel);
  }
  const list = el("ol", "cmt-events");
  for (const event of [...doc.events].reverse()) {
    const item = el("li");
    const date = el("time", "", event.date);
    date.dateTime = event.date;
    const content = el("div", "cmt-event-content");
    const header = el("div", "cmt-event-head");
    header.append(el("h3", "", event.title), el("span", "cmt-status", `${event.category} · ${event.status}`));
    content.append(header, el("p", "", event.detail), sources(event.sources));
    item.append(date, content);
    list.append(item);
  }
  card.append(el("p", "cmt-muted", `정책·입법 자료 확인 ${doc.updated}`), current, list);
  return card;
}

export function renderCapitalMarket(doc, tab) {
  if (!doc) return el("div", "card cmt-card", "표시할 데이터가 아직 없습니다.");
  return doc.id === "policy" ? policyCard(doc) : priceTable(doc, tab);
}
