const number = (value, digits = 0) => new Intl.NumberFormat("ko-KR", { maximumFractionDigits: digits }).format(value);
const percent = (value) => value > 0 && value < 0.01 ? "<0.01%" : `${number(value, 2)}%`;

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text != null) element.textContent = text;
  return element;
}

function link(text, href) {
  const a = node("a", "", text);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function source(doc, detail) {
  const line = node("p", "btc-note", detail);
  line.append(" · ", link(doc.source, doc.source_url));
  return line;
}

function metric(label, value, detail) {
  const item = node("div", "btc-metric");
  const description = node("dd");
  description.append(node("div", "btc-metric-value", value), node("p", "btc-note", detail));
  item.append(node("dt", "", label), description);
  return item;
}

function renderSupply(doc) {
  const card = node("div", "card btc-onchain");
  const header = node("div", "btc-supply-head");
  const main = node("div");
  main.append(node("p", "btc-note", "누적 발행량"), node("p", "btc-supply-value", `${number(doc.supply_btc)} BTC`));
  const cap = node("div");
  cap.append(node("p", "btc-note", `발행 한도 ${number(doc.cap_btc)} BTC`),
             node("p", "btc-supply-ratio", percent(doc.issued_pct)));
  header.append(main, cap);
  const progress = node("progress", "btc-progress");
  progress.max = 100;
  progress.value = doc.issued_pct;
  progress.setAttribute("aria-label", "발행 한도 대비 누적 발행률");
  const items = node("dl", "btc-metrics");
  items.append(
    metric("남은 채굴 가능량", `${number(doc.remaining_subsidy_btc)} BTC`, `블록 ${number(doc.tip_height)} 이후의 예정 발행량`),
    metric("최근 7일 일평균 순발행", `${number(doc.recent_btc_per_day, 1)} BTC/일`, `프로토콜 목표 속도 ${number(doc.target_btc_per_day, 2)} BTC/일`),
    metric("최근 7일 평균 블록 간격", `${number(doc.recent_block_minutes, 1)}분`, `평균 해시레이트 ${number(doc.recent_hashrate_ehs, 2)} EH/s`),
    metric("다음 반감기", doc.halving_date, `블록 ${number(doc.halving_height)} · ${number(doc.subsidy_btc, 8)} → ${number(doc.next_subsidy_btc, 8)} BTC/블록`),
  );
  const foot = source(doc, `일별 발행·채굴 통계 ${doc.updated} UTC`);
  foot.append(" · ", link(`최신 블록 ${number(doc.tip_height)}`, doc.tip_url),
              " · 반감기 날짜는 목표 블록 간격 10분 기준 추정");
  const jumps = node("div", "btc-jumps");
  for (const [label, id] of [["주소 잔액 분포", "btc-balance-distribution"], ["상위 100개 주소", "btc-whale-addresses"]]) {
    const button = node("button", "", label);
    button.type = "button";
    button.addEventListener("click", () => {
      const target = document.getElementById(id);
      target?.scrollIntoView({ block: "start" });
      target?.nextElementSibling?.querySelector(".btc-scroll")?.focus({ preventScroll: true });
    });
    jumps.append(button);
  }
  const patoshi = node("a", "", "사토시 추정 주소");
  patoshi.href = "#/bitcoin/patoshi";
  jumps.append(patoshi);
  card.append(header, progress, items, foot, jumps);
  return card;
}

function table(title, columns, rows, className) {
  const wrapper = node("div", `btc-scroll ${className || ""}`);
  wrapper.tabIndex = 0;
  wrapper.setAttribute("role", "region");
  wrapper.setAttribute("aria-label", title);
  const table = node("table", "btc-table");
  const head = table.createTHead().insertRow();
  for (const title of columns) {
    const th = node("th", "", title);
    th.scope = "col";
    head.append(th);
  }
  appendRows(table.createTBody(), rows);
  wrapper.append(table);
  return wrapper;
}

function appendRows(body, rows) {
  for (const cells of rows) {
    const tr = body.insertRow();
    for (const cell of cells) tr.insertCell().append(cell);
  }
}

function pagedTable(title, columns, rows, toCells, className, size) {
  const wrap = table(title, columns, [], className);
  const body = wrap.querySelector("tbody");
  const controls = node("div", "btc-pager");
  const status = node("span", "btc-note");
  status.setAttribute("role", "status");
  const previous = node("button", "", "이전");
  const next = node("button", "", "다음");
  previous.type = next.type = "button";
  let page = 0;
  function render() {
    const start = page * size;
    const end = Math.min(start + size, rows.length);
    body.replaceChildren();
    appendRows(body, rows.slice(start, end).map(toCells));
    if (rows.length === 0) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = columns.length;
      cell.textContent = "검색 결과가 없습니다.";
    }
    previous.disabled = page === 0;
    next.disabled = end >= rows.length;
    status.textContent = rows.length ? `${number(start + 1)}–${number(end)} / ${number(rows.length)}개` : "0개";
  }
  previous.addEventListener("click", () => { page -= 1; render(); });
  next.addEventListener("click", () => { page += 1; render(); });
  controls.append(status, previous, next);
  const element = node("div");
  element.append(wrap, controls);
  render();
  return { element, setRows(filtered) { rows = filtered; page = 0; render(); } };
}

