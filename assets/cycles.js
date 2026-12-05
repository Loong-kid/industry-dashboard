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
};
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
  if (!hit) return '해당 날짜 자료 없음';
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

function points(rows, column, monthly = false) {
  return rows.flatMap((row, index) => {
    const x = stamp(row[0]);
    const point = {x, y: row[column], phase: row[3]};
    const previous = rows[index - 1];
    if (monthly && previous && nextMonth(previous[0]) < x) {
      return [{x: nextMonth(previous[0]), y: null}, point];
    }
    return [point];
  });
}

function electionPoints(intervals) {
  return intervals.flatMap((interval, index) => {
    const point = x => ({x, y: (x - interval.start) / (365.2425 * DAY), phase: interval.phase});
    const ends = [point(interval.from), point(interval.to - DAY)];
    if (index > 0 && intervals[index - 1].start !== interval.start) {
      ends.unshift({x: interval.from, y: null});
    }
    return ends;
  });
}

function dateTicks(start, last) {
  if (last - start < 365 * DAY) {
    const days = Math.round((last - start) / DAY);
    const intervals = Math.min(3, days);
    return intervals ? Array.from({length: intervals + 1}, (_, i) => start + Math.round(days * i / intervals) * DAY) : [start];
  }
  const year = new Date(start).getUTCFullYear();
  const lastYear = new Date(last).getUTCFullYear();
  const years = lastYear - year;
  const step = years >= 20 && years <= 29 ? 5 : Math.max(1, Math.ceil(years / 5));
  const ticks = [];
  for (let y = year; y <= lastYear; y += step) {
    const x = Date.UTC(y, 0, 1);
    if (x >= start) ticks.push(x);
  }
  return ticks;
}

function addKey(legend, text, color, style = '') {
  const item = el('span', null, 'cycle-key');
  const mark = el('i', null, style);
  mark.style.color = color;
  item.append(mark, text);
  legend.append(item);
}

function drawLine(ctx, color, dash, x1, y1, x2, y2) {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.setLineDash(dash);
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
  ctx.restore();
}

