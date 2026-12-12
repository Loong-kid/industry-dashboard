const MARKET_CONFIG = {
  PJM: {name: 'PJM', product: 'RPM · 기본·보충 용량 경매', unit: '$/UCAP MW-day',
    series: ['RTO', 'DOM', 'COMED', 'BGE'], note: 'RTO는 지역 제약이 없는 구역의 기준가입니다.'},
  MISO: {name: 'MISO', product: 'PRA · 계절별 용량 경매', unit: '$/MW-day',
    series: ['Summer', 'Fall', 'Winter', 'Spring'], note: '한 회차에서 여름·가을·겨울·봄 물량을 함께 경매합니다.'},
  NYISO: {name: 'NYISO', product: 'ICAP · 월별 현물 용량 경매', unit: '$/kW-month',
    series: ['NYCA', 'NYC', 'LI', 'G-J'], note: '뉴욕 전체와 뉴욕시·롱아일랜드·G–J 지역을 비교합니다.'},
  'ISO-NE': {name: 'ISO New England', product: 'FCM · 선도 용량 경매', unit: '$/kW-month',
    series: ['ROP', 'NNE', 'SENE'], note: 'ROP는 일반 지역 기준가입니다. FCA 18 이후 2028년 인도분에 새 경매 방식이 적용됩니다.'},
};
const LABELS = {
  RTO: 'PJM 기준가', DOM: 'Dominion', COMED: 'ComEd', BGE: 'BGE',
  Summer: '여름', Fall: '가을', Winter: '겨울', Spring: '봄',
  NYCA: '뉴욕 전체', NYC: '뉴욕시', LI: '롱아일랜드', 'G-J': 'G–J 지역', ROS: '기타 뉴욕',
  ROP: '일반 지역', NNE: '북부 뉴잉글랜드', SENE: '남동부 뉴잉글랜드',
  BRA: '기본 경매', '1IA': '1차 보충', '2IA': '2차 보충', '3IA': '3차 보충',
  Spot: '월별 현물', FCA: '선도 경매',
};
const BASIS = {'published': '결과 발표일', 'close': '입찰 마감일', 'start': '인도 시작일'};
const MISO_ZONES = ['Z1', 'Z2', 'Z3', 'Z4', 'Z5', 'Z6', 'Z7', 'Z8', 'Z9', 'Z10'];
const money = new Intl.NumberFormat('ko-KR', {minimumFractionDigits: 2, maximumFractionDigits: 3});
const quantity = new Intl.NumberFormat('ko-KR', {maximumFractionDigits: 1});
const iso = value => new Date(value).toISOString().slice(0, 10);
const time = date => Date.parse(date + 'T00:00:00Z');
const price = value => value == null ? '—' : '$' + money.format(value);
const label = key => LABELS[key] || key;

function make(tag, value, className) {
  const e = document.createElement(tag);
  if (value != null) e.textContent = value;
  if (className) e.className = className;
  return e;
}

function link(text, url) {
  const a = make('a', text);
  if (url?.startsWith('https://')) a.href = url;
  a.target = '_blank';
  a.rel = 'noopener';
  return a;
}

function select(text, list, initial) {
  const field = make('label', text, 'capacity-select');
  const input = make('select');
  for (const [key, title] of list) {
    const option = make('option', title);
    option.value = key;
    input.append(option);
  }
  input.value = initial;
  field.append(input);
  return {field, input};
}

function dateTicks(values) {
  if (values.length <= 5) return values;
  return Array.from({length: 5}, (_, i) => values[Math.round(i * (values.length - 1) / 4)]);
}

