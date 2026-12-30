/* Official KIND cumulative executions. Amount and share targets are independent. */
export const money = v => {
  if (v == null) return '미확인';
  const won100m = v / 1e8;
  return v >= 1e12 ? `${Math.floor(won100m / 10000).toLocaleString('ko-KR')}조 ${(won100m % 10000).toLocaleString('ko-KR', {maximumFractionDigits: 2})}억원` : `${won100m.toLocaleString('ko-KR', {maximumFractionDigits: 2})}억원`;
};
export const shares = v => v == null ? '미확인' : `${v.toLocaleString('ko-KR')}주`;
export const progress = (r, basis = 'amount') => {
  const [a, b] = basis === 'amount' ? [r.executed_amount_krw, r.planned_amount_krw] : [r.executed_shares, r.planned_shares];
  return a != null && b > 0 ? 100 * a / b : null;
};
export function status(r, date) {
  if (date < r.start_date) return 'scheduled';
  // A budget/share target does not establish that the company has closed a plan.
  if (date > r.end_date) return 'ended';
  if (progress(r) >= 99.9 || progress(r, 'shares') >= 100) return 'reached';
  return 'ongoing';
}
const statuses = {ongoing: '기간 내 · 매입 중', scheduled: '시작 전', reached: '기간 내 · 목표 근접/도달', ended: '예정기간 종료'};
export function selectRows(doc, {query = '', market = '', view = 'active', sort = 'planned', basis = 'amount', date} = {}) {
  const q = query.trim().toLocaleLowerCase();
  return doc.rows.filter(r => (!q || `${r.corp_name} ${r.issuer_id} ${r.purpose || ''}`.toLocaleLowerCase().includes(q)) &&
    (!market || r.market === market) && (view === 'all' || (view === 'active' ? ['ongoing', 'scheduled'].includes(status(r, date)) : status(r, date) === view)))
    .sort((a, b) => {
      const value = r => sort === 'planned' ? r.planned_amount_krw : sort === 'executed' ? r.executed_amount_krw : sort === 'progress' ? progress(r, basis) : sort === 'remaining' ? (r.planned_amount_krw == null || r.executed_amount_krw == null ? null : Math.max(0, r.planned_amount_krw - r.executed_amount_krw)) : null;
      return sort === 'deadline' ? a.end_date.localeCompare(b.end_date) : sort === 'recent' ? b.declared_date.localeCompare(a.declared_date) : (value(b) ?? -1) - (value(a) ?? -1) || b.declared_date.localeCompare(a.declared_date);
    });
}
const el = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; };
function sourceLink(url, label) {
  const a = el('a', label);
  if (/^https:\/\/kind\.krx\.co\.kr\//.test(url || '')) {a.href = url; a.target = '_blank'; a.rel = 'noopener';}
  return a;
}
export function csvText(rows, date) {
  const quote = v => { let t = String(v ?? ''); if (/^[=+@-]/.test(t)) t = "'" + t; return `"${t.replaceAll('"', '""')}"`; };
  return '\ufeff' + [['누계 조회일', '기업·주식종류', '시장', '신고일', '시작일', '종료일', '예정금액(원)', '체결누계(원)', '금액진행률(%)', '신고수량(주)', '체결누계(주)', '수량진행률(%)', '원문'], ...rows.map(r => [date, r.corp_name, r.market, r.declared_date, r.start_date, r.end_date, r.planned_amount_krw, r.executed_amount_krw, progress(r), r.planned_shares, r.executed_shares, progress(r, 'shares'), r.decision_url])].map(row => row.map(quote).join(',')).join('\r\n');
}
export function render(doc, ratios) {
  const byCode = new Map((ratios?.rows || []).map(r => [r.code, r]));
  const root = el('section', null, 'bb-root');
  const date = new Intl.DateTimeFormat('sv-SE', {timeZone: 'Asia/Seoul'}).format(new Date());
  const c = doc.coverage;
  root.append(el('p', '공시한 자사주 매입 계획이 실제로 얼마나 집행됐는지 확인합니다. 한국거래소에 보고된 직접취득 체결 누계를 기준으로 표시합니다.', 'bb-intro'));
  root.append(el('p', `KIND 누계 조회 ${doc.updated.replace('T', ' ').slice(0, 16)} KST · 신고일 ${c.from_date} ~ ${c.through_date} · ${c.declarations}건`, 'bb-meta'));
  if (doc.fetched < date) root.append(el('p', `최근 수집일은 ${doc.fetched}입니다. 아래 수치는 해당 조회 시점의 누계이며 실시간 데이터가 아닙니다.`, 'bb-notice'));
  const summary = el('div', null, 'bb-summary'); root.append(summary);
  const controls = el('div', null, 'bb-controls');
  const select = (label, values) => {
    const holder = el('label'); holder.append(el('span', label)); const n = el('select'); n.setAttribute('aria-label', label);
    values.forEach(([v, t]) => {const o = el('option', t); o.value = v; n.append(o);}); holder.append(n); controls.append(holder); return n;
  };
  const view = select('진행 상태', [['active', '진행 중 · 시작 전'], ['reached', '목표 근접/도달'], ['ended', '예정기간 종료'], ['all', '전체']]);
  const market = select('시장', [['', '전체 시장'], ['코스피', '코스피'], ['코스닥', '코스닥'], ['코넥스', '코넥스']]);
  const sort = select('정렬', [['planned', '공시 예정금액순'], ['executed', '실제 매입금액순'], ['remaining', '미집행 예정금액순'], ['progress', '진행률순'], ['deadline', '종료 임박순'], ['recent', '최근 신고순']]);
  const basis = select('진행률 기준', [['amount', '금액 기준'], ['shares', '수량 기준']]);
  const searchLabel = el('label', null, 'bb-search'); searchLabel.append(el('span', '기업·목적 검색'));
  const query = el('input'); query.type = 'search'; query.placeholder = '기업명 또는 취득 목적'; query.setAttribute('aria-label', '기업·목적 검색'); searchLabel.append(query); controls.append(searchLabel);
  const focus = location.hash.match(/^#\/buybacks\/([0-9A-Z]{5})0$/)?.[1];
  if (focus) {view.value = 'all'; query.value = focus;}
  const csv = el('button', 'CSV 내려받기'); csv.type = 'button'; controls.append(csv);
  const count = el('p', '', 'bb-meta'); count.setAttribute('aria-live', 'polite');
  const list = el('div', null, 'bb-list'); const pager = el('div', null, 'bb-pager');
  const prev = el('button', '이전'), next = el('button', '다음'), pageText = el('span'); prev.type = next.type = 'button'; pager.append(prev, pageText, next);
  root.append(controls, count, list, pager);
  const criteria = el('details', null, 'bb-criteria'); criteria.append(el('summary', '집계 기준과 데이터 범위'));
  for (const line of [
    '직접취득 신고만 표시합니다. 신탁계약·스톡옵션·자사주 처분은 포함하지 않습니다. 신고일 기준 최근 190일을 조회하며, 그 이전에 시작한 건은 포함되지 않을 수 있습니다.',
    '금액 진행률 = 실제 체결금액 누계 ÷ 취득예정금액. 수량 진행률 = 실제 체결수량 누계 ÷ 신고수량. 주가가 달라지면 두 진행률은 다를 수 있고 100%를 넘을 수 있습니다.',
    '기본 목록에서는 금액 99.9% 이상 또는 수량 100% 이상인 건을 목표 근접/도달로 따로 보여 줍니다. 이는 공식 취득 완료나 소각을 뜻하지 않습니다. 예정기간 종료도 완료 확인과 다릅니다.',
    'KIND 신고내역의 누계가 원천입니다. 개별 누계의 최종 체결일은 이 화면에서 제공되지 않아 조회 시각을 표시합니다. 매매 신청 수량을 체결 수량으로 계산하지 않습니다.',
    `예정금액은 동일 공시회사·취득기간·신고수량이 일치하는 최신 결정 원문만 연결합니다. ${c.decision_unmatched}건은 정확히 연결되지 않아 예정금액·금액 진행률을 미확인으로 표시합니다.`,
    '보통주·우선주와 같은 회사의 다른 취득 계획은 별개 행입니다. 전체 매입금액은 조회된 행들의 합계이며 국내 전체 자사주 매입액을 뜻하지 않습니다. 장외취득도 직접취득 신고에 있으면 포함됩니다.',
    '자동 수집: 한국시간 매일 08:20·18:40. 거래소 반영 지연이나 수집 실패가 있으면 마지막 정상 데이터를 유지합니다.',
  ]) criteria.append(el('p', line));
  criteria.append(sourceLink(doc.source.url, doc.source.name)); root.append(criteria);
  let rows = [], page = 0; const pageSize = 20;
  function draw() {
    rows = selectRows(doc, {query: query.value, market: market.value, view: view.value, sort: sort.value, basis: basis.value, date});
    page = Math.min(page, Math.max(0, Math.ceil(rows.length / pageSize) - 1));
    list.replaceChildren(); summary.replaceChildren();
    const sum = key => rows.reduce((a, r) => a + (r[key] ?? 0), 0);
    const matched = rows.filter(r => r.planned_amount_krw != null && r.executed_amount_krw != null);
    const planned = matched.reduce((a, r) => a + r.planned_amount_krw, 0), executed = matched.reduce((a, r) => a + r.executed_amount_krw, 0);
    for (const [label, value, note] of [['조회 계획', `${rows.length}건`, `${new Set(rows.map(r => r.issuer_id)).size}개 공시회사`], ['실제 매입 누계', money(sum('executed_amount_krw')), '현재 필터의 모든 건'], ['공시 예정금액', money(planned), `금액 확인 ${matched.length}건 합계`], ['금액 집행률', planned ? `${(100 * executed / planned).toFixed(1)}%` : '미확인', '예정금액 연결 건끼리 합산']]) {
      const card = el('div', null, 'bb-stat'); card.append(el('span', label), el('strong', value), el('small', note)); summary.append(card);
    }
    count.textContent = `${rows.length}건 · ${view.selectedOptions[0].textContent} · ${basis.selectedOptions[0].textContent} 진행률 · 100% 초과 수치는 그대로 표시`;
    if (!rows.length) list.append(el('p', '조건에 맞는 취득 신고가 없습니다.', 'bb-empty'));
    rows.slice(page * pageSize, (page + 1) * pageSize).forEach((r, i) => {
      const card = el('article', null, 'bb-card'); const header = el('div', null, 'bb-card-head');
      const title = el('h3', `${page * pageSize + i + 1}. ${r.corp_name}`); title.append(el('span', r.market, 'bb-market'));
      const left = Math.ceil((Date.parse(r.end_date + 'T00:00:00Z') - Date.parse(date + 'T00:00:00Z')) / 864e5);
      const timing = el('span', `${r.start_date} ~ ${r.end_date} · ${left > 0 ? `D-${left}` : left === 0 ? 'D-day' : '기간 종료'}`, 'bb-timing'); header.append(title, timing); card.append(header);
      const stock = byCode.get(r.issuer_id + '0');
      if (stock) {
        const info = el('div', null, 'bb-meta');
        const href = el('a', '자사주비율 보기');
        href.href = '#/capital_market/treasury_ratio/' + stock.code;
        info.append(href);
        if (stock.cancelled) info.append(' · 정기보고서 이후 보통주 소각 ' + shares(stock.cancelled) + ' (회사 전체)');
        card.append(info);
      }
      const p = progress(r, basis.value); const bar = el('div', null, 'bb-track');
      const fill = el('div', null, 'bb-fill'); fill.style.width = `${p == null ? 0 : Math.min(100, Math.max(0, p))}%`; bar.append(fill);
      bar.setAttribute('role', 'meter'); bar.setAttribute('aria-label', `${r.corp_name} ${basis.selectedOptions[0].textContent} 진행률`); bar.setAttribute('aria-valuemin', '0'); bar.setAttribute('aria-valuemax', String(Math.max(100, p || 0))); if (p != null) bar.setAttribute('aria-valuenow', String(p)); bar.setAttribute('aria-valuetext', p == null ? '미확인' : `${p.toFixed(2)}%`);
      const numbers = el('div', null, 'bb-numbers'); numbers.append(el('strong', p == null ? '미확인' : `${p.toFixed(1)}%`, 'bb-percent'), el('span', `실제 매입 ${money(r.executed_amount_krw)} / 공시 예정 ${money(r.planned_amount_krw)}`));
      card.append(bar, numbers, el('p', `${shares(r.executed_shares)} / 신고 ${shares(r.planned_shares)} · 수량 ${progress(r, 'shares')?.toFixed(1) ?? '미확인'}%`, 'bb-shares'));
      const detail = el('details'); detail.append(el('summary', `신고 ${r.declared_date} · ${statuses[status(r, date)]} · 상세/원문`));
      const dl = el('dl');
      for (const [k, v] of [['취득목적', r.purpose || '결정 원문 연결 미확인'], ['취득방법', r.acquisition_method || '미확인'], ['예정금액 연결', r.plan_status === 'matched' ? '회사·기간·수량 일치 확인' : '미확인 · 금액 진행률 제외'], ['실제 누계 조회', doc.updated.replace('T', ' ').slice(0, 16) + ' KST'], ['체결금액(원)', r.executed_amount_krw?.toLocaleString('ko-KR') ?? '미확인'], ['취득예정금액(원)', r.planned_amount_krw?.toLocaleString('ko-KR') ?? '미확인']]) dl.append(el('dt', k), el('dd', v));
      detail.append(dl); if (r.decision_url) detail.append(sourceLink(r.decision_url, '최신 결정 공시'), document.createTextNode(' · ')); detail.append(sourceLink(doc.source.url, 'KIND 신고·체결 누계')); card.append(detail); list.append(card);
    });
    prev.disabled = page === 0; next.disabled = (page + 1) * pageSize >= rows.length; pageText.textContent = `${page + 1} / ${Math.max(1, Math.ceil(rows.length / pageSize))}`;
  }
  for (const n of [view, market, sort, basis, query]) n.addEventListener(n === query ? 'input' : 'change', () => {page = 0; draw();});
  prev.onclick = () => {page--; draw(); list.scrollIntoView({block: 'start'});}; next.onclick = () => {page++; draw(); list.scrollIntoView({block: 'start'});};
  csv.onclick = () => {const url = URL.createObjectURL(new Blob([csvText(rows, doc.fetched)], {type: 'text/csv;charset=utf-8'})); const a = el('a'); a.href = url; a.download = `buybacks-${doc.fetched}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);};
  draw(); return root;
}
