const NASDAQ = 'https://www.nasdaqtrader.com/Trader.aspx?id=DailyMarketFiles';
const IVV = 'https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf';
const SOURCES = [
  {
    id: 'sp500', name: 'S&P 500', scope: 'IVV 보유 주식 · 분할 반영 종가',
    links: [['iShares 보유 명단', IVV], ['Yahoo Finance 종가', 'https://finance.yahoo.com/quote/%5EGSPC/history/']],
  },
  {
    id: 'nasdaq', name: '나스닥 종합', scope: 'Nasdaq Trader의 시장 전체 종목 집계',
    links: [['Nasdaq Trader 일별 통계', NASDAQ]],
  },
];

const number = new Intl.NumberFormat('ko-KR', {maximumFractionDigits: 2});
const integer = new Intl.NumberFormat('ko-KR', {maximumFractionDigits: 0});
const signed = new Intl.NumberFormat('ko-KR', {signDisplay: 'exceptZero', maximumFractionDigits: 0});
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function breadthWindow(history, {from, to} = {}) {
  const rows = history.filter(([date]) => (!from || date >= from) && (!to || date <= to));
  let total = 0;
  const cumulative = rows.map(([, , advances, declines]) => {
    if (advances == null || declines == null) {
      total = 0;
      return null;
    }
    total += advances - declines;
    return total;
  });
  return {rows, cumulative};
}

export function renderMomentumBreadth(doc, {state, colors, rangeBounds}) {
  const section = element('section', 'mm-breadth');
  section.setAttribute('aria-label', '미국 시장 등락주선');
  const grid = element('div', 'mm-breadth-grid');
  section.append(grid);

  for (const source of SOURCES) {
    const series = doc?.[source.id];
    const history = series?.history ?? [];
    const latest = history.findLast(row => row[2] != null);
    const {rows, cumulative} = breadthWindow(history, rangeBounds);
    const last = rows.findLast(row => row[2] != null);
    const card = element('section', 'mm-panel mm-breadth-card');
    card.append(element('h3', '', source.name), element('p', 'mm-caption', source.scope));
    grid.append(card);

    if (latest) {
      const delayed = doc.market_date && latest[0] < doc.market_date;
      const detail = delayed ? ' · 최근 미국 거래일 ' + doc.market_date : '';
      card.append(element('p', delayed ? 'mm-warning' : 'mm-caption', '자료 기준일 ' + latest[0] + detail));
    }
    if (last) {
      const [day, , advances, declines, flat, universe] = last;
      const available = advances + declines + flat;
      const note = available < universe ? ' · 집계 ' + integer.format(available) + '/' + integer.format(universe) : '';
      const summary = element('dl', 'mm-breadth-stats');
      summary.setAttribute('aria-label', day + ' 등락 종목 수');
      for (const [label, value, tone] of [
        ['상승', integer.format(advances), 'mm-breadth-up'],
        ['하락', integer.format(declines), 'mm-breadth-down'],
        ['보합', integer.format(flat), ''],
        ['순상승', signed.format(advances - declines), advances > declines ? 'mm-breadth-up' : advances < declines ? 'mm-breadth-down' : ''],
      ]) {
        const stat = element('div');
        stat.append(element('dt', '', label), element('dd', tone, value));
        summary.append(stat);
      }
      card.append(element('p', 'mm-caption', '조회 구간 마지막 집계 ' + day + note), summary);
    }

    if (rows.length < 2 || !last) {
      card.append(element('p', 'mm-empty', history.length ? '조회 기간에 표시할 등락주선 이력이 부족합니다.' : '수집된 등락주선 이력이 없습니다.'));
    } else {
      const canvas = element('canvas');
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', source.name + ' 주가지수와 등락주선 비교');
      const wrap = element('div', 'mm-chart');
      wrap.append(canvas);
      card.append(wrap);
      const ticks = {color: css('--muted'), maxTicksLimit: 6, callback: value => integer.format(value)};
      const indexLabel = source.name + ' (좌)';
      const breadthLabel = '등락주선 (우)';
      const dataset = (label, data, borderColor, yAxisID, borderDash = []) => ({
        label, data, borderColor, yAxisID, borderDash,
        borderWidth: 1.8, pointRadius: 0, pointHitRadius: 8, spanGaps: false,
      });
      const chart = new Chart(canvas, {
        type: 'line',
        data: {
          labels: rows.map(row => row[0]),
          datasets: [
            dataset(indexLabel, rows.map(row => row[1]), colors[0], 'index'),
            dataset(breadthLabel, cumulative, colors[1], 'breadth', [5, 3]),
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false, animation: false, normalized: true,
          interaction: {mode: 'index', intersect: false},
          plugins: {
            legend: {labels: {color: css('--ink-2'), boxWidth: 12, font: {size: 11}}},
            tooltip: {callbacks: {
              label: ({dataset, parsed}) => dataset.label + '  ' +
                (dataset.yAxisID === 'index' ? number.format(parsed.y) + 'pt' : signed.format(parsed.y) + '종목'),
              afterBody: items => {
                const [, , up, down, flat] = rows[items[0].dataIndex];
                return up == null ? '등락 종목 수 미공표' :
                  '상승 ' + integer.format(up) + ' · 하락 ' + integer.format(down) + ' · 보합 ' + integer.format(flat);
              },
            }},
          },
          scales: {
            x: {grid: {display: false}, ticks: {color: css('--muted'), maxTicksLimit: window.innerWidth < 600 ? 3 : 5, maxRotation: 0}},
            index: {type: 'linear', position: 'left', ticks, grid: {color: css('--grid')}},
            breadth: {type: 'linear', position: 'right', ticks, grid: {drawOnChartArea: false}},
          },
        },
      });
      state.charts.push(chart);
    }

    if (series?.backfill_holdings_date) {
      card.append(element('p', 'mm-caption', '과거 이력은 ' + series.backfill_holdings_date + ' IVV 보유 명단을 소급해 계산했습니다. 이후 집계는 수집 당시 명단을 사용합니다.'));
    }
    if (cumulative.includes(null)) {
      card.append(element('p', 'mm-caption', '등락 자료가 비어 있는 거래일에서 선을 끊고, 다음 관측일부터 다시 누적했습니다.'));
    }
    const links = element('p', 'mm-caption mm-breadth-sources');
    for (const [label, href] of source.links) {
      const link = element('a', '', label);
      link.href = href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      links.append(link);
    }
    card.append(links);
  }
  section.append(element('p', 'mm-caption mm-breadth-note', '등락주선은 조회 구간에서 매일 상승 종목 수 − 하락 종목 수를 누적한 값입니다. 상단 기간 선택으로 두 차트의 조회 범위를 바꿀 수 있습니다.'));
  return section;
}