export function render(doc, {country, from, to, colors, charts}) {
  const data = doc[country];
  const us = country === 'us';
  const start = stamp(from && from > doc.start ? from : doc.start);
  const last = stamp(to && to < doc.checked ? to : doc.checked);
  const root = el('div', null, 'cycles');
  if (last < start) {
    root.append(el('p', '선택한 기간에 표시할 과거 사이클이 없습니다. 상단 기간을 조정해 주세요.'));
    return root;
  }
  const end = stamp(doc.checked) + DAY;
  const series = timeline(data, end);
  const graphs = [];
  const theme = getComputedStyle(document.documentElement);
  const muted = theme.getPropertyValue('--muted').trim();
  const grid = theme.getPropertyValue('--grid').trim();
  const recessionColor = colors[5];
  let current = last;
  const phaseColor = (key, phase) => colors[phases[key][phase]?.[1]] || muted;
  const dateFormat = last - start >= 365 * DAY ? value => iso(value).slice(0, 4)
    : last - start >= 120 * DAY ? value => axisLabel.format(value) : value => iso(value).slice(5);
  const ticks = dateTicks(start, last);

  const controls = el('div', null, 'cycle-time-controls');
  const dateLabel = el('label', '조회 날짜');
  const date = el('input');
  date.type = 'date';
  date.min = iso(start);
  date.max = iso(last);
  dateLabel.append(date);
  const slider = el('input');
  slider.type = 'range';
  slider.min = '0';
  slider.max = String((last - start) / DAY);
  slider.disabled = start === last;
  slider.setAttribute('aria-label', '사이클 조회 날짜');
  slider.addEventListener('input', () => setDate(start + Number(slider.value) * DAY));
  date.addEventListener('change', () => { if (date.value) setDate(stamp(date.value)); });
  controls.append(dateLabel, slider, el('span', '그래프를 누르면 네 차트의 조회 날짜가 함께 바뀝니다.', 'cycle-note'));
  root.append(controls);

  const lastRate = data.rates.at(-1);
  const config = {
    political: {
      title: '정치 사이클', subtitle: '대선 이후 경과 연수', unit: '년',
      data: electionPoints(series.political), min: 0,
      method: '실제 대선일부터 지난 연수를 표시합니다. 완료된 대선 간격을 4등분해서 선 색으로 표시했습니다. 회색은 진행 중인 주기입니다.',
      links: [['선거 일정', doc.sources[country + '_elections']]],
    },
    rates: {
      title: '금리 사이클', subtitle: '기준금리', unit: '%',
      data: [...points(data.rates, 1), {x: end - DAY, y: lastRate[1], phase: lastRate[3]}],
      stepped: 'before',
      method: '기준금리의 90일 순변화가 양수면 인상, 음수면 인하입니다. 변화가 없으면 동결, 인상과 인하가 상쇄되면 혼재입니다. 미국은 단일 목표금리 또는 목표 범위 중간값을 씁니다.',
      links: [['기준금리 원자료', doc.sources[country + '_rates']]],
    },
    credit: {
      title: '신용 사이클', subtitle: us ? '연준 GZ 스프레드' : 'AA−·BBB− 회사채 스프레드', unit: 'bp',
      data: points(data.credit, 1, true), secondary: us ? null : points(data.credit, 5, true),
      method: '미국은 연준 GZ, 한국은 AA− 3년 회사채와 국고채 차이의 월평균을 씁니다. 직전 60개월과 비교한 백분위로 넓음·좁음을 가릅니다. 3개월 변화가 ±5bp 미만이면 보합입니다. 회색 선에는 비교 이력이 부족한 구간도 포함됩니다.',
      links: [['스프레드 원자료', doc.sources[country + '_credit']]],
    },
    business: {
      title: '경기 사이클', subtitle: us ? 'CFNAI-MA3' : '동행지수 순환변동치', unit: '',
      data: points(data.business, 1, true), reference: us ? 0 : 100,
      method: '기준선 이상에서 3개월 전보다 오르면 확장, 내리면 둔화입니다. 기준선 아래에서는 회복·하강으로 표시합니다. 수축 음영은 공식 정점 다음 달부터 저점 월까지입니다.',
      links: [['경기지표 원자료', doc.sources[country + '_business']], ['공식 경기수축', doc.sources[country + '_chronology']]],
    },
  };

  const cards = el('div', null, 'cycle-charts');
  root.append(cards);
  const readouts = new Map();
  for (const [key, spec] of Object.entries(config)) {
    const card = el('section', null, 'cycle-card');
    card.append(el('h2', spec.title), el('p', spec.subtitle, 'cycle-subtitle'));
    const readout = el('div', null, 'cycle-readout');
    readouts.set(key, readout);
    card.append(readout);
    const legend = el('div', null, 'cycle-legend');
    for (const [phase, [name]] of Object.entries(phases[key])) {
      addKey(legend, name, phaseColor(key, phase));
    }
    if (key === 'political' && us) addKey(legend, '중간선거', muted, 'cycle-key-dash');
    if (spec.secondary) addKey(legend, 'BBB−', colors[4], 'cycle-key-dash');
    if (key === 'business') addKey(legend, '공식 수축', recessionColor, 'cycle-key-shade');
    card.append(legend);

    const plot = el('div', null, 'cycle-plot');
    const canvas = el('canvas');
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', `${spec.title} · ${spec.subtitle}`);
    plot.append(canvas);
    const details = el('details', null, 'cycle-method');
    const links = el('div', null, 'cycle-links');
    links.append(...spec.links.map(([label, url]) => asLink(label, url)));
    if (key === 'business' && us) links.append(asLink('시카고 연은 자료 설명', 'https://www.chicagofed.org/research/data/cfnai/historical-data'));
    details.append(el('summary', '구분 기준·출처'), el('p', spec.method, 'cycle-note'), links);
    card.append(plot, details);
    cards.append(card);

    const datasets = [{
      label: spec.secondary ? 'AA− 스프레드' : spec.subtitle,
      data: spec.data, stepped: spec.stepped, borderColor: colors[0],
      segment: {borderColor: segment => phaseColor(key, segment.p0.raw.phase)},
    }];
    if (spec.secondary) {
      datasets.push({label: 'BBB− 스프레드', data: spec.secondary, borderDash: [5, 3], borderColor: colors[4]});
    }
    if (!window.Chart) {
      plot.replaceChildren(el('p', '차트를 불러오지 못했습니다.', 'cycle-note'));
      continue;
    }
    const chart = new window.Chart(canvas, {
      type: 'line',
      data: {datasets: datasets.map(dataset => ({
        pointRadius: last - start <= 31 * DAY ? 2 : 0,
        pointHoverRadius: 4, borderWidth: 2, spanGaps: false, ...dataset,
      }))},
      plugins: [annotations(key, spec)],
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: {axis: 'x', mode: 'nearest', intersect: false},
        onClick(event, _, clicked) {
          if (!clicked.isPointInArea(event)) return;
          setDate(clicked.scales.x.getValueForPixel(event.x));
        },
        plugins: {
          legend: {display: false},
          tooltip: {callbacks: {title: items => iso(items[0].parsed.x), label: context => `${context.dataset.label} ${num(context.parsed.y, spec.unit)}`}},
        },
        scales: {
          x: {type: 'linear', min: start, max: Math.max(start + DAY, last), grid: {color: grid},
            afterBuildTicks: scale => { scale.ticks = ticks.map(value => ({value})); },
            ticks: {color: muted, maxRotation: 0, callback: dateFormat}},
          y: {min: spec.min, suggestedMin: spec.reference, suggestedMax: spec.reference,
            afterFit: scale => { scale.width = 52; },
            grid: {color: grid}, ticks: {color: muted, maxTicksLimit: 5, callback: value => num(value, spec.unit)}},
        },
      },
    });
    charts.push(chart);
    graphs.push(chart);
  }

  root.append(el('p', `자료 확인 ${doc.checked} · 월간 수치는 관측 월에 표시합니다. 최신 개정 자료로 과거 국면을 재구성했습니다.`, 'cycle-note cycle-vintage'));
  setDate(last);
  return root;

  function setDate(value) {
    current = Math.max(start, Math.min(last, Math.round(value / DAY) * DAY));
    date.value = iso(current);
    slider.value = String((current - start) / DAY);
    slider.setAttribute('aria-valuetext', date.value);
    for (const [key, readout] of readouts) {
      const hit = series[key].find(interval => interval.from <= current && current < interval.to);
      const latest = series[key].at(-1);
      const phase = hit ? (phases[key][hit.phase]?.[0] || '이력 부족') : '조회 월 자료 없음';
      const text = !hit && latest && current >= latest.to
        ? `최신 관측 · ${describe(key, latest, current, us)}`
        : describe(key, hit, current, us);
      const contraction = key === 'business' && series.recessions.find(interval => interval.from <= current && current < interval.to);
      readout.replaceChildren(el('strong', phase), el('span', text));
      if (contraction) readout.append(el('span', `공식 수축 · ${describe('recessions', contraction, current, us)}`, 'cycle-recession'));
    }
    graphs.forEach(chart => chart.draw());
  }

  function annotations(key, spec) {
    return {
      id: 'cycleAnnotations',
      beforeDatasetsDraw({ctx, chartArea: area, scales}) {
        ctx.save();
        ctx.beginPath();
        ctx.rect(area.left, area.top, area.right - area.left, area.bottom - area.top);
        ctx.clip();
        if (key === 'business') {
          ctx.fillStyle = recessionColor;
          ctx.globalAlpha = 0.16;
          for (const interval of series.recessions) {
            const left = scales.x.getPixelForValue(interval.from);
            const right = scales.x.getPixelForValue(interval.to);
            ctx.fillRect(left, area.top, right - left, area.bottom - area.top);
          }
          ctx.globalAlpha = 1;
          const y = scales.y.getPixelForValue(spec.reference);
          drawLine(ctx, muted, [4, 4], area.left, y, area.right, y);
        }
        if (key === 'political' && us) {
          for (const [day, title] of data.elections) {
            if (!title.includes('중간선거')) continue;
            const x = scales.x.getPixelForValue(stamp(day));
            drawLine(ctx, muted, [3, 5], x, area.top, x, area.bottom);
          }
        }
        ctx.restore();
      },
      afterDatasetsDraw({ctx, chartArea: area, scales}) {
        const x = scales.x.getPixelForValue(current);
        if (x >= area.left && x <= area.right) drawLine(ctx, muted, [4, 4], x, area.top, x, area.bottom);
      },
    };
  }
}
