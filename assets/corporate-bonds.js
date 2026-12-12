const treasurySource = 'https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve/';
const fedSource = 'https://www.federalreserve.gov/econres/notes/feds-notes/updating-the-recession-risk-and-the-excess-bond-premium-20161006.html';
const fredSeries = 'https://fred.stlouisfed.org/series/';
const highYieldOas = 'BAMLH0A0HYM2';
const bbbOas = 'BAMLC0A4CBBB';

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(text, href) {
  const node = element('a', text);
  node.href = href;
  node.target = '_blank';
  node.rel = 'noopener';
  return node;
}

const dateLabel = new Intl.DateTimeFormat('ko-KR', {timeZone: 'UTC', year: 'numeric', month: 'short'});
const number = new Intl.NumberFormat('ko-KR', {maximumFractionDigits: 3});

function usCreditSpreadCard() {
  const card = element('section', null, 'cb-card cb-credit-spread');
  const header = element('div', null, 'cb-credit-header');
  const period = element('label', '차트 기간', 'cb-credit-period');
  const select = element('select');
  for (const [value, text] of [['1', '1개월'], ['3', '3개월'], ['12', '1년'], ['60', '5년']]) {
    const option = element('option', text);
    option.value = value;
    select.append(option);
  }
  select.value = '12';
  period.append(select);
  header.append(element('h2', '미국 하이일드·BBB 신용스프레드'), period);

  const plot = element('div');
  const theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  const loadChart = () => {
    const end = new Date();
    const start = new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth() - Number(select.value), 1));
    const monthEnd = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0)).getUTCDate();
    start.setUTCDate(Math.min(end.getUTCDate(), monthEnd));
    const config = {
      autosize: true, width: '100%', height: '100%', locale: 'kr', theme, timezone: 'Etc/UTC', interval: 'D',
      style: '2', range: {from: start.getTime() / 1000, to: Math.floor(end.getTime() / 1000)},
      hide_volume: true, hide_side_toolbar: true,
      hide_top_toolbar: true, withdateranges: false, allow_symbol_change: false, save_image: false,
      symbol: `FRED:${highYieldOas}*100`,
      compareSymbols: [{symbol: `FRED:${bbbOas}*100`, position: 'NewPriceScale'}],
    };
    const url = new URL('https://www.tradingview-widget.com/embed-widget/advanced-chart/?locale=kr');
    url.hash = encodeURIComponent(JSON.stringify(config));
    const chart = element('iframe', null, 'cb-credit-chart');
    chart.title = '미국 회사채 일간 OAS 비교 · 왼쪽 BBB, 오른쪽 하이일드';
    chart.loading = 'lazy';
    chart.referrerPolicy = 'strict-origin-when-cross-origin';
    chart.src = url.href;
    plot.replaceChildren(chart);
  };
  select.addEventListener('change', loadChart);
  loadChart();

  const sources = element('p', 'ICE Data Indices · ', 'cb-credit-sources cb-note');
  sources.append(link('FRED 하이일드 OAS', fredSeries + highYieldOas), ' · ',
    link('FRED BBB OAS', fredSeries + bbbOas), ' · ',
    link('TradingView 차트', 'https://www.tradingview.com/symbols/FRED-BAMLH0A0HYM2/'));
  card.append(header, element('p', '미 국채 대비 일간 옵션조정 스프레드입니다. 왼쪽 축은 BBB, 오른쪽 축은 하이일드입니다. 100bp는 1%p입니다.', 'cb-note'), plot, sources);
  return card;
}

