"use strict";

function renderMinePortfolios(doc) {
  const card = document.createElement("section");
  card.className = "card mine-portfolios";
  const esc = escapeHtml;
  const format = new Intl.NumberFormat("ko-KR", {maximumFractionDigits: 4});
  const statuses = {operating:"가동", ramp_up:"가동·증산", construction:"건설", development:"개발",
    suspended:"휴광·중단", closed:"폐광", exited:"보유 종료", unconfirmed:"상태 미확인"};
  const companies = new Map(doc.companies.map(company => [company.ticker, company.name]));
  const choice = rows => rows.map(([value, label]) => `<option value="${esc(value)}">${esc(label)}</option>`).join("");
  const references = (ids, label) => [...new Set(ids)].map((id, i) => {
    const source = doc.sources[id];
    if (!source?.url.startsWith("https://")) return "";
    return `<a href="${esc(source.url)}" target="_blank" rel="noopener" title="${esc(source.title)}"
       aria-label="${esc(label)} 원문 · ${esc(source.title)}">원문${i ? " " + (i + 1) : ""}</a>`;
  }).join(" ");
  const metric = (fact, label) => fact ? `<span class="portfolio-value"${fact.locator ? ` title="${esc(fact.locator)}"` : ""}>${format.format(fact.value)} ${esc(fact.unit)}</span>
    <small>${esc(fact.basis)}</small>
    <small>${esc(fact.date)} · ${references(fact.sources, label)}</small>` : '<span class="portfolio-muted">공시값 미확인</span>';
  const caption = `${doc.id}-caption`;
  card.innerHTML = `
    <div class="card-head"><h3 class="card-name" id="${esc(caption)}">${esc(doc.name)}</h3>
      <span class="card-freq">자료 검토 ${esc(doc.updated)}</span></div>
    <p class="portfolio-note">기업이 공시한 광산·광산군과 주요 개발 자산을 표시합니다. 연간 생산량은 2025년 중심이며, 지분과 매장량 기준일은 행마다 표시합니다.</p>
    <div class="portfolio-filters">
      <label>기업<select class="portfolio-company" aria-label="기업">${choice([["","전체 기업"], ...companies])}</select></label>
      <label>상태<select class="portfolio-status" aria-label="상태">${choice([["","전체 상태"], ...Object.entries(statuses).filter(([key]) => doc.rows.some(row => row.status === key))])}</select></label>
      <label>광산·국가 검색<input type="search" placeholder="${doc.metal === "gold" ? "Detour Lake, 캐나다" : "Morenci, 미국"}"></label>
    </div>
    <p class="portfolio-count" aria-live="polite"></p>
    <div class="order-table-wrap" tabindex="0" role="region" aria-labelledby="${esc(caption)}">
      <table>
        <thead><tr><th scope="col">광산·광산군</th><th scope="col">기업</th><th scope="col">국가·상태</th>
          <th scope="col">보유 지분</th><th scope="col">연간 생산량</th><th scope="col">P&amp;P 매장량</th><th scope="col">공시 범위·비고</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
    <p class="portfolio-note">P&amp;P는 경제성을 검토한 확정·추정 매장량입니다. 공동 보유 광산은 기업별로 표시하며,
      광산 전체와 지분 귀속 수치는 공시 기준을 따릅니다. 금 환산량(GEO), 원광 중량, 함유·회수 가능 금속량은 표에서 구분합니다.</p>`;
  const company = card.querySelector(".portfolio-company");
  const status = card.querySelector(".portfolio-status");
  const search = card.querySelector('input[type="search"]');
  const count = card.querySelector(".portfolio-count");
  const body = card.querySelector("tbody");
  function draw() {
    const query = search.value.trim().toLocaleLowerCase("ko");
    const rows = doc.rows.filter(row => (!company.value || row.company === company.value)
      && (!status.value || row.status === status.value)
      && `${row.name} ${row.country} ${row.company} ${companies.get(row.company)} ${row.note || ""}`.toLocaleLowerCase("ko").includes(query));
    count.textContent = `${rows.length} / ${doc.rows.length}개 항목 · 표를 좌우로 스크롤해 출처를 확인할 수 있습니다.`;
    body.innerHTML = rows.length ? rows.map(row => `<tr data-mine="${esc(row.id)}" data-company="${esc(row.company)}">
      <th scope="row">${esc(row.name)}</th>
      <td>${esc(companies.get(row.company))}<small>${esc(row.company)}</small></td>
      <td>${esc(row.country)}<small>${esc(statuses[row.status])}${row.status_date ? " · " + esc(row.status_date) : ""}</small></td>
      <td>${row.stake == null ? "별도 표기" : format.format(row.stake) + "%"}<small>${esc(row.stake_note || row.ownership_date)}</small></td>
      <td>${metric(row.production, `${row.name} 생산량`)}${row.production_extra ? `<div class="portfolio-extra">${metric(row.production_extra, `${row.name} 추가 생산량`)}</div>` : ""}</td>
      <td>${metric(row.reserves, `${row.name} 매장량`)}${row.reserves_extra ? `<div class="portfolio-extra">${metric(row.reserves_extra, `${row.name} 귀속 매장량`)}</div>` : ""}</td>
      <td class="portfolio-row-note">${esc(row.note || "")}
        <small>${references(row.sources, `${row.name} 소유·운영`)}</small></td>
    </tr>`).join("") : '<tr><td colspan="7">조건에 맞는 광산이 없습니다.</td></tr>';
  }
  company.addEventListener("change", draw);
  status.addEventListener("change", draw);
  search.addEventListener("input", draw);
  draw();
  return card;
}
