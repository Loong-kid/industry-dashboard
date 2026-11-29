/* Head-to-head matrix for one process (전공정 세부): rows = application groups, columns = makers.
   Reads the same official-spec doc as the detail table below it (rows[].reviews, groups, company_order, countries). */
const value = (row, key) => row.reviews?.[key]?.value || '';

const depositionGroups = {
  'ALD·PEALD 유전막': '유전막',
  '금속 CVD·ALD (W·Mo·Ti/TiN)': '금속 박막',
  'LPCVD·배치 퍼니스': '퍼니스·배치 증착',
};

export function filterProcessFamily(doc, family) {
  const rows = doc.rows.filter(row => row.process_families?.includes(family))
    .map(row => ({...row, group: depositionGroups[row.group] || row.group}));
  const groupsInView = new Set(rows.map(row => row.group));
  const companiesInView = new Set(rows.map(row => row.company));
  const sourceIDs = new Set(rows.flatMap(row => Object.values(row.reviews).map(review => review.source)));
  return {
    ...doc,
    rows,
    groups: doc.groups.map(group => depositionGroups[group] || group).filter(group => groupsInView.has(group)),
    company_order: doc.company_order.filter(company => companiesInView.has(company)),
    sources: Object.fromEntries(Object.entries(doc.sources).filter(([id]) => sourceIDs.has(id))),
    name: `${family} 장비 · 업체별 비교`,
    short_name: `${family} 장비`,
    evidence_summary: `${companiesInView.size}개 업체 · ${rows.length}개 장비 · 제조사 공식 자료`,
    evidence_text: '장비별 공정 방식과 사양은 셀과 상세 창에 연결한 제조사 원문에서 확인할 수 있습니다.',
    note: `제조사 자료에 ${family} 공정이 명시된 장비입니다. 여러 증착 공정을 지원하는 장비는 해당 탭에 각각 표시됩니다. 처리량과 출시일은 장비별 출처에서 확인할 수 있습니다.`,
  };
}

export function renderProcessMatrix(doc) {
  const card = document.createElement('div');
  card.className = 'card process-matrix';
  if (!doc) return card;
  card.dataset.processMatrix = doc.id;
  const esc = window.escapeHtml || (s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])));
  const groups = doc.groups || [...new Set(doc.rows.map(r => r.group))];
  const companies = doc.company_order || [...new Set(doc.rows.map(r => r.company))];
  const countries = doc.countries || {};
  const year = row => (value(row, 'launched').match(/^\d{4}/) || [''])[0];
  const status = row => value(row, 'status');
  const item = row => {
    const y = year(row), s = status(row), dev = s && s !== '판매 중';
    const tag = dev ? `<small class="process-matrix-tag">${esc(s.replace(/\s*\(.*\)$/, ''))}</small>` : y ? `<small>${esc(y)}</small>` : '<small class="process-matrix-none">출시 미확인</small>';
    const title = [value(row, 'method'), value(row, 'apps')].filter(Boolean).join(' · ');
    return `<li title="${esc(title)}"><span>${esc(row.name)}</span>${tag}</li>`;
  };
  const sortKey = row => year(row) || '0000';
  const cell = (group, company) => {
    const items = doc.rows.filter(r => r.group === group && r.company === company).sort((a, b) => sortKey(b).localeCompare(sortKey(a)));
    return items.length ? `<ul>${items.map(item).join('')}</ul>` : '<span class="process-matrix-empty" aria-label="없음">—</span>';
  };
  const counts = Object.fromEntries(companies.map(c => [c, doc.rows.filter(r => r.company === c).length]));
  card.innerHTML = `<div class="process-matrix-head"><div class="card-name">${esc(doc.short_name || doc.name)} · 업체별 대결표</div>
    <p>분야별 장비와 출시 연도입니다. 표를 좌우로 스크롤해 업체를 비교할 수 있습니다. 장비 이름에 마우스를 올리면 방식과 용도가 표시됩니다.</p></div>
    <div class="process-matrix-scroll" role="region" tabindex="0" aria-label="${esc(doc.short_name || doc.name)} 업체별 대결표 · 가로 스크롤">
    <table style="--process-matrix-makers: ${companies.length}">
    <colgroup><col class="process-matrix-area">${companies.map(() => '<col class="process-matrix-maker">').join('')}</colgroup>
    <thead><tr><th scope="col">분야</th>${companies.map(c => `<th scope="col"><span>${esc(c)}</span><small>${esc(countries[c] || '')} · ${counts[c]}개</small></th>`).join('')}</tr></thead>
    <tbody>${groups.map(g => `<tr><th scope="row">${esc(g)}</th>${companies.map(c => `<td>${cell(g, c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  return card;
}