export function render(market, issuance, {colors, from, to, charts}) {
  const root = element('div', null, 'corporate-bonds');
  const css = key => getComputedStyle(document.documentElement).getPropertyValue(key).trim();
  const inRange = date => (!from || date >= from) && (!to || date <= to);
  const inMonthRange = date => (!from || date.slice(0, 7) >= from.slice(0, 7)) && (!to || date.slice(0, 7) <= to.slice(0, 7));
  const chart = (canvas, datasets, unit, kind) => {
    if (!window.Chart || !datasets.some(series => series.data.length)) return null;
    const instance = new window.Chart(canvas, {
      type: kind, data: {datasets},
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: {mode: 'nearest', intersect: false},
        plugins: {
          legend: {display: kind !== 'scatter' && datasets.length > 1, position: 'bottom', labels: {color: css('--muted'), usePointStyle: true}},
          tooltip: {callbacks: {
            title(items) { return new Date(items[0].parsed.x).toISOString().slice(0, datasets[0].monthly ? 7 : 10); },
            label(ctx) { return `${ctx.raw.label || ctx.dataset.label} ${number.format(ctx.parsed.y)}${unit}`; },
          }},
        },
        scales: {
          x: {type: 'linear', grid: {display: false}, ticks: {maxTicksLimit: 5, color: css('--muted'), callback: value => dateLabel.format(value)}},
          y: {grid: {color: css('--grid')}, ticks: {color: css('--muted'), callback: value => `${number.format(value)}${unit}`}},
        },
      },
    });
    charts.push(instance);
    return instance;
  };
  const series = market?.series || {};
  const grid = element('div', null, 'cb-market');
  function marketCard(title, description, definitions, unit, sourceTitle, sourceUrl, monthly = false) {
    const card = element('section', null, 'cb-card');
    card.append(element('h2', title), element('p', description, 'cb-note'));
    const values = element('ul', null, 'cb-values');
    const datasets = definitions.map(([key, label], i) => {
      const rows = (series[key] || []).filter(([date]) => monthly ? inMonthRange(date) : inRange(date));
      const latest = rows.at(-1);
      if (latest) {
        const value = element('li', `${label} `);
        value.append(element('strong', `${number.format(latest[1])}${unit}`), element('small', latest[0].slice(0, monthly ? 7 : 10)));
        values.append(value);
      }
      return {label, monthly, data: rows.map(([date, value]) => ({x: Date.parse(date), y: value})),
        borderColor: colors[i], backgroundColor: colors[i], pointRadius: rows.length < 15 ? 2 : 0, borderWidth: 1.7};
    });
    const plot = element('div', null, 'cb-plot');
    const canvas = element('canvas');
    canvas.setAttribute('aria-label', title);
    canvas.setAttribute('role', 'img');
    plot.append(canvas);
    card.append(values, plot, link(sourceTitle, sourceUrl));
    grid.append(card);
    if (!chart(canvas, datasets, unit, 'line')) {
      plot.replaceChildren(element('p', '선택 기간에 표시할 관측치가 없습니다.', 'cb-note'));
    }
  }

  root.append(grid);
  marketCard('한국 회사채 금리', '금융투자협회 최종호가수익률 기준. 회사채는 무보증 3년물 대표 금리입니다.',
    [['kr_gov_3', '국고채 3년'], ['kr_aa_3', 'AA− 3년'], ['kr_bbb_3', 'BBB− 3년']], '%', '한국은행 ECOS', 'https://ecos.bok.or.kr/');
  marketCard('미국 우량 회사채 금리', '미 재무부 HQM 월평균 액면수익률. AAA·AA·A등급 회사채를 바탕으로 만든 만기별 대표 금리입니다.',
    [['us_hqm_2', '2년'], ['us_hqm_5', '5년'], ['us_hqm_10', '10년'], ['us_hqm_30', '30년']], '%', '미 재무부 HQM', treasurySource, true);
  marketCard('한국 회사채 신용스프레드', '같은 날 회사채 3년 금리에서 국고채 3년 금리를 뺀 값입니다.',
    [['kr_aa_spread', 'AA−'], ['kr_bbb_spread', 'BBB−']], 'bp', '한국은행 ECOS', 'https://ecos.bok.or.kr/');
  marketCard('미국 비금융기업 신용스프레드', '연준 GZ 월간 지표. 미국 비금융기업의 선순위 무담보채가 미 국채 대비 얼마나 높은 금리에 거래되는지 보여줍니다.',
    [['us_gz', 'GZ 스프레드']], 'bp', '연준 GZ 지표', fedSource, true);
  root.append(usCreditSpreadCard());
  const marketLinks = element('p', '미국 회사채 일간 유효수익률(%) ', 'cb-note cb-market-links');
  marketLinks.append(link('투자등급', fredSeries + 'BAMLC0A0CMEY'), ' · ',
    link('BBB', fredSeries + 'BAMLC0A4CBBBEY'), ' · ',
    link('하이일드', fredSeries + 'BAMLH0A0HYM2EY'));
  root.append(marketLinks);

  const section = element('section', null, 'cb-card cb-issues');
  root.append(section);
  section.append(element('h2', 'S&P 500 대표 기업 · 신규 회사채 발행'),
    element('p', '발행수익률은 발행가에 매수해 만기까지 보유할 때의 연 수익률입니다. 스프레드는 가격 확정 당시 기준 미 국채 대비 추가 금리이며, 100bp는 1%p입니다. 비슷한 만기끼리 비교하면 기준금리 움직임과 기업의 조달 여건을 함께 읽을 수 있습니다.', 'cb-note'),
    element('p', '표면금리는 액면가 기준 약정 이자율입니다. 발행수익률·스프레드는 발행 당시 조건이며, 발행 뒤 거래수익률은 종목별 FINRA 조회에서 확인할 수 있습니다.', 'cb-note'));
  if (!issuance) {
    section.append(element('p', '신규 발행 자료를 불러오지 못했습니다.', 'cb-note'));
    return root;
  }
  const companies = issuance.issuers;
  const lastPrice = issuance.issues[0]?.priced;
  section.append(element('p', `선정 ${Object.keys(companies).length}개사 · ${issuance.since.slice(0, 4)}년 이후 확인된 SEC USD 발행조건서 · 최근 ${lastPrice || '미확인'} · 확인일 ${issuance.checked}`, 'cb-note'));
  if (issuance.errors?.length) section.append(element('p', `일부 발행사 수집 확인 필요: ${issuance.errors.join(', ')}`, 'cb-note'));
  const controls = element('div', null, 'cb-controls');
  const select = (name, options) => {
    const label = element('label', name);
    const node = element('select');
    for (const [value, text] of options) { const option = element('option', text); option.value = value; node.append(option); }
    label.append(node);
    controls.append(label);
    return node;
  };
  const issuer = select('발행사', [['', '전체 발행사'], ...Object.entries(companies).map(([ticker, name]) => [ticker, `${name} (${ticker})`])]);
  const tenor = select('발행 시 만기', [['all', '전체 만기'], ['short', '5년 미만'], ['middle', '5~10년'], ['long', '10년 초과']]);
  const metric = select('차트 지표', [['spread_bp', '국채 대비 스프레드'], ['yield_pct', '발행수익률']]);
  const sort = select('정렬', [['priced', '최근 발행순'], ['spread_bp', '스프레드 높은 순'], ['yield_pct', '발행수익률 높은 순'], ['amount_usd', '발행액 큰 순']]);
  section.append(controls);
  const plot = element('div', null, 'cb-plot cb-scatter');
  const canvas = element('canvas');
  canvas.setAttribute('aria-label', '기업별 신규 회사채 발행 추이');
  canvas.setAttribute('role', 'img');
  plot.append(canvas);
  const emptyPlot = element('p', '선택 조건에 맞는 발행이 없습니다.', 'cb-note');
  plot.append(emptyPlot);
  section.append(plot);
  const count = element('p', '', 'cb-note');
  count.setAttribute('aria-live', 'polite');
  section.append(count);
  const wrapper = element('div', null, 'cb-table-wrap');
  wrapper.tabIndex = 0;
  wrapper.setAttribute('role', 'region');
  wrapper.setAttribute('aria-label', '신규 회사채 발행 목록');
  const table = element('table');
  const heading = table.createTHead().insertRow();
  for (const text of ['가격 확정일', '발행사', '만기', '발행액 (백만 USD)', '표면금리', '발행수익률', '스프레드', 'CUSIP', '원문']) {
    const th = element('th', text); th.scope = 'col'; heading.append(th);
  }
  const body = table.createTBody();
  wrapper.append(table);
  section.append(wrapper);
  const pager = element('div', null, 'cb-pager');
  const prev = element('button', '이전'), next = element('button', '다음'), pageLabel = element('span');
  prev.type = next.type = 'button';
  pager.append(prev, pageLabel, next);
  section.append(pager);
  let page = 0;
  let issueChart;
  const pageSize = 20;
  function draw() {
    const rows = issuance.issues.filter(row => {
      if (!inRange(row.priced) || (issuer.value && issuer.value !== row.ticker)) return false;
      if (tenor.value === 'short') return row.tenor < 5;
      if (tenor.value === 'long') return row.tenor > 10;
      if (tenor.value === 'middle') return row.tenor >= 5 && row.tenor <= 10;
      return true;
    });
    rows.sort((a, b) => sort.value === 'priced' ? b.priced.localeCompare(a.priced) : b[sort.value] - a[sort.value]);
    const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
    count.textContent = `${rows.length.toLocaleString('ko-KR')}개 발행 회차 · 상단 기간 선택 적용`;
    if (!rows.length) count.textContent += ' · 공시 확인 범위와 필터를 확인하세요.';
    pageLabel.textContent = `${page + 1} / ${pageCount}`;
    prev.disabled = page === 0;
    next.disabled = page + 1 >= pageCount;
    body.replaceChildren();
    for (const row of rows.slice(page * pageSize, (page + 1) * pageSize)) {
      const tr = body.insertRow();
      for (const val of [row.priced + (row.date_basis === 'filing' ? ' (공시)' : ''), row.ticker, row.maturity,
        number.format(row.amount_usd / 1e6), `${number.format(row.coupon)}%`, `${number.format(row.yield_pct)}%`, `${number.format(row.spread_bp)}bp`, row.cusip]) {
        tr.insertCell().textContent = val;
      }
      const source = tr.insertCell();
      if (/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\//.test(row.url)) source.append(link('SEC', row.url));
    }
    if (issueChart) {
      charts.splice(charts.indexOf(issueChart), 1);
      issueChart.destroy();
    }
    const unit = metric.value === 'yield_pct' ? '%' : 'bp';
    canvas.hidden = !rows.length;
    emptyPlot.hidden = !!rows.length;
    issueChart = chart(canvas, Object.keys(companies).filter(t => rows.some(row => row.ticker === t)).map(ticker => ({
      label: ticker, backgroundColor: colors[Object.keys(companies).indexOf(ticker) % colors.length], pointRadius: 3,
      data: rows.filter(row => row.ticker === ticker).map(row => ({x: Date.parse(row.priced), y: row[metric.value], label: `${ticker} · ${row.maturity} 만기`})),
    })), unit, 'scatter');
  }
  for (const control of [issuer, tenor, metric, sort]) control.addEventListener('change', () => { page = 0; draw(); });
  prev.addEventListener('click', () => { page -= 1; draw(); });
  next.addEventListener('click', () => { page += 1; draw(); });
  section.append(element('p', '조사 범위는 SEC 발행조건서(FWP)에서 수익률과 미 국채 스프레드가 확인된 미국 달러 표시 고정금리채입니다. 만기 필터는 가격 확정일부터 만기일까지 계산합니다.', 'cb-note'),
    link('발행 후 거래 내역 조회 (FINRA)', 'https://www.finra.org/finra-data/fixed-income'));
  draw();
  return root;
}
