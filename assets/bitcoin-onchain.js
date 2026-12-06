const number = (value, digits = 0) => new Intl.NumberFormat("ko-KR", { maximumFractionDigits: digits }).format(value);
const percent = (value) => value > 0 && value < 0.01 ? "<0.01%" : `${number(value, 2)}%`;
const EARLY_BLOCK_SUBSIDY_SATS = 50 * 1e8;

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
  patoshi.href = "#/bitcoin/onchain/patoshi";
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
  const lines = ["block,display_address,coinbase_btc,remaining_original_btc,spending_txid,original_spend_date_utc"];
  for (const [height, address, reward, remaining] of doc.rows) {
    const spend = doc.spends[height];
    lines.push(`${height},${address},${reward / 1e8},${remaining / 1e8},${spend?.txid || ""},${spend?.date || ""}`);
  }
  const url = URL.createObjectURL(new Blob([lines.join("\r\n")], {type: "text/csv;charset=utf-8"}));
  const a = node("a");
  a.href = url;
  a.download = `patoshi-addresses-${doc.updated}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function patoshiNote(title, paragraphs, sources, expanded = false) {
  const detail = node("details", "btc-patoshi-method");
  detail.open = expanded;
  detail.append(node("summary", "", title));
  for (const text of paragraphs) detail.append(node("p", "btc-note", text));
  const links = node("p", "btc-note");
  sources.forEach(([label, url], index) => {
    if (index) links.append(" · ");
    links.append(link(label, url));
  });
  detail.append(links);
  return detail;
}

function renderPatoshiMethod(doc) {
  const methods = node("div", "btc-patoshi-methods");
  const dateRange = Object.values(doc.spends).map(spend => spend.date).filter(Boolean).sort();
  const span = dateRange.length === doc.spent_count && dateRange.length
    ? ` 이 목록에서 확인된 사용일은 ${dateRange[0]}부터 ${dateRange.at(-1)}까지입니다.`
    : "";
  const feeCount = doc.rows.filter(row => row[2] > EARLY_BLOCK_SUBSIDY_SATS).length;
  methods.append(
    patoshiNote("왜 사토시 후보로 분류했나요?", [
      "세르히오 레르네르는 초기 블록의 보상 거래에 남은 채굴 카운터(ExtraNonce)를 블록 번호 순으로 그렸을 때, 비슷한 기울기의 구간들이 이어지는 것을 발견했습니다. 블록 헤더의 nonce도 특정 범위에 몰렸습니다. 이 두 흔적으로 동일한 초기 채굴 시스템이 만든 것으로 보이는 블록들을 묶어 ‘파토시’라고 불렀습니다.",
      "후보 중 9번 블록은 핼 피니에게 보낸 거래와, 5,326번 블록은 마이크 헌과 주고받은 거래와 연결됩니다. 전체 목록의 사토시 귀속은 파토시 패턴에 근거한 추정이며, 분류 방법에 따라 후보 목록과 합계가 달라집니다.",
    ], [
      ["레르네르의 파토시 분석", "https://bitslog.com/2019/04/16/the-return-of-the-deniers-and-the-revenge-of-patoshi/"],
      ["핼 피니의 기록", "https://bitcointalk.org/index.php?topic=155054.0"],
      ["마이크 헌의 이메일 기록", "https://plan99.net/~mike/satoshi-emails/thread1.html"],
    ], true),
    patoshiNote("‘사용됨’이면 사토시 후보에서 빠지나요?", [
      `후보 여부는 블록을 채굴할 때 남긴 흔적으로 판단합니다. ‘사용됨’은 그 블록의 채굴 보상 출력이 후속 거래의 입력으로 쓰였다는 뜻입니다. 이 목록에서는 ${number(doc.spent_count)}개가 사용됐습니다.${span}`,
      "9번 블록의 보상 50 BTC는 10 BTC를 핼 피니에게 보내고 40 BTC를 거스름돈으로 돌려받는 데 쓰였습니다. 기존 출력은 전부 소비되므로 표의 ‘미사용 원본 보상’은 0 BTC가 됩니다. 이후의 거스름돈과 재입금은 별도 출력입니다. 블록체인에서 이동과 사용 시점은 확인할 수 있으며, 매도 여부와 현재 소유권은 거래만으로 판단하기 어렵습니다.",
      "2017년 12월 7일에 사용된 34,813번 블록도 이 목록에 있습니다. 비트쿼리는 이 블록의 파토시 분류 신뢰도를 낮게 평가했습니다. 사토시와의 연결 강도는 후보마다 다릅니다.",
    ], [
      ["9번 블록 보상을 사용한 거래", `https://mempool.space/tx/${doc.spends[9].txid}`],
      ["비트쿼리의 블록별 검증", "https://bitquery.io/investigations/satoshi-nakamoto-net-worth"],
    ]),
    patoshiNote("왜 대부분 50 BTC인가요?", [
      "비트코인은 첫 반감기인 블록 210,000 이전에 블록마다 50 BTC를 새로 발행했습니다. 이 표는 초기 블록 하나의 최초 보상 출력을 한 줄로 보여줍니다.",
      `수수료가 더해진 예외도 ${number(feeCount)}건 있습니다. 예를 들어 2,817번 블록의 52.01 BTC에는 신규 발행 50 BTC와 거래 수수료 2.01 BTC가 들어 있습니다.`,
    ], [
      ["비트코인 블록 보상 규칙", "https://github.com/bitcoin/bips/blob/master/bip-0042.mediawiki"],
      ["2,817번 블록", "https://mempool.space/block/2817"],
    ]),
  );
  return methods;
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
  const explanation = node("p", "btc-note", "표의 주소는 초기 공개키에서 파생한 표시용 주소입니다. 미사용 금액은 각 블록의 최초 채굴 보상 출력만 집계합니다.");
  card.append(summary, explanation);
  const highlights = new Set(doc.highlighted_spends || []);
  if (highlights.size) {
    const koreaTime = new Intl.DateTimeFormat("ko-KR", {
      dateStyle: "long", timeStyle: "short", timeZone: "Asia/Seoul",
    });
    const movements = doc.rows.filter(([height]) => highlights.has(height) && doc.spends[height]?.block_time)
      .sort(([a], [b]) => doc.spends[b].block_time - doc.spends[a].block_time);
    for (const [height, , reward] of movements) {
      const spend = doc.spends[height];
      const confirmed = koreaTime.format(new Date(spend.block_time * 1000));
      const movement = node("p", "btc-note", `블록 ${number(height)}의 채굴 보상 ${btc(reward)} BTC 지출 확인 · ${confirmed} (한국시간) · `);
      movement.append(link("이체 기록", `https://mempool.space/tx/${spend.txid}`));
      if (height === 30178) {
        movement.append(" · ", link("아캄의 채굴자 추정 분석",
          "https://arkm.com/research/early-patoshi-bitcoin-address-moves-50-btc-likely-not-satoshi-on-chain-data"));
      }
      card.append(movement);
    }
  }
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
    ["채굴 블록", "공개 주소", "원본 보상 (BTC)", "미사용 원본 보상 (BTC)", "원본 보상 사용일 (UTC)"], doc.rows,
    ([height, address, reward, remaining]) => {
      const spend = doc.spends[height];
      return [
        link(number(height), `https://mempool.space/block/${height}`), node("span", "btc-address-code", address),
        btc(reward), btc(remaining),
        spend ? link(spend.date || "사용된 거래", `https://mempool.space/tx/${spend.txid}`) : "미사용",
      ];
    }, "btc-patoshi-table", 25);
  function filter() {
    const term = search.value.trim().toLowerCase().replace(/^(\d[\d,]*)$/, (_, digits) => digits.replaceAll(",", ""));
    page.setRows(doc.rows.filter(([height, address, , remaining]) =>
      (status.value === "all" || (status.value === "unspent" ? remaining > 0 : remaining === 0))
      && (!term || (/^\d+$/.test(term) ? String(height) === term : address.toLowerCase().includes(term)))));
  }
  search.addEventListener("input", filter);
  status.addEventListener("change", filter);
  const provenance = source(doc, `후보 목록 일괄 확인 ${doc.checked_from} ~ ${doc.checked_through} UTC`);
  if (doc.supplemental_spends?.length) {
    provenance.append(` · 별도 온체인 확인 ${number(doc.supplemental_spends.length)}건 반영`);
  }
  provenance.append(" · ", link("후보 공개키 목록", doc.key_source_url));
  const history = node("p", "btc-note", "직접 연관된 기록 ");
  history.append(link("제네시스 블록", "https://mempool.space/block/0"),
    "의 최초 50 BTC는 사용 불가. ",
    link("9번 블록의 첫 사용", `https://mempool.space/tx/${doc.spends[9].txid}`),
    ` 이후 같은 P2PK 스크립트의 별도 잔액은 ${btc(doc.spends[9].same_script_sats)} BTC입니다.`);
  card.append(renderPatoshiMethod(doc), toolbar, page.element, provenance, history);
  return card;
}

export function renderBitcoinOnchain(doc) {
  if (doc?.id === "onchain_summary") return renderSupply(doc);
  if (doc?.id === "address_distribution") return renderDistribution(doc);
  if (doc?.id === "whale_addresses") return renderWhales(doc);
  if (doc?.id === "patoshi_addresses") return renderPatoshi(doc);
  return node("p", "page-loading", "온체인 데이터를 불러오지 못했습니다.");
}
