"use strict";

function renderGoldMiners(doc) {
  const card = document.createElement("section");
  card.className = "card gold-miners";
  const number = new Intl.NumberFormat("ko-KR", {maximumFractionDigits: 1});
  const rows = [...doc.companies].sort((a, b) => b.gold_revenue_usd_m - a.gold_revenue_usd_m);
  const esc = escapeHtml;
  card.innerHTML = `
    <div class="card-head">
      <h3 class="card-name" id="gold-miners-caption">${esc(doc.name)}</h3>
      <span class="card-freq">${esc(doc.updated.slice(0, 4))} 회계연도</span>
    </div>
    <p class="gold-miners-note">금 매출 비중 85% 이상인 주요 미국 상장 광산사 6곳을 금 매출액순으로 비교합니다.</p>
    <p class="gold-miners-scroll">표를 좌우로 스크롤하면 생산, 원가와 공시를 볼 수 있습니다.</p>
    <div class="order-table-wrap" tabindex="0" role="region" aria-labelledby="gold-miners-caption">
      <table>
        <colgroup><col class="gold-miners-company"><col class="gold-miners-sales"><col class="gold-miners-share"><col class="gold-miners-production"><col class="gold-miners-cost"><col><col class="gold-miners-sources"></colgroup>
        <thead><tr><th scope="col">기업</th><th scope="col">금 / 전체 매출 <small>백만 USD</small></th>
          <th scope="col">금 매출 비중</th><th scope="col">생산량 <small>천 트로이온스</small></th>
          <th scope="col">유지비용 AISC <small>USD/온스</small></th><th scope="col">주요 광산·사업</th><th scope="col">공시</th></tr></thead>
        <tbody>${rows.map(company => `<tr>
          <th scope="row">${esc(company.name)}<small>NYSE · ${esc(company.ticker)}</small></th>
          <td>${number.format(company.gold_revenue_usd_m)}<small>/ ${number.format(company.total_revenue_usd_m)}</small></td>
          <td>${(100 * company.gold_revenue_usd_m / company.total_revenue_usd_m).toFixed(1)}%</td>
          <td>${number.format(company.production_koz)}<small>${esc(company.production_basis)}</small></td>
          <td>${number.format(company.aisc_usd_oz)}<small>${esc(company.aisc_basis)}</small></td>
          <td class="gold-miners-operations">${esc(company.operations)}</td>
          <td>${company.sources.filter(([, url]) => url.startsWith("https://")).map(([label, url]) =>
            `<a href="${esc(url)}" target="_blank" rel="noopener" aria-label="${esc(company.name)} ${esc(label)} 공시">${esc(label)}</a>`).join("")}</td>
        </tr>`).join("")}</tbody>
      </table>
    </div>
    <p class="gold-miners-note">금 매출 비중은 연간 공시의 금 매출 ÷ 전체 매출입니다. AISC는 광산 운영을 유지하는 데 드는 원가로, 각 회사의 지분·부산물·금 환산 기준은 표에 표시했습니다.</p>`;
  return card;
}
