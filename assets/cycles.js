const DAY = 86400000;
const stamp = date => Date.parse(`${date}T00:00:00Z`);
const iso = value => new Date(value).toISOString().slice(0, 10);
const fmt = new Intl.NumberFormat('ko-KR', {maximumFractionDigits: 3});
const axisLabel = new Intl.DateTimeFormat('ko-KR', {year: 'numeric', month: 'short', timeZone: 'UTC'});
const phases = {
  political: {early: ['1/4 구간', 0], first_half: ['2/4 구간', 1], second_half: ['3/4 구간', 4], late: ['4/4 구간', 7], open: ['진행 중', null]},
  rates: {hike: ['인상', 5], cut: ['인하', 0], hold: ['동결', null], mixed: ['인상·인하 혼재', 2]},
  credit: {wide_widen: ['넓음 · 확대', 5], wide_narrow: ['넓음 · 축소', 7], tight_widen: ['좁음 · 확대', 2], tight_narrow: ['좁음 · 축소', 0], flat: ['보합', null]},
  business: {expansion: ['확장', 1], slowdown: ['둔화', 2], contraction: ['하강', 5], recovery: ['회복', 0], sideways: ['횡보', null]},
  recessions: {official: ['공식 수축', 5]},
};
const tracks = {political: '정치', rates: '금리', credit: '신용', business: '경기', recessions: '공식 경기수축'};
const nextMonth = date => Date.UTC(Number(date.slice(0, 4)), Number(date.slice(5, 7)), 1);

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function asLink(title, href) {
  const node = el('a', title);
  if (href?.startsWith('https://')) node.href = href;
  node.target = '_blank';
  node.rel = 'noopener';
  return node;
}

export function politicalIntervals(elections, end) {
  const presidents = elections.filter(([, title]) => !title.includes('중간선거'));
  return presidents.flatMap(([date], i) => {
    const start = stamp(date);
    const next = presidents[i + 1]?.[0];
    if (!next) return [{from: start, to: end, phase: 'open', start}];
    const finish = stamp(next);
    return ['early', 'first_half', 'second_half', 'late'].map((phase, index) => ({
      from: start + Math.ceil((finish - start) * index / (4 * DAY)) * DAY,
      to: start + Math.ceil((finish - start) * (index + 1) / (4 * DAY)) * DAY,
      phase, start, finish,
    }));
  });
}

export function timeline(country, end) {
  const periods = (rows, daily) => rows.map((row, i) => ({
    from: stamp(row[0]),
    to: daily ? (rows[i + 1] ? stamp(rows[i + 1][0]) : end) : nextMonth(row[0]),
    phase: row[3], row,
  }));
  return {
    political: politicalIntervals(country.elections, end),
    rates: periods(country.rates, true),
    credit: periods(country.credit, false),
    business: periods(country.business, false),
    recessions: country.recessions.map(([peak, trough]) => ({from: nextMonth(peak), to: nextMonth(trough), phase: 'official', row: [peak, trough]})),
  };
}

const num = (value, unit) => value == null ? '자료 없음' : fmt.format(value) + unit;
const signed = (value, unit) => value == null ? '자료 없음' : (value > 0 ? '+' : '') + num(value, unit);

function describe(key, hit, day, us) {
  if (!hit) return key === 'recessions' ? '공표된 수축 구간 없음' : '해당 날짜 자료 없음';
  const row = hit.row;
  if (key === 'political') {
    const elapsed = Math.floor((day - hit.start) / DAY);
    return `${iso(hit.start)} 대선 후 ${fmt.format(elapsed)}일${hit.finish ? ` · 주기 ${Math.floor(elapsed * DAY / (hit.finish - hit.start) * 100)}% 경과` : ''}`;
  }
  if (key === 'rates') return `기준금리 ${num(row[1], '%')} · 90일간 ${signed(row[2], 'bp')} · 변경일 ${row[4]}`;
  if (key === 'credit') {
    const core = `${row[0].slice(0, 7)} ${us ? 'GZ' : 'AA−'} ${num(row[1], 'bp')} · 3개월 ${signed(row[2], 'bp')}`;
    const rank = row[4] == null ? '비교 이력 부족' : `직전 5년 내 ${num(row[4], '백분위')}`;
    return `${core} · ${rank}${row[5] == null ? '' : ` · BBB− ${num(row[5], 'bp')}`}`;
  }
  if (key === 'business') return `${row[0].slice(0, 7)} ${us ? 'CFNAI-MA3' : '동행지수 순환변동치'} ${num(row[1], '')} · 3개월 ${signed(row[2], 'p')}`;
  return `정점 ${row[0].slice(0, 7)} · 저점 ${row[1].slice(0, 7)}`;
}

