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

function priceTable(doc, tab, parentRatios) {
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
  const ratioOf = new Map((!disclosed && parentRatios?.rows || []).map((row) => [row.code, row]));
  if (ratioOf.size) sortable.splice(4, 0,
    ["simple", "단순 비율", (row) => ratioOf.get(row.code)?.simple],
    ["weighted", "지분 반영 비율", (row) => ratioOf.get(row.code)?.weighted]);
  if (disclosed) sortable.push(["krx_pbr", "KRX 공표 PBR", (row) => row.krx?.pbr]);
  const headers = new Map();
  let sort = sortable[1], ascending = true, page = 0;
  sortable.forEach((column) => {
    const [head, control] = tableHeader(table, column[1], { numerical: true, sort: true });
    headers.set(column[0], head);
    control.addEventListener("click", () => {
      const next = nextTableSort({ key: sort[0], dir: ascending ? 1 : -1 }, column[0],
        ["per", "pbr", "krx_pbr"].includes(column[0]) ? 1 : -1, { key: "pbr", dir: 1 });
      sort = sortable.find(([key]) => key === next.key);
      ascending = next.dir === 1;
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
    if (ratioOf.size) {
      const parent = ratioOf.get(row.code);
      cells.splice(4, 0, [fmtMultiple(parent?.simple), parent ? parent.subs[0].name + (parent.subs.length > 1 ? ` 외 ${parent.subs.length - 1}` : "") : "상장 자회사 없음"],
        [fmtMultiple(parent?.weighted), parent && `1년 평균 ${ratio.format(parent.weighted_1y_avg)}`]);
    }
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
  if (ratioOf.size) note.append(` 단순 비율은 지분 ${parentRatios.subsidiary_pct}% 이상 상장 자회사의 시총 합 ÷ 지주사 시총이고, 지분 반영 비율은 여기에 지분율을 곱한 값입니다(${parentRatios.updated} 기준, DART 정기보고서 지분율). 종목별 추이는 "모회사·자회사 시총" 탭에서 볼 수 있습니다.`);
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

function successionQuoteCells(tr, row, marketData, quoteByCode) {
  const price = quoteByCode.get(row.code);
  const quote = price?.quote;
  const latest = !price?.retained && quote?.date === marketData?.benchmarks[row.market]?.date;
  const per = quote?.eps != null && quote.eps <= 0 ? "N/M" : fmtMultiple(quote?.per);
  const values = [
    [quote ? number.format(quote.close) : "—", quote && !latest ? `${quote.date} · 이전 종가` : ""],
    [formatMarketCap(quote?.market_cap_krw)], [fmtMultiple(quote?.pbr)], [per],
  ];
  for (const [value, caption] of values) {
    const cell = tr.insertCell();
    cell.className = "cmt-number";
    cell.append(value);
    if (caption) cell.append(el("small", "", caption));
  }
}

function ageAt(birth, asOf) {
  if (!birth || !asOf) return null;
  const sameMonth = asOf.slice(5, 7) === birth.slice(5, 7);
  if (birth.length === 7 && sameMonth) return null;
  return Number(asOf.slice(0, 4)) - Number(birth.slice(0, 4)) -
    Number(asOf.slice(5, birth.length) < birth.slice(5));
}

function birthDetails(person, asOf) {
  if (!person.birth_date) return el("small", "cmt-birth", "생년월일 공시 미확인");
  const birth = person.birth_date;
  const exact = birth.length === 10;
  const date = el("small", "cmt-birth", exact ? "생년월일 " : "출생연월 ");
  const source = external(birth, person.birth_source);
  source.setAttribute("aria-label", `${person.name} ${exact ? "생년월일" : "출생연월"} ${birth} 공시 원문`);
  date.append(source);
  const age = ageAt(birth, asOf);
  if (age != null) {
    date.append(el("span", "cmt-watch-age", ` · 만 ${age}세`));
  }
  return date;
}

function governanceWatchCard(watch, marketData, quoteByCode) {
  const card = el("section", "card cmt-card cmt-succession cmt-governance-watch");
  card.id = "capital-market-governance-watch";
  const scope = el("p", "cmt-muted cmt-source",
    `공개 자료 검토 ${watch.updated}${marketData ? ` · 정규장 종가 ${marketData.updated}` : " · 시세를 불러오지 못했습니다."}`);
  const controls = el("div", "cmt-tools");
  const query = el("input");
  query.type = "search";
  query.placeholder = "종목명·코드·인물 검색";
  query.setAttribute("aria-label", "승계 관찰 기업 검색");
  const ageFilter = select("기존 경영진 만 나이", [["", "전체 연령"], ["70", "만 70세 이상"],
    ["75", "만 75세 이상"], ["80", "만 80세 이상"]]);
  const ageSort = select("경영진 나이 정렬", [["desc", "나이 내림차순"], ["asc", "나이 오름차순"]]);
  const count = el("span", "cmt-muted");
  count.setAttribute("aria-live", "polite");
  controls.append(query, ageFilter, ageSort, count);
  const rows = watch.rows.map((row) => ({
    row,
    age: Math.max(-1, ...row.owners.map((person) => ageAt(person.birth_date, watch.updated) ?? -1)),
    search: [row.name, row.code, ...row.owners.map((person) => person.name),
      ...row.successors.map((person) => person.name)].join(" ").replace(/\s/g, "").toLowerCase(),
  }));
  const scroller = el("div", "cmt-scroll");
  scroller.tabIndex = 0;
  scroller.setAttribute("role", "region");
  scroller.setAttribute("aria-label", "경영권 승계 관찰 기업 비교표 가로 스크롤 가능");
  const table = el("table", "cmt-table");
  table.createTHead().insertRow();
  for (const title of ["종목", "기존 경영진·지분", "차세대 보직·지분", "지분 이전·관찰 사항"]) tableHeader(table, title);
  for (const title of ["종가 (원)", "시가총액", "PBR", "PER"]) tableHeader(table, title, { numerical: true });
  const body = table.createTBody();
  scroller.append(table);
  function appendRow(row) {
    const tr = body.insertRow();
    const stock = el("th");
    stock.scope = "row";
    stock.append(external(row.name, quoteUrl(row.code)), el("small", "", `${row.market} · ${row.code}`),
      el("small", "", `지분 공시 ${row.stake_filed}`));
    tr.append(stock);
    for (const people of [row.owners, row.successors]) {
      const cell = tr.insertCell();
      const entries = el("ul", "cmt-watch-people");
      for (const person of people) {
        const item = el("li");
        const stake = person.stake_pct == null ? "직접 지분 미확인" : `${ratio.format(person.stake_pct)}%`;
        item.append(el("div", "", `${person.name} · ${stake}`), birthDetails(person, watch.updated), el("small", "", person.role));
        entries.append(item);
      }
      cell.append(entries);
    }
    const disclosure = tr.insertCell();
    disclosure.className = "cmt-succession-disclosure";
    disclosure.append(el("div", "cmt-watch-stage", row.stage), el("div", "", row.detail),
      el("small", "", row.follow_up), sources(row.sources));
    successionQuoteCells(tr, row, marketData, quoteByCode);
  }
  function render() {
    const term = query.value.replace(/\s/g, "").toLowerCase();
    const found = rows.filter(({ age, search }) => (!ageFilter.value || age >= Number(ageFilter.value)) && search.includes(term));
    const direction = ageSort.value === "asc" ? 1 : -1;
    found.sort((a, b) => {
      // Keep undisclosed ages at the end in both directions.
      if (a.age !== b.age && (a.age === -1 || b.age === -1)) return b.age - a.age;
      return direction * (a.age - b.age) || a.row.name.localeCompare(b.row.name, "ko");
    });
    body.replaceChildren();
    for (const { row } of found) appendRow(row);
    count.textContent = `${found.length}개 기업`;
    if (!found.length) {
      const empty = body.insertRow().insertCell();
      empty.colSpan = table.tHead.rows[0].cells.length;
      empty.textContent = "조건에 해당하는 관찰 기업이 없습니다.";
    }
  }
  query.addEventListener("input", render);
  ageFilter.addEventListener("change", render);
  ageSort.addEventListener("change", render);
  render();
  const method = el("details", "cmt-succession-method");
  const criteria = el("ol");
  for (const item of watch.method) criteria.append(el("li", "", item));
  method.append(el("summary", "", "관찰 기업 선정 기준"), criteria);
  card.append(el("h3", "cmt-watch-heading", "경영권 승계 관찰"), el("p", "cmt-muted", watch.scope), scope, controls, scroller, method);
  return card;
}

function successionCard(doc, marketData) {
  const statuses = {
    pending: ["상속 미확정", "최신 확인 공시에서 지분 귀속 또는 명의개서가 미확정"],
    planned: ["증여 예정", "지분 증여 계획을 공시하고 이행 확인 전"],
    inherited: ["상속 반영", "상속·유증에 따른 지분 변동 확인"],
    gift: ["증여 반영", "증여에 따른 지분 변동 확인"],
  };
  const card = el("div", "card cmt-card cmt-succession");
  const quoteByCode = new Map((marketData?.rows ?? []).map((row) => [row.code, row]));
  const order = Object.keys(statuses);
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date());
  const rows = [...doc.rows].sort((a, b) =>
    order.indexOf(a.status) - order.indexOf(b.status) ||
    b.filed.localeCompare(a.filed) || a.code.localeCompare(b.code));
  const countBy = (...keys) => rows.filter((row) => keys.includes(row.status)).length;
  const summary = el("dl", "cmt-metrics");
  summary.append(
    metric("검토 사례", `${rows.length}건`, `공시 검토 ${doc.updated}`),
    metric("공시 후속 확인", `${countBy("pending", "planned")}건`, "상속 미확정 · 증여 예정"),
    metric("상속 반영", `${countBy("inherited")}건`, "명의개서 또는 보유 지분 변동 공시"),
    metric("증여 반영", `${countBy("gift")}건`, "보유 지분 변동 공시")
  );
  const scope = el("p", "cmt-muted cmt-source", doc.scope);
  scope.append(marketData ? ` 정규장 종가 ${marketData.updated}` : " 시세를 불러오지 못했습니다.");
  const controls = el("div", "cmt-tools");
  const query = el("input");
  query.type = "search";
  query.placeholder = "종목명·코드 검색";
  query.setAttribute("aria-label", "종목명 또는 코드 검색");
  const status = select("승계 상태", [["", "전체 상태"], ...Object.entries(statuses).map(([id, [label]]) => [id, label])]);
  const count = el("span", "cmt-muted");
  count.setAttribute("aria-live", "polite");
  controls.append(query, status, count);

  const wrapper = el("div", "cmt-scroll");
  wrapper.tabIndex = 0;
  wrapper.setAttribute("role", "region");
  wrapper.setAttribute("aria-label", "상속·승계 공시 비교표 가로 스크롤 가능");
  const table = el("table", "cmt-table");
  table.createTHead().insertRow();
  for (const title of ["종목", "공시 상태", "예정·변동일", "관련 주식·지분", "확인 내용 · 원문"]) tableHeader(table, title);
  for (const title of ["종가 (원)", "시가총액", "PBR", "PER"]) tableHeader(table, title, { numerical: true });
  const body = table.createTBody();
  wrapper.append(table);

  function render() {
    const term = query.value.trim().replace(/\s/g, "").toLowerCase();
    const filtered = rows.filter((row) => (!status.value || row.status === status.value) &&
      `${row.name}${row.code}`.replace(/\s/g, "").toLowerCase().includes(term));
    count.textContent = `${filtered.length}건`;
    body.replaceChildren();
    for (const row of filtered) {
      const tr = body.insertRow();
      const stock = el("th");
      stock.scope = "row";
      stock.append(external(row.name, quoteUrl(row.code)), el("small", "", `${row.market} · ${row.code}`));
      tr.append(stock);

      const overdue = row.status === "planned" && row.schedule_end < today;
      const badge = el("span", "cmt-status", overdue ? "이행 확인 필요" : statuses[row.status][0]);
      badge.title = statuses[row.status][1];
      badge.dataset.status = row.status;
      tr.insertCell().append(badge);
      const dates = tr.insertCell();
      dates.className = "cmt-succession-dates";
      dates.append(row.schedule_start ?? row.event_date ?? "미확정");
      if (row.schedule_end && row.schedule_end !== row.schedule_start) dates.append(el("small", "", `~ ${row.schedule_end}`));
      dates.append(el("small", "", `공시 ${row.filed}`));

      const stake = tr.insertCell();
      stake.className = "cmt-succession-stake";
      stake.append(row.shares == null ? "—" : `${number.format(row.shares)}주`,
        el("small", "", [row.stake_pct == null ? null : `${ratio.format(row.stake_pct)}%`, row.stake_basis].filter(Boolean).join(" · ")));
      const disclosure = tr.insertCell();
      disclosure.className = "cmt-succession-disclosure";
      disclosure.append(el("div", "", row.detail), el("small", "", row.follow_up));
      if (row.inheritance_participants) {
        const participants = el("ul", "cmt-inheritance-people");
        for (const person of row.inheritance_participants) {
          const item = el("li");
          item.append(el("span", "", `${person.name} · ${person.role}`), birthDetails(person));
          participants.append(item);
        }
        disclosure.append(participants);
      }
      disclosure.append(sources(row.sources));

      successionQuoteCells(tr, row, marketData, quoteByCode);
    }
    if (!filtered.length) {
      const empty = body.insertRow().insertCell();
      empty.colSpan = table.tHead.rows[0].cells.length;
      empty.textContent = "이 조건에 해당하는 확인 사례가 없습니다.";
    }
  }
  query.addEventListener("input", render);
  status.addEventListener("change", render);
  render();

  const method = el("details", "cmt-succession-method");
  const steps = el("ol");
  for (const step of doc.method) steps.append(el("li", "", step));
  const researchLinks = sources(doc.research_sources);
  const giftMonitor = el("a", "", "증여·수증 공시 모니터");
  giftMonitor.href = "#/gifts";
  researchLinks.append(giftMonitor);
  method.append(el("summary", "", "상속·승계 공시 조사 기준"), steps, researchLinks);
  const note = el("p", "cmt-muted cmt-note", "공시 지분율은 각 공시의 산정 기준을 따릅니다. 시가총액은 해당 종목의 종가와 상장주식수로 계산하고, PBR·PER은 BPS·실적 EPS 기준입니다. EPS가 0 이하면 PER을 N/M으로 표시합니다.");
  card.append(el("h3", "cmt-watch-heading", "상속·증여 공시"), summary, scope, controls, wrapper, note, method);
  const content = document.createDocumentFragment();
  if (doc.governance_watch) content.append(governanceWatchCard(doc.governance_watch, marketData, quoteByCode));
  content.append(card);
  return content;
}

export function renderCapitalMarket(doc, tab, marketData, parentRatios) {
  if (!doc) return el("div", "card cmt-card", "표시할 데이터가 아직 없습니다.");
  if (doc.id === "succession") return successionCard(doc, marketData);
  return doc.id === "policy" ? policyCard(doc) : priceTable(doc, tab, parentRatios);
}
