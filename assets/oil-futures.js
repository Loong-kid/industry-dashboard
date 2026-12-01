const PRODUCTS = {CL: 'WTI · NYMEX CL', BZ: '브렌트 · NYMEX BZ'};
const NUMBER = new Intl.NumberFormat('ko-KR', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const PRICE = value => Number.isFinite(value) ? NUMBER.format(value) : '—';
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function makeSelect(caption, pairs) {
  const label = element('label', 'oil-contract-field');
  label.append(element('span', '', caption));
  const select = element('select');
  select.setAttribute('aria-label', caption);
  for (const [value, text] of pairs) {
    const option = element('option', '', text);
    option.value = value;
    select.append(option);
  }
  label.append(select);
  return [label, select];
}

function panel(title) {
  const card = element('section', 'card oil-contract-card');
  const heading = element('h2', 'card-name', title);
  const summary = element('p', 'ir-scope-note');
  const wrapper = element('div', 'chart-wrap');
  const canvas = element('canvas');
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', title);
  wrapper.append(canvas);
  card.append(heading, summary, wrapper);
  return {card, heading, summary, canvas};
}

function makeChart(canvas, color) {
  return new Chart(canvas, {
    type: 'line',
    data: {labels: [], datasets: [{
      label: 'USD/배럴', data: [], borderColor: color, backgroundColor: color,
      borderWidth: 1.8, pointRadius: 0, pointHitRadius: 9, spanGaps: false,
    }]},
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: {mode: 'nearest', intersect: false},
      plugins: {
        legend: {display: false},
        tooltip: {callbacks: {label: ({parsed}) => PRICE(parsed.y) + ' USD/배럴'}},
      },
      scales: {
        x: {grid: {display: false}, ticks: {color: css('--muted'), maxTicksLimit: 6, maxRotation: 0}},
        y: {grid: {color: css('--grid')}, ticks: {color: css('--muted'), maxTicksLimit: 6}},
      },
    },
  });
}

function sourceLink(text, href) {
  const link = element('a', '', text);
  link.href = href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}

