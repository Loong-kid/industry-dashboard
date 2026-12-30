// 자사주비율 · 공시 기준과 직접취득·소각 반영치를 구분한다.
const size = 50;
const fmt = n => n == null ? '—' : n.toLocaleString('ko-KR');
const pct = n => n == null ? '미확인' : n > 0 && n < .005 ? '<0.01%' : n.toFixed(2) + '%';
const market = {KOSPI: '코스피', KOSDAQ: '코스닥'};
const initial = {key: 'ratio', dir: -1};
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function link(title, href) {
  const a = el('a', title);
  a.href = href;
  if (!href.startsWith('#')) { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
  return a;
}
const notice = (title, id) => link(title, 'https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=' + encodeURIComponent(id));
export function comparison(row) {
  if (row.held == null || !row.issued) return {...row, ratio: null};
  const total = row.issued - (row.cancelled || 0);
  const balance = row.held + (row.bought || 0) - (row.cancelled || 0);
  return {...row, total, balance, ratio: balance / total * 100};
}

export function select(rows, query, exchange, sort) {
  const q = query.toLowerCase().replace(/\s/g, '');
  return rows.filter(r => (!exchange || r.market === exchange) &&
    (r.name.toLowerCase().replace(/\s/g, '').includes(q) || r.code.toLowerCase().includes(q)))
    .sort((a, b) => {
      const l = a[sort.key], r = b[sort.key];
      if (l == null || r == null) return Number(l == null) - Number(r == null) || a.code.localeCompare(b.code);
      const diff = typeof l === 'string' ? l.localeCompare(r, 'ko') : l - r;
      return sort.dir * diff || a.code.localeCompare(b.code);
    });
}

function explain(r) {
  const box = el('div', null, 'trr-info');
  if (!r.asof) {
    box.append(el('span', '이 종목에 해당하는 발행주식 수와 자기주식 수를 따로 확인할 수 없습니다.'));
    return box;
  }
  box.append(el('span', r.asof + ' 공시 기준　' + fmt(r.held) + '주 / ' + fmt(r.issued) + '주 · ' + pct(r.held / r.issued * 100)));
  for (const b of r.buys || []) {
    const label = b.start + ' 시작 · 직접취득 누계 ' + fmt(b.shares) + '주' + (r.bought ? ' 반영' : ' 미반영');
    box.append(b.receipt ? notice(label, b.receipt) : el('span', label));
  }
  if (r.buys) box.append(link('자사주매입 내역 보기', '#/buybacks/' + r.code));
  for (const c of r.changes || []) {
    const text = (c.retired ? c.retired + ' 소각 · ' : '') + c.listed + ' 변경상장 · ' + fmt(c.shares) + '주';
    box.append(notice(text + (r.applied?.includes(c.receipt) ? ' 차감' : ' 추가 차감 없음'), c.receipt));
  }
  for (const id of r.unresolved || []) box.append(notice('변경상장 원문 확인 필요', id));
  if (r.disposal) box.append(notice('기준일 이후 처분 결과 공시 · 처분 수량 미반영', r.disposal));
  if (r.check) box.append(el('span', '수량 대조가 끝나지 않아 정기보고서 기준을 유지합니다.'));
  if (r.cancelled || r.bought) box.append(el('span', '반영 후 추정　' + fmt(r.balance) + '주 / ' + fmt(r.total) + '주 · ' + pct(r.ratio)));
  if (r.report) box.append(link('DART 정기보고서', 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=' + encodeURIComponent(r.report)));
  return box;
}

export function renderTreasuryRatio(doc) {
  const root = el('div', null, 'card cmt-card trr-card');
  if (!doc?.rows) { root.textContent = '자사주비율 자료를 불러오지 못했습니다.'; return root; }
  const rows = doc.rows.map(comparison);
  const tools = el('div', null, 'cmt-tools');
  const q = el('input'), exchange = el('select'), count = el('span', null, 'cmt-muted');
  q.type = 'search'; q.placeholder = '종목명·종목코드 검색'; q.setAttribute('aria-label', q.placeholder);
  const code = location.hash.match(/^#\/capital_market\/treasury_ratio\/([0-9A-Z]{6})$/)?.[1];
  if (code) q.value = code;
  exchange.setAttribute('aria-label', '시장');
  for (const [id, label] of Object.entries({'': '전체 시장', ...market})) exchange.add(new Option(label, id));
  count.setAttribute('aria-live', 'polite');
  const reset = el('button', '전체 보기');
  tools.append(q, exchange, reset, count);
  const note = el('div', null, 'cmt-muted cmt-source');
  note.append(doc.fetched + ' 조회 · 종목별 정기보고서 기준일과 이후 확인된 직접매입·소각을 반영합니다. ', link('자사주매입', '#/buybacks'));
  const area = el('div', null, 'trr-scroll');
  const table = el('table', null, 'cmt-table');
  table.setAttribute('aria-label', '종목별 자사주비율 비교');
  const head = table.createTHead().insertRow(), body = table.createTBody();
  area.append(table);
  const prev = el('button', '이전'), next = el('button', '다음'), pageText = el('span', null, 'cmt-muted');
  const pager = el('div', null, 'cmt-pagination');
  pager.append(prev, pageText, next);
  const details = el('details', null, 'cmt-muted trr-method');
  details.append(el('summary', '계산 기준과 수집 범위'),
    el('p', '코스피·코스닥 상장 종목을 보유비율순으로 표시합니다. 자기주식 수 ÷ 발행주식 수 × 100으로 계산하며 우선주는 종목별로 구분되는 경우에만 계산합니다. 미확인은 순위에서 제외하고 표 마지막에 표시합니다.'),
    el('p', '추정치는 공시 기준일 이후 시작한 보통주 직접취득의 체결 누계를 더하고, 거래소 변경상장으로 대조된 소각 수량을 자기주식 수와 발행주식 수에서 각각 뺀 값입니다. 소각 결정만으로는 차감하지 않습니다.'),
    el('p', '신탁 매매·처분·기준일에 걸친 매입 등은 반영되지 않을 수 있습니다. 기준일 이후 처분 결과가 있거나 주식 수가 맞지 않으면 확인 필요로 표시합니다. 종목별 산식과 공시는 표 오른쪽 버튼에서 확인하세요.'),
    el('p', '직접취득 누계 조회 ' + doc.tracker_updated.slice(0, 16).replace('T', ' ') + ' KST'),
    link('OpenDART 주식의 총수 현황', 'https://opendart.fss.or.kr/disclosureinfo/biz/main.do'), ' · ',
    link('거래소 KIND 변경상장', 'https://kind.krx.co.kr/disclosure/details.do?method=searchDetailsMain'));
  root.append(note, tools, area, pager, details);
  let sort = initial, page = 0;
  const columns = [['name','종목'],['ratio','자사주비율'],['balance','자사주(주)'],['total','발행주식(주)'],['asof','공시 기준일']];
  for (const [key, label] of columns) {
    const th = el('th', null, key === 'name' ? '' : 'cmt-number');
    const button = el('button', label);
    button.onclick = () => { sort = window.nextTableSort(sort, key, key === 'name' ? 1 : -1, initial); draw(0); };
    th.append(button); head.append(th);
  }
  head.append(el('th', '산출 근거'));
  function draw(n) {
    page = n;
    const matches = select(rows, q.value, exchange.value, sort);
    const known = matches.filter(r => r.ratio != null).length;
    count.textContent = fmt(matches.length) + '종목 · 비율 확인 ' + fmt(known) + ' · 미확인 ' + fmt(matches.length - known);
    columns.forEach(([key], i) => {
      const th = head.cells[i];
      if (sort.key === key) th.setAttribute('aria-sort', sort.dir === 1 ? 'ascending' : 'descending');
      else th.removeAttribute('aria-sort');
    });
    body.replaceChildren();
    if (!matches.length) { const td = body.insertRow().insertCell(); td.colSpan = 6; td.textContent = '일치하는 종목이 없습니다.'; }
    matches.slice(page * size, (page + 1) * size).forEach((r, index) => {
      const tr = body.insertRow();
      const name = el('th');
      name.scope = 'row';
      const rank = r.ratio != null && sort.key === 'ratio' && sort.dir === -1 ? fmt(page * size + index + 1) + '. ' : '';
      name.append(el('span', rank + r.name), el('small', market[r.market] + ' · ' + r.code)); tr.append(name);
      const ratio = el('td', null, 'cmt-number trr-value');
      ratio.append(el('span', pct(r.ratio)));
      if (r.ratio != null) {
        const bar = el('i'); bar.style.width = Math.min(100, r.ratio) + '%'; ratio.append(bar);
      }
      tr.append(ratio);
      for (const v of [fmt(r.balance), fmt(r.total), r.asof || '—']) tr.append(el('td', v, 'cmt-number trr-wide'));
      const check = r.check || r.disposal;
      const label = !r.asof ? '미확인' : check ? '확인 필요' : r.cancelled ? '소각 반영' : r.bought ? '매입 반영' : '공시 기준';
      const btn = el('button', label, 'trr-source' + (check ? ' trr-warn' : ''));
      btn.setAttribute('aria-expanded', 'false');
      btn.setAttribute('aria-label', r.name + ' ' + label + ' 상세');
      const td = tr.insertCell(); td.append(btn);
      if (r.bought || r.cancelled) td.append(el('small', '추정치'));
      let panel;
      btn.onclick = () => {
        if (panel) { panel.remove(); panel = null; }
        else {
          panel = el('tr'); const cell = panel.insertCell(); cell.colSpan = 6;
          cell.append(explain(r)); tr.after(panel);
        }
        btn.setAttribute('aria-expanded', String(!!panel));
      };
    });
    prev.disabled = !page; next.disabled = (page + 1) * size >= matches.length;
    pageText.textContent = (matches.length ? page + 1 : 0) + ' / ' + Math.ceil(matches.length / size);
    area.scrollTop = 0;
  }
  q.oninput = exchange.onchange = () => draw(0);
  reset.onclick = () => {q.value = exchange.value = ''; sort = initial; draw(0);};
  prev.onclick = () => draw(page - 1); next.onclick = () => draw(page + 1);
  draw(0);
  return root;
}