function share(value, kind) {
  const bar = node("span", `btc-share ${kind}`);
  const fill = node("span", "btc-share-fill");
  fill.style.width = `${Math.min(100, Math.max(0, value))}%`;
  fill.setAttribute("aria-hidden", "true");
  bar.append(fill, node("span", "", percent(value)));
  return bar;
}

function renderDistribution(doc) {
  const card = node("div", "card btc-onchain");
  const whales = doc.rows.filter(row => row.lower >= 100);
  const count = whales.reduce((total, row) => total + row.addresses, 0);
  const balance = whales.reduce((total, row) => total + row.btc, 0);
  const summary = node("p", "btc-distribution-summary",
    `잔액이 100 BTC 이상인 주소 ${number(count)}개(${percent(count / doc.total_addresses * 100)})에 집계 잔액의 ${percent(balance / doc.total_btc * 100)}가 있습니다.`);
  const rows = doc.rows.map(row => [
    row.lower === 0 ? `${number(row.upper, 8)} 미만` : `${number(row.lower, 8)} ~ ${number(row.upper, 8)} 미만`,
    number(row.addresses),
    share(row.addresses / doc.total_addresses * 100, "btc-share-addresses"),
    number(row.btc),
    share(row.btc / doc.total_btc * 100, "btc-share-balance"),
  ]);
  card.append(summary,
    table("잔액 구간별 주소 수와 보유량", ["잔액 구간 (BTC)", "주소 수", "주소 비중", "보유량 (BTC)", "BTC 비중"], rows),
    source(doc, `${doc.updated} 스냅샷 · 블록 ${number(doc.height)} · 잔액이 있는 주소 ${number(doc.total_addresses)}개`));
  return card;
}

function renderWhales(doc) {
  const card = node("div", "card btc-onchain");
  const toCells = (row) => {
    const address = link(row.address, `https://mempool.space/address/${encodeURIComponent(row.address)}`);
    address.className = "btc-address";
    return [number(row.rank), address, row.label || "미확인", number(row.btc)];
  };
  card.append(
    node("p", "btc-note", "한 사람이 여러 주소를 쓸 수 있고, 거래소·수탁사의 한 주소에 여러 고객의 BTC가 모일 수 있습니다. 공개 분류에는 출처의 추정이 포함됩니다."),
    pagedTable("BTC 잔액 상위 주소", ["순위", "공개 주소", "출처 분류", "잔액 (BTC)"], doc.rows, toCells, "btc-whales", 20).element,
    source(doc, `${doc.updated} 스냅샷 · 상위 ${doc.rows.length}개 · 주소를 누르면 블록 탐색기에서 최신 잔액을 확인할 수 있습니다.`),
  );
  return card;
}