export function renderOilFutures(doc, {state, colors, from, to}) {
  const root = element('section', 'oil-futures');
  const toolbar = element('div', 'oil-contract-controls');
  const [productField, productSelect] = makeSelect('유종', Object.entries(PRODUCTS));
  const [contractField, contractSelect] = makeSelect('월물 이력', []);
  toolbar.append(productField, contractField);
  root.append(toolbar);

  const {card: curveCard, heading: curveHeading, summary: curveSummary, canvas: curveCanvas} = panel('만기별 가격 곡선');
  const {card: historyCard, heading: historyHeading, summary: historySummary, canvas: historyCanvas} = panel('월물 일별 종가');
  const historySource = element('p', 'ir-scope-note');
  historyCard.append(historySource);
  const grid = element('div', 'grid');
  grid.append(curveCard, historyCard);
  root.append(grid);
  const curve = makeChart(curveCanvas, colors[0]);
  const history = makeChart(historyCanvas, colors[1]);
  state.charts.push(curve, history);

  const card = element('section', 'card order-table-card oil-contract-table');
  card.append(element('h2', 'card-name', '월물별 종가'));
  const tableWrap = element('div', 'order-table-wrap');
  tableWrap.setAttribute('role', 'region');
  tableWrap.setAttribute('aria-label', '월물별 가격표');
  tableWrap.tabIndex = 0;
  const table = element('table');
  const header = table.createTHead().insertRow();
  for (const label of ['인도월', '계약 코드', '기준일 종가 (USD/배럴)', '최근 관측일']) {
    const th = element('th', '', label);
    th.scope = 'col';
    header.append(th);
  }
  const body = table.createTBody();
  tableWrap.append(table);
  card.append(tableWrap);
  root.append(card);

  const linked = element('p', 'ir-scope-note');
  linked.append('월물 일봉 종가 · ', sourceLink('Yahoo Finance', 'https://finance.yahoo.com/commodities/'),
    ' · 보고서와 상장 일정은 ', sourceLink('CME 거래소', 'https://www.cmegroup.com/market-data/daily-bulletin.html'));
  if (doc.collection_status?.ok === false) {
    linked.prepend('수집 지연 · 마지막으로 확인된 시세를 표시합니다. ');
  }
  root.append(linked);

  let rows;
  let activeMonth = state.oilSelectedContract;
  if (PRODUCTS[state.oilSelectedProduct]) productSelect.value = state.oilSelectedProduct;

  function showHistory() {
    const row = rows.find(contract => contract.ticker === contractSelect.value);
    if (!row) return;
    activeMonth = row.ticker;
    state.oilSelectedContract = row.ticker;
    const all = Object.entries(row.closing_prices);
    const picked = all.filter(([day]) => (!from || day >= from) && (!to || day <= to));
    const [latestDate, latestPrice] = all.at(-1);
    const code = row.ticker.replace('.NYM', '');
    historyHeading.textContent = row.delivery + ' 월물 일별 종가';
    historyCanvas.setAttribute('aria-label', row.delivery + ' ' + code + ' 월물 일별 종가');
    historySummary.textContent = code + ' · 최근 ' + latestDate + ' · ' + PRICE(latestPrice) + ' USD/배럴' +
      (picked.length ? '' : ' · 조회 기간에 데이터 없음');
    history.data.labels = picked.map(([day]) => day);
    history.data.datasets[0].data = picked.map(([, value]) => value);
    history.data.datasets[0].pointRadius = picked.length === 1 ? 3 : 0;
    history.update();
    historySource.replaceChildren(sourceLink('Yahoo Finance · ' + code, 'https://finance.yahoo.com/quote/' + row.ticker + '/history/'));
  }

  function showProduct() {
    const product = productSelect.value;
    state.oilSelectedProduct = product;
    const group = doc.groups[product];
    const day = group.observation;
    rows = doc.contracts.filter(row => row.ticker.startsWith(product));
    const priced = rows.filter(row => Number.isFinite(row.closing_prices[day]));
    const matched = rows.find(row => row.ticker === group.matched);
    curveHeading.textContent = PRODUCTS[product] + ' 만기별 가격';
    curveCanvas.setAttribute('aria-label', PRODUCTS[product] + ' 만기별 가격 곡선');
    curveSummary.textContent = day + ' 종가 · ' + priced.length + '개 월물 · USD/배럴' +
      (matched ? ' · 연속 종가 일치 ' + matched.delivery : '');
    const calendar = [];
    if (priced.length) {
      const [year, month] = priced[0].delivery.split('-').map(Number);
      const date = new Date(Date.UTC(year, month - 1));
      const last = priced.at(-1).delivery;
      while (date.toISOString().slice(0, 7) <= last) {
        calendar.push(date.toISOString().slice(0, 7));
        date.setUTCMonth(date.getUTCMonth() + 1);
      }
    }
    const pricesByMonth = new Map(priced.map(row => [row.delivery, row.closing_prices[day]]));
    curve.data.labels = calendar;
    curve.data.datasets[0].data = calendar.map(month => pricesByMonth.get(month) ?? null);
    curve.data.datasets[0].spanGaps = true;
    curve.data.datasets[0].pointRadius = 2;
    curve.update();
    contractSelect.replaceChildren(...rows.map(row => {
      const option = element('option', '', row.delivery + ' · ' + row.ticker.replace('.NYM', ''));
      option.value = row.ticker;
      return option;
    }));
    contractSelect.value = rows.some(row => row.ticker === activeMonth) ? activeMonth
      : group.matched || priced[0]?.ticker || rows.at(-1)?.ticker;
    body.replaceChildren(...rows.map(row => {
      const tr = element('tr');
      const dayPrice = row.closing_prices[day];
      const last = Object.keys(row.closing_prices).at(-1);
      for (const text of [row.delivery, row.ticker.replace('.NYM', ''), PRICE(dayPrice), last]) {
        tr.append(element('td', '', text));
      }
      return tr;
    }));
    showHistory();
  }

  productSelect.addEventListener('change', showProduct);
  contractSelect.addEventListener('change', showHistory);
  showProduct();
  return root;
}