export function render(doc, {country, from, to, colors, charts}) {
  const data = doc[country];
  const us = country === 'us';
  const start = stamp(from && from > doc.start ? from : doc.start);
  const end = stamp(to && to < doc.checked ? to : doc.checked) + DAY;
  const root = el('div', null, 'cycles');
  if (end <= start) {
    root.append(el('p', '선택한 기간에 표시할 과거 사이클이 없습니다. 상단 기간을 조정해 주세요.'));
    return root;
  }
  const series = timeline(data, stamp(doc.checked) + DAY);
  const duration = end - start;
  const names = Object.keys(tracks);
  const phaseLabel = (key, phase) => phases[key][phase]?.[0] || '미분류';
  const phaseColor = (key, phase) => colors[phases[key][phase]?.[1]] || 'var(--muted)';
  let current = end - DAY;
  let selected = 'rates';
  let detailChart;

  const panel = el('section', null, 'cycle-card');
  panel.append(el('h2', '과거 국면 타임라인'),
    el('p', `${iso(start)} ~ ${iso(end - DAY)} · 구간을 누르거나 날짜를 움직여 당시 국면을 확인하세요. 월간 지표는 관측 월에 표시합니다.`, 'cycle-note'));
  const map = el('div', null, 'cycle-map');
  const bars = new Map();
  const labels = new Map();
  for (const key of names) {
    const label = el('button', tracks[key], 'cycle-track-button');
    label.type = 'button';
    label.addEventListener('click', () => choose(key));
    labels.set(key, label);
    const bar = el('div', null, 'cycle-bar');
    bar.setAttribute('aria-label', `${tracks[key]} 국면`);
    const visible = series[key].filter(interval => interval.phase && interval.to > start && interval.from < end);
    for (const interval of visible) {
      const node = el('div', null, 'cycle-block');
      node.style.left = `${100 * (Math.max(interval.from, start) - start) / duration}%`;
      node.style.width = `${100 * (Math.min(interval.to, end) - Math.max(interval.from, start)) / duration}%`;
      node.style.backgroundColor = phaseColor(key, interval.phase);
      node.title = `${iso(Math.max(interval.from, start))} · ${phaseLabel(key, interval.phase)}`;
      bar.append(node);
    }
    if (key === 'political') {
      for (const [date, name] of data.elections) {
        const day = stamp(date);
        if (day < start || day >= end) continue;
        const marker = el('span', null, `cycle-event${name.includes('중간선거') ? ' cycle-midterm' : ''}`);
        marker.style.left = `${100 * (day - start) / duration}%`;
        marker.title = `${date} ${name}`;
        bar.append(marker);
      }
    }
    const cursor = el('span', null, 'cycle-cursor');
    cursor.setAttribute('aria-hidden', 'true');
    bar.append(cursor);
    bars.set(key, cursor);
    bar.addEventListener('click', event => {
      const bounds = bar.getBoundingClientRect();
      const index = Math.max(0, Math.min(duration / DAY - 1, Math.floor((event.clientX - bounds.left) / bounds.width * duration / DAY)));
      current = start + index * DAY;
      choose(key);
    });
    map.append(label, bar);
  }
  const axis = el('div', null, 'cycle-axis');
  for (let index = 0; index <= 4; index += 1) {
    const time = start + Math.round((duration - DAY) / DAY * index / 4) * DAY;
    axis.append(el('span', iso(time).slice(0, duration < 366 * DAY ? 7 : 4)));
  }
  map.append(el('span'), axis);
  panel.append(map);

  const controls = el('div', null, 'cycle-time-controls');
  const dateLabel = el('label', '조회 날짜 ');
  const date = el('input');
  date.type = 'date';
  date.min = iso(start);
  date.max = iso(end - DAY);
  dateLabel.append(date);
  const slider = el('input');
  slider.type = 'range';
  slider.min = '0';
  slider.max = String(duration / DAY - 1);
  slider.setAttribute('aria-label', '타임라인 날짜');
  slider.addEventListener('input', () => { current = start + Number(slider.value) * DAY; updateReadout(); });
  date.addEventListener('change', () => {
    if (!date.value) return;
    current = Math.min(end - DAY, Math.max(start, stamp(date.value)));
    updateReadout();
  });
  controls.append(dateLabel, slider);
  panel.append(controls);
  const readout = el('dl', null, 'cycle-readout');
  const entries = new Map();
  for (const key of names) {
    const item = el('div');
    const dd = el('dd');
    item.append(el('dt', tracks[key]), dd);
    entries.set(key, dd);
    readout.append(item);
  }
  panel.append(readout);
  root.append(panel);

  const detail = el('section', null, 'cycle-card cycle-detail');
  const plotTitle = el('h2');
  const method = el('p', '', 'cycle-note');
  const legend = el('div', null, 'cycle-legend');
  const plot = el('div', null, 'cycle-plot');
  const canvas = el('canvas');
  canvas.setAttribute('role', 'img');
  plot.append(canvas);
  const noChart = el('p', '선택 기간에 표시할 관측치가 없습니다.', 'cycle-note');
  const links = el('div', null, 'cycle-links');
  detail.append(plotTitle, method, legend, plot, noChart, links);
  root.append(detail);
  const explain = {
    political: '완료된 대선 간격을 실제 일수로 4등분했습니다. 다음 대선이 아직 치러지지 않은 구간은 경과일로 표시합니다. 긴 표시는 대선, 짧은 표시는 미국 중간선거입니다.',
    rates: '기준금리의 90일 순변화가 양수면 인상, 음수면 인하입니다. 변화가 없으면 동결, 인상·인하가 상쇄되면 혼재입니다. 미국은 단일 목표금리 또는 목표 범위 중간값을 씁니다.',
    credit: '미국은 연준 GZ, 한국은 AA− 3년 회사채와 국고채의 차이를 사용합니다. 한국은 관측 일자의 월평균을 씁니다. 직전 60개월의 중앙값 위치로 넓음·좁음을 가르고, 3개월 변화가 ±5bp 미만이면 보합으로 봅니다.',
    business: `미국은 시카고 연은 CFNAI 3개월 평균의 0, 한국은 동행지수 순환변동치의 100을 기준으로 봅니다. 기준선 이상에서 3개월 전보다 오르면 확장, 내리면 둔화로 표시합니다. 기준선 아래에서는 회복·하강으로 표시합니다.`,
    recessions: 'NBER·국가데이터처가 발표한 정점 다음 달부터 저점 월까지 표시합니다. 공식 수축 기간은 사후에 확정됩니다.',
  };

  function updateReadout() {
    date.value = iso(current);
    slider.value = String((current - start) / DAY);
    slider.setAttribute('aria-valuetext', date.value);
    for (const key of names) {
      bars.get(key).style.left = `${100 * (current - start + DAY / 2) / duration}%`;
      const hit = series[key].find(interval => interval.from <= current && current < interval.to);
      const dd = entries.get(key);
      const latest = (key === 'credit' || key === 'business') && series[key].at(-1);
      const description = !hit && latest && current >= latest.to
        ? `조회 월 자료 없음 · 최신 관측 ${latest.row[0].slice(0, 7)}`
        : describe(key, hit, current, us);
      dd.replaceChildren(el('strong', hit ? phaseLabel(key, hit.phase) : '—'), el('span', description));
    }
    detailChart?.draw();
  }

  function choose(key) {
    selected = key;
    updateReadout();
    drawDetail();
  }

  const makePoints = (rows, index) => rows.filter(row => row[index] != null).map(row => ({x: stamp(row[0]), y: row[index]}));
  const css = key => getComputedStyle(document.documentElement).getPropertyValue(key).trim();
  function drawDetail() {
    if (detailChart) {
      const index = charts.indexOf(detailChart);
      if (index >= 0) charts.splice(index, 1);
      detailChart.destroy();
      detailChart = null;
    }
    for (const [key, button] of labels) button.setAttribute('aria-pressed', String(key === selected));
    plotTitle.textContent = `${tracks[selected]} · ${selected === 'political' ? '완료된 대선 주기' : selected === 'recessions' ? '정점과 저점' : '근거 지표'}`;
    method.textContent = explain[selected];
    legend.replaceChildren();
    links.replaceChildren();
    for (const [phase, [title]] of Object.entries(phases[selected])) {
      const item = el('span', null, 'cycle-key');
      const dot = el('i');
      dot.style.backgroundColor = phaseColor(selected, phase);
      item.append(dot, title);
      legend.append(item);
    }
    const sources = {political: 'elections', rates: 'rates', credit: 'credit', business: 'business', recessions: 'chronology'};
    links.append(asLink('공식 원자료', doc.sources[`${country}_${sources[selected]}`]));
    if (us && selected === 'business') links.append(asLink('시카고 연은 자료 설명', 'https://www.chicagofed.org/research/data/cfnai/historical-data'));
    if (us && selected === 'rates') links.append(asLink('FRED 목표금리', 'https://fred.stlouisfed.org/series/DFEDTARU'));

    let unit = '';
    const datasets = [];
    if (selected === 'political') {
      unit = '%';
      const completed = data.elections.filter(([, title]) => !title.includes('중간선거'));
      for (let i = 1; i < completed.length; i += 1) {
        datasets.push({label: '대선 주기 경과율', data: [{x: stamp(completed[i - 1][0]), y: 0}, {x: stamp(completed[i][0]) - DAY, y: 100}], borderColor: colors[0]});
      }
    } else if (selected === 'rates') {
      unit = '%';
      datasets.push({label: '기준금리', data: [...makePoints(data.rates, 1), {x: stamp(doc.checked), y: data.rates.at(-1)[1]}], borderColor: colors[0], stepped: 'before'});
    } else if (selected === 'credit') {
      unit = 'bp';
      datasets.push({label: us ? '연준 GZ' : 'AA− 스프레드', data: makePoints(data.credit, 1), borderColor: colors[0]});
      if (!us) datasets.push({label: 'BBB− 스프레드', data: makePoints(data.credit, 5), borderColor: colors[7]});
    } else if (selected === 'business') {
      datasets.push({label: us ? 'CFNAI-MA3' : '동행지수 순환변동치', data: makePoints(data.business, 1), borderColor: colors[0]});
      datasets.push({label: '국면 기준선', data: [{x: start, y: us ? 0 : 100}, {x: end - DAY, y: us ? 0 : 100}], borderColor: css('--muted'), borderDash: [4, 4]});
    } else {
      for (const interval of series.recessions) {
        datasets.push({label: '공식 경기수축', data: [{x: interval.from, y: 1}, {x: interval.to - DAY, y: 1}], borderColor: colors[5], borderWidth: 7});
      }
    }
    const hasChart = datasets.some(dataset => dataset.data.length && dataset.data[0].x < end && dataset.data.at(-1).x >= start);
    plot.hidden = !hasChart || !window.Chart;
    noChart.hidden = !plot.hidden;
    if (plot.hidden) return;
    canvas.setAttribute('aria-label', plotTitle.textContent);
    const small = duration < 365 * DAY;
    detailChart = new window.Chart(canvas, {
      type: 'line', data: {datasets: datasets.map(dataset => ({pointRadius: 0, pointHoverRadius: 4, borderWidth: 2, spanGaps: false, ...dataset}))},
      plugins: [{
        id: 'cycleDateCursor',
        afterDatasetsDraw({ctx, chartArea, scales}) {
          const x = scales.x.getPixelForValue(current);
          if (x < chartArea.left || x > chartArea.right) return;
          ctx.save();
          ctx.strokeStyle = css('--muted');
          ctx.setLineDash([3, 4]);
          ctx.beginPath();
          ctx.moveTo(x, chartArea.top);
          ctx.lineTo(x, chartArea.bottom);
          ctx.stroke();
          ctx.restore();
        },
      }],
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: {mode: 'nearest', intersect: false},
        plugins: {
          legend: {display: selected === 'credit' || selected === 'business', labels: {color: css('--muted'), usePointStyle: true}},
          tooltip: {callbacks: {title: items => iso(items[0].parsed.x), label: context => `${context.dataset.label} ${num(context.parsed.y, unit)}`}},
        },
        scales: {
          x: {type: 'linear', min: start, max: end - DAY, grid: {color: css('--grid')}, ticks: {maxTicksLimit: 5, color: css('--muted'), callback: value => small ? axisLabel.format(value) : iso(value).slice(0, 4)}},
          y: {display: selected !== 'recessions', ticks: {color: css('--muted'), callback: value => num(value, unit)}, grid: {color: css('--grid')}},
        },
      },
    });
    charts.push(detailChart);
  }
  root.append(el('p', `자료 확인 ${doc.checked} · 최신 개정 자료로 과거 국면을 재구성했습니다. 같은 월의 자료가 당시 발표되기 전이었을 수 있습니다.`, 'cycle-note cycle-vintage'));
  updateReadout();
  drawDetail();
  return root;
}