function marketSeries(market, spec, rows, pjmKind, zone) {
  if (market === 'MISO') return spec.series.map(season => ({
    name: label(season), records: rows.filter(row => row.kind === season),
    getValue: row => row.prices[zone],
  }));
  const records = market === 'PJM' ? rows.filter(row => row.kind === pjmKind) : rows;
  const series = spec.series.map(key => ({
    name: label(key), records, getValue: row => row.prices[key] ?? (key === 'NYCA' ? row.prices.ROS : undefined),
  }));
  if (market === 'PJM' && pjmKind === 'BRA') {
    series.push({name: '가격 상한', records, getValue: row => row.cap, dash: [4, 4]});
    series.push({name: '상·하한 제거 모의값', records, getValue: row => row.scenario, dash: [2, 4]});
  }
  return series;
}

export function render(doc, {colors, from, to, charts}) {
  const root = make('div', null, 'capacity-auctions');
  const toolbar = make('div', null, 'capacity-controls');
  const basis = select('차트 날짜', Object.entries(BASIS), 'published');
  toolbar.append(basis.field, make('span', '용량 가격은 발전·저장·수요반응 자원이 피크 수요에 대비해 공급할 수 있도록 확보하는 비용입니다.', 'capacity-note'));
  root.append(toolbar);

  const future = (doc.markets.PJM || []).filter(row => row.status === 'scheduled' && row.scheduled)
    .sort((a, b) => a.scheduled.localeCompare(b.scheduled))[0];
  if (future) {
    const agenda = make('section', null, 'capacity-card capacity-agenda');
    agenda.append(make('h2', `PJM 다음 경매 · ${future.delivery} ${label(future.kind)}`));
    let dateText = `입찰 ${future.open || '—'} ~ ${future.close || '—'} · 발표 예정 ${future.scheduled} (미국 동부)`;
    if (future.id === '2029-BRA' && future.scheduled === '2026-12-22') {
      dateText += ' · 한국 12월 23일 오전 6시 이후';
    }
    agenda.append(make('p', dateText, 'capacity-note'));
    const sources = make('div', null, 'capacity-sources');
    if (future.cap != null) {
      sources.append(make('span', `상한 ${price(future.cap)} · 하한 ${price(future.floor)} ($/UCAP MW-day)`, 'capacity-note'));
    }
    sources.append(link('경매 일정', doc.links['PJM-schedule']));
    if (future.id === '2029-BRA') sources.append(link('경매 조건', doc.links['PJM-next']));
    agenda.append(sources);
    root.append(agenda);
  }

  const cardGrid = make('div', null, 'capacity-charts');
  root.append(cardGrid);
  const pjmType = select('PJM 경매', ['BRA', '1IA', '2IA', '3IA'].map(key => [key, label(key)]), 'BRA');
  const misoZone = select('MISO 지역', MISO_ZONES.map(key => [key, key === 'Z4' ? 'Zone 4 · 일리노이' : 'Zone ' + key.slice(1)]), 'Z4');
  const cards = [];
  for (const [market, spec] of Object.entries(MARKET_CONFIG)) {
    const card = make('section', null, 'capacity-card');
    const title = make('header', null, 'capacity-card-title');
    title.append(make('h2', spec.name), make('p', `${spec.product} · ${spec.unit}`, 'capacity-note'));
    const actions = make('div', null, 'capacity-card-actions');
    if (market === 'PJM') actions.append(pjmType.field);
    if (market === 'MISO') actions.append(misoZone.field);
    const plot = make('div', null, 'capacity-plot');
    const canvas = make('canvas');
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', `${spec.name} 용량 경매 낙찰가`);
    plot.append(canvas);
    const empty = make('p', '선택한 날짜 기준과 기간에 표시할 결과가 없습니다.', 'capacity-note');
    const footer = make('div', null, 'capacity-sources');
    footer.append(make('span', spec.note, 'capacity-note'), link('공식 원자료', doc.links[market]));
    if (market === 'ISO-NE') footer.append(link('경매 제도 변경', doc.links['ISO-NE-reform']));
    card.append(title, actions, plot, empty, footer);
    cardGrid.append(card);
    cards.push({market, spec, plot, canvas, empty});
  }

  const history = make('section', null, 'capacity-card capacity-history');
  history.append(make('h2', '경매 결과와 일정'));
  const historyControls = make('div', null, 'capacity-controls');
  const marketChoice = select('시장', Object.entries(MARKET_CONFIG).map(([key, spec]) => [key, spec.name]), 'PJM');
  historyControls.append(marketChoice.field);
  const tableWrap = make('div', null, 'capacity-table-wrap');
  tableWrap.tabIndex = 0;
  tableWrap.setAttribute('role', 'region');
  tableWrap.setAttribute('aria-label', '시장별 경매 이력');
  const table = make('table');
  const head = make('thead');
  const body = make('tbody');
  table.append(head, body);
  tableWrap.append(table);
  const pager = make('div', null, 'capacity-controls capacity-pagination');
  const prev = make('button', '이전');
  const next = make('button', '다음');
  prev.type = next.type = 'button';
  const count = make('span', '', 'capacity-note');
  count.setAttribute('aria-live', 'polite');
  pager.append(prev, count, next);
  history.append(historyControls, tableWrap, pager);
  root.append(history);
  root.append(make('p', '날짜 기준이 확인된 결과를 해당 차트에 표시합니다. 인도 시작일로 바꾸면 날짜가 확인되지 않은 과거 경매 가격도 볼 수 있습니다.', 'capacity-note'));

  let page = 0;
  prev.addEventListener('click', () => { page -= 1; drawTable(); });
  next.addEventListener('click', () => { page += 1; drawTable(); });
  marketChoice.input.addEventListener('change', () => { page = 0; drawTable(); });
  basis.input.addEventListener('change', redraw);
  pjmType.input.addEventListener('change', redraw);
  misoZone.input.addEventListener('change', redraw);
  redraw();
  return root;

  function inRange(date) {
    return date && (!from || date >= from) && (!to || date <= to);
  }

  function redraw() {
    for (const card of cards) drawChart(card);
    page = 0;
    drawTable();
  }

  function drawChart(card) {
    const {market, spec, plot, canvas, empty} = card;
    if (card.chart) {
      const index = charts.indexOf(card.chart);
      if (index !== -1) charts.splice(index, 1);
      card.chart.destroy();
      card.chart = null;
    }
    const axis = basis.input.value;
    const rows = (doc.markets[market] || []).filter(row => row.status === 'published' && inRange(row[axis]));
    const datasets = marketSeries(market, spec, rows, pjmType.input.value, misoZone.input.value)
      .map(({name, records, getValue, dash}, i) => ({
        label: name,
        data: records.map(row => ({x: time(row[axis]), y: getValue(row) ?? null, row})).sort((a, b) => a.x - b.x),
        borderColor: colors[i], backgroundColor: colors[i], borderDash: dash,
        borderWidth: 2, pointRadius: market === 'NYISO' ? 0 : 2.5, pointHoverRadius: 4,
        spanGaps: false,
      })).filter(dataset => dataset.data.some(point => point.y !== null));
    plot.hidden = !datasets.length || !window.Chart;
    empty.hidden = !plot.hidden;
    if (plot.hidden) return;
    const ticks = dateTicks([...new Set(datasets.flatMap(set => set.data.filter(p => p.y != null).map(p => p.x)))].sort((a, b) => a - b));
    const longSpan = ticks.at(-1) - ticks[0] > 365 * 86400000 * 4;
    const theme = getComputedStyle(document.documentElement);
    const grid = theme.getPropertyValue('--grid').trim();
    const muted = theme.getPropertyValue('--muted').trim();
    card.chart = new window.Chart(canvas, {
      type: 'line',
      data: {datasets},
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, parsing: false,
        interaction: {mode: 'nearest', axis: 'x', intersect: false},
        plugins: {
          legend: {labels: {usePointStyle: true, color: muted, boxWidth: 8, padding: 10}},
          tooltip: {callbacks: {
            title: items => iso(items[0].parsed.x),
            label: ({dataset, raw}) => `${dataset.label} ${price(raw.y)} · ${raw.row.delivery} ${label(raw.row.kind)}`,
            afterBody: items => {
              const row = items[0].raw.row;
              const notes = [];
              if (row.mw != null) notes.push(`낙찰 ${quantity.format(row.mw)} MW`);
              if (row.shortfall != null) notes.push(`신뢰도 기준 대비 ${quantity.format(row.shortfall)} MW 부족`);
              return notes;
            },
          }},
        },
        scales: {
          x: {type: 'linear', grid: {color: grid},
            afterBuildTicks: scale => { scale.ticks = ticks.map(value => ({value})); },
            ticks: {color: muted, maxRotation: 0, callback: value => iso(value).slice(0, longSpan ? 4 : 7)}},
          y: {beginAtZero: true, grid: {color: grid}, ticks: {color: muted, maxTicksLimit: 6, callback: value => '$' + quantity.format(value)}},
        },
      },
    });
    charts.push(card.chart);
  }

  function drawTable() {
    const market = marketChoice.input.value;
    const spec = MARKET_CONFIG[market];
    const axis = basis.input.value;
    const events = doc.markets[market] || [];
    const scheduled = events.filter(row => row.status === 'scheduled')
      .sort((a, b) => (a.scheduled || a.start).localeCompare(b.scheduled || b.start));
    const results = events.filter(row => row.status !== 'scheduled' && (inRange(row[axis]) || (!row[axis] && !from && !to)))
      .sort((a, b) => (b[axis] || b.start).localeCompare(a[axis] || a.start));
    const rows = [...scheduled, ...results];
    const regions = market === 'MISO' ? [misoZone.input.value, 'Z5', 'Z9'].filter((key, index, keys) => keys.indexOf(key) === index) : spec.series;
    const columns = ['인도 기간', '경매·상태', '입찰 시작 ~ 마감', '결과 발표 · 동부', ...regions.map(label), '낙찰량·부족량', '출처'];
    const headings = make('tr');
    for (const column of columns) {
      const th = make('th', column);
      th.scope = 'col';
      headings.append(th);
    }
    head.replaceChildren(headings);
    body.replaceChildren();
    for (const row of rows.slice(page * 12, page * 12 + 12)) {
      const tr = make('tr');
      const status = row.status === 'cancelled' ? ' · 취소' : row.status === 'scheduled' ? ' · 예정' : '';
      const volume = [row.mw == null ? '' : quantity.format(row.mw) + ' MW',
        row.shortfall == null ? '' : quantity.format(row.shortfall) + ' MW 부족'].filter(Boolean).join(' · ');
      const delivery = make('td', row.delivery);
      delivery.title = `${row.start} ~ ${row.end}`;
      const announcement = make('td', row.published_at ? row.published_at.slice(0, 16).replace('T', ' ') : row.published || (row.scheduled ? row.scheduled + ' 예정' : '—'));
      if (row.revised && row.revised !== row.published) announcement.title = `원문 갱신 ${row.revised}`;
      tr.append(delivery, make('td', label(row.kind) + status),
        make('td', row.open || row.close ? `${row.open || '—'} ~ ${row.close || '—'}` : '—'),
        announcement);
      for (const key of regions) tr.append(make('td', price(row.prices[key] ?? (key === 'NYCA' ? row.prices.ROS : undefined))));
      tr.append(make('td', volume || '—'));
      const source = make('td');
      source.append(link('원문', row.source));
      tr.append(source);
      body.append(tr);
    }
    if (!rows.length) {
      const tr = make('tr');
      const cell = make('td', '선택 기간에 표시할 결과가 없습니다.');
      cell.colSpan = columns.length;
      body.append(tr);
    }
    prev.disabled = page === 0;
    next.disabled = (page + 1) * 12 >= rows.length;
    count.textContent = `${rows.length}건 · ${spec.unit} · ${doc.last_checked[market] || '—'} 확인`;
  }
}