function downloadPatoshi(doc) {
  const lines = ["block,display_address,coinbase_btc,remaining_original_btc,spending_txid"];
  for (const [height, address, reward, remaining] of doc.rows) {
    lines.push(`${height},${address},${reward / 1e8},${remaining / 1e8},${doc.spends[height]?.txid || ""}`);
  }
  const url = URL.createObjectURL(new Blob([lines.join("\r\n")], {type: "text/csv;charset=utf-8"}));
  const a = node("a");
  a.href = url;
  a.download = `patoshi-addresses-${doc.updated}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderPatoshi(doc) {
  const btc = sats => number(sats / 1e8, 8);
  const card = node("div", "card btc-onchain");
  const summary = node("dl", "btc-metrics btc-patoshi-summary");
  summary.append(
    metric("미사용 채굴 보상", `${btc(doc.remaining_sats)} BTC`, `신규 발행분만 ${btc(doc.subsidy_remaining_sats)} BTC`),
    metric("최초 채굴 보상", `${btc(doc.original_sats)} BTC`, "당시 거래 수수료 포함"),
    metric("파토시 후보 주소", `${number(doc.rows.length)}개`, `미사용 ${number(doc.rows.length - doc.spent_count)}개 · 사용 ${number(doc.spent_count)}개`),
  );
  const explanation = node("p", "btc-note", "초기 블록의 채굴 패턴으로 추정한 후보입니다. ‘남은 원본 보상’은 후보 블록에서 받은 첫 보상 중 미사용 금액이며, 이후 입금과 이동된 코인은 집계에서 제외합니다. 표의 주소는 초기 공개키에서 파생한 표시용 주소입니다.");
  const toolbar = node("div", "btc-patoshi-toolbar");
  const search = node("input");
  search.type = "search";
  search.setAttribute("aria-label", "블록 높이 또는 공개 주소 검색");
  search.placeholder = "블록 번호 또는 주소 검색";
  const status = node("select");
  status.setAttribute("aria-label", "보상 사용 상태");
  for (const [value, label] of [["all", "전체"], ["unspent", "미사용"], ["spent", "사용"]]) {
    const option = node("option", "", label);
    option.value = value;
    status.append(option);
  }
  const download = node("button", "", "전체 주소 CSV");
  download.type = "button";
  download.addEventListener("click", () => downloadPatoshi(doc));
  toolbar.append(search, status, download);
  const page = pagedTable("파토시 후보 주소별 원본 채굴 보상",
    ["블록", "공개 주소", "원본 보상 (BTC)", "남은 원본 보상 (BTC)", "사용 상태"], doc.rows,
    ([height, address, reward, remaining]) => [
      link(number(height), `https://mempool.space/block/${height}`), node("span", "btc-address-code", address), btc(reward), btc(remaining),
      remaining ? "미사용" : link("사용 · 거래 보기", `https://mempool.space/tx/${doc.spends[height].txid}`),
    ], "btc-patoshi-table", 25);
  function filter() {
    const term = search.value.trim().toLowerCase().replace(/^(\d[\d,]*)$/, (_, digits) => digits.replaceAll(",", ""));
    page.setRows(doc.rows.filter(([height, address, , remaining]) =>
      (status.value === "all" || (status.value === "unspent" ? remaining > 0 : remaining === 0))
      && (!term || (/^\d+$/.test(term) ? String(height) === term : address.toLowerCase().includes(term)))));
  }
  search.addEventListener("input", filter);
  status.addEventListener("change", filter);
  const provenance = source(doc, `사용 여부 확인 ${doc.checked_from} ~ ${doc.checked_through} UTC`);
  provenance.append(" · ", link("후보 공개키 목록", doc.key_source_url));
  const history = node("p", "btc-note", "직접 연관된 기록 ");
  history.append(link("제네시스 블록", "https://mempool.space/block/0"),
    "의 최초 50 BTC는 사용 불가. ",
    link("9번 블록의 첫 사용", `https://mempool.space/tx/${doc.spends[9].txid}`),
    ` 이후 같은 P2PK 스크립트의 별도 잔액은 ${btc(doc.spends[9].same_script_sats)} BTC입니다.`);
  card.append(summary, explanation, toolbar, page.element, provenance, history);
  return card;
}

export function renderBitcoinOnchain(doc) {
  if (doc?.id === "onchain_summary") return renderSupply(doc);
  if (doc?.id === "address_distribution") return renderDistribution(doc);
  if (doc?.id === "whale_addresses") return renderWhales(doc);
  if (doc?.id === "patoshi_addresses") return renderPatoshi(doc);
  return node("p", "page-loading", "온체인 데이터를 불러오지 못했습니다.");
}
