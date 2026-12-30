/* 수주 갱신 버튼: GitHub Actions(update-data.yml)를 workflow_dispatch로 원격 실행하고
   완료까지 상태를 폴링한 뒤 대시보드 데이터를 다시 불러온다.

   정적 사이트라 서버가 없으므로, 실행 권한은 사용자의 GitHub PAT(브라우저 localStorage에만
   저장, 리포엔 안 올라감)로 GitHub REST API를 직접 호출해 얻는다. */
"use strict";

const REPO = (window.dashboard && window.dashboard.GH_REPO) || "Loong-kid/industry-dashboard";
const WORKFLOW = "update-data.yml";

// 같은 workflow가 전부 갱신하지만, 라벨/신선도 확인 대상은 현재 탭에 맞춘다.
const REFRESH_TARGETS = {
  bio: { file: "data/bio/state.json", label: "임상 3상 갱신", workflow: "update-bio.yml" },
  national_budget: { file: "data/national-budget/index.json", label: "국가예산 갱신", workflow: "update-national-budget.yml" },
  movies: { file: "data/movies/release_index.json", label: "영화 데이터 갱신", workflow: "update-movies.yml" },
  vrar: { file: "data/vrar/state.json", label: "VR/AR 실적 갱신", workflow: "update-vrar.yml" },
  entertainment: { file: "data/entertainment/state.json", label: "엔터 실적 갱신", workflow: "update-entertainment.yml" },
  cosmetics: { file: "data/cosmetics/state.json", label: "화장품 실적 갱신", workflow: "update-cosmetics.yml" },
  solar: { file: "data/solar/state.json", label: "태양광 실적 갱신", workflow: "update-solar.yml" },
  bitcoin: { file: "data/bitcoin/state.json", label: "비트코인 데이터 갱신", workflow: "update-bitcoin.yml" },
  drone: { file: "data/drone/state.json", label: "드론 데이터 갱신", workflow: "update-drone.yml" },
  quantum: { file: "data/quantum/state.json", label: "양자 실적 갱신", workflow: "update-quantum.yml" },
  shipbuilding: { file: "data/shipbuilding/korea_orders.json", label: "수주 갱신" },
  institution: { file: "data/institution/major_holdings.json", label: "수급 갱신" },
  gifts: { file: "data/gifts/gift_plans.json", label: "증여 / 계획 갱신" },
  buybacks: { file: "data/buybacks/tracker.json", label: "자사주 매입 갱신", workflow: "update-buybacks.yml" },
  cycles: { file: "data/cycles/history.json", label: "사이클 갱신", workflow: "update-cycles.yml" },
  expansion: { file: "data/expansion/investments.json", label: "증설 투자 갱신", workflow: "update-expansion.yml" },
  semicon: { file: "data/semicon/blank_semi_amount.json", label: "무역통계 갱신" },
  ppi: { file: "data/ppi/catalog.json", label: "PPI 갱신", workflow: "update-ppi.yml" },
  offshore: { file: "data/offshore/offshore_fleet.json", label: "시추 지표 갱신", workflow: "update-offshore.yml" },
  oil: { file: "data/oil/state.json", label: "원유 실적 확인", workflow: "update-oil.yml" },
  games: { file: "data/games/mobile.json", label: "게임 데이터 갱신", workflow: "update-games.yml" },
  natgas: { file: "data/natgas/ng_prices.json", label: "천연가스 갱신", workflow: "update-natgas.yml" },
  telecom: { file: "data/telecom/state.json", label: "통신 실적 갱신", workflow: "update-telecom.yml" },
};
const DEFAULT_TARGET = { file: "data/shipbuilding/korea_orders.json", label: "데이터 갱신" };
function currentTarget() {
  const id = window.dashboard && window.dashboard.state && window.dashboard.state.industry && window.dashboard.state.industry.id;
  const subtab = window.dashboard?.state?.subtab;
  if (id === "capital_market" && subtab === "treasury_ratio") return {file: "data/capital_market/treasury_ratio.json", label: "자사주비율 갱신", workflow: "update-buybacks.yml"};
  if (id === "capital_market" && subtab === "preferred") return {file: "data/capital_market/preferred.json", label: "우선주 괴리율 갱신", workflow: "update-capital-market.yml"};
  if (id === "capital_market" && subtab === "parent_ratio") return {file: "data/capital_market/parent_ratio.json", label: "모회사·자회사 비율 갱신", workflow: "update-capital-market.yml"};
  if (id === "capital_market") return {file: "data/capital_market/watchlist.json", label: subtab === "succession" ? "상속·승계 종목 시세 갱신" : "지주사·저PBR 갱신", workflow: "update-capital-market.yml"};
  if (id === "commodities" && subtab === "gold") return {file: "data/commodities/gold_quote_gdx.json", label: "금 시장 지표·주가 갱신", workflow: "update-gold-market.yml"};
  if (id === "bitcoin" && subtab === "onchain") return {file: "data/bitcoin/onchain_summary.json", label: "비트코인 온체인 갱신", workflow: "update-bitcoin.yml"};
  if (id === "bitcoin" && subtab === "protocol") return {file: "data/bitcoin/protocol_updates.json", label: "프로토콜 갱신", workflow: "update-bitcoin-protocol.yml"};
  if (id === "bitcoin" && subtab === "sovereign") return {file: "data/bitcoin/el_salvador_btc_reserve.json", label: "국가 보유량 갱신", workflow: "update-bitcoin.yml"};
  if (id === "bitcoin" && subtab === "platforms") return {file: "data/bitcoin/circle_usdc_current.json", label: "거래소·스테이블코인 갱신", workflow: "update-bitcoin.yml"};
  if (id === "shipbuilding" && ["builders", "japan", "china"].includes(subtab)) return {file: "data/shipbuilding/shipbuilding_price_index.json", label: "조선 주가 갱신", workflow: "update-shipbuilding-prices.yml"};
  if (id === "datacenter" && subtab === "korea" && window.dashboard.state.datacenterKoreaView === "gnc") return {file: "data/datacenter/gnc_disclosures.json", label: "지엔씨에너지 갱신", workflow: "update-gnc-energy.yml"};
  if (id === "momentum") return {file: subtab === "kr" ? "data/momentum/momentum_kr.json" : "data/momentum/momentum_us.json", label: "모멘텀 갱신", workflow: "update-momentum.yml"};
  if (id === "solar" && subtab === "market") return {file: "data/energy-market/eia_solar_small_scale_capacity.json", label: "태양광 시장 갱신", workflow: "update-energy-market.yml"};
  if (id === "semicon" && subtab === "materials_overview") return {file: "data/semicon/valuation/valuation_index.json", label: "기업 주가 확인", workflow: "update-semicon-valuation.yml"};
  if (id === "macro" && subtab === "us_treasury") return {file: "data/us-treasury/state.json", label: "미국 국채 갱신", workflow: "update-us-treasury.yml"};
  if (id === "macro" && subtab === "corporate_bonds") return {file: "data/macro/corporate_issuance.json", label: "회사채 갱신", workflow: "update-corporate-bonds.yml"};
  if (id === "housing" && subtab === "us") {
    const views = {
      prices: {file: "data/housing/prices.json"},
      inventory: {file: "data/housing/inventory.json"},
      metros: {file: "data/housing/metro_heat.json"},
      permits: {file: "data/housing/permits.json"},
    };
    return {file: "data/macro/housing_sales.json", label: "미국 주택 갱신", workflow: "update-us-housing.yml",
      ...views[window.dashboard.state.housingView]};
  }
  if (id === "power" && subtab === "capacity_auctions") return {file: "data/power/capacity_auctions.json", label: "용량 경매 갱신", workflow: "update-capacity-auctions.yml"};
  if (id === "datacenter" && subtab === "us") return window.dashboard?.state?.datacenterView === "neocloud"
    ? {file: "data/datacenter/us_neocloud_state.json", label: "네오클라우드 갱신", workflow: "update-neocloud.yml"}
    : {file: "data/datacenter/us_hyperscalers_state.json", label: "하이퍼스케일러 갱신", workflow: "update-us-datacenter.yml"};
  if ((id === "natgas" && subtab?.startsWith("containment")) || (id === "shipbuilding" && subtab === "containment")) return {file: "data/natgas/containment_state.json", label: "보냉재 갱신", workflow: "update-lng-containment.yml"};
  if (id === "shipping" && subtab !== "market") return {file: "data/shipping/valuation/shipping_valuation_index.json", label: "해운사 실적·주가 갱신", workflow: "update-shipping-companies.yml"};
  if (id === "shipbuilding" && ["engines", "engine_parts", "aftermarket"].includes(subtab)) return {file: "data/shipbuilding/equipment_state.json", label: "기자재 실적 갱신", workflow: "update-shipbuilding-equipment.yml"};
  if (id === "oil" && subtab === "offshore" && window.dashboard?.state?.oilOffshoreView === "valuations") return {file: "data/offshore/valuation/offshore_valuation_index.json", label: "시추 주가·밴드 갱신", workflow: "update-offshore-valuation.yml"};
  if (id === "oil" && subtab === "offshore") return REFRESH_TARGETS.offshore;
  if (id === "oil" && subtab === "coal") return {file: "data/coal/status.json", label: "석탄 데이터 갱신", workflow: "update-coal.yml"};
  if (id === "oil" && ["market", "futures", "inventories"].includes(subtab)) return {file: "data/oil-market/status.json", label: "원유 시장 데이터 갱신", workflow: "update-oil-market.yml"};
  if (id === "oil" && subtab === "refining" && window.dashboard?.state?.oilRefiningView === "market") return {file: "data/oil-market/status.json", label: "정유 시황 갱신", workflow: "update-oil-market.yml"};
  if (id === "oil" && subtab === "refining") return {file: "data/oil/refining_state.json", label: "정유 실적 확인", workflow: "update-refining.yml"};
  if (id === "natgas" && subtab === "midstream" && window.dashboard?.state?.natgasView === "compression") return {file: "data/natgas/company_aroc_revenue.json", label: "압축기 실적 확인", workflow: "update-natgas.yml"};
  if (id === "natgas" && subtab === "midstream") return {file: "data/natgas/company_kmi_revenue.json", label: "미드스트림 실적 확인", workflow: "update-natgas.yml"};
  if (id === "semicon" && subtab === "cpu") return {file: "data/semicon/company_intel_revenue.json", label: "CPU 실적 갱신", workflow: "update-cpu.yml"};
  if (id === "semicon" && subtab === "power_semicon") return {file: "data/semicon/valuation/valuation_index.json", label: "전력반도체 주가·밴드 갱신", workflow: "update-semicon-valuation.yml"};
  if (id === "semicon" && subtab === "cleaning_summary") return {file: "data/semicon/cleaning_state.json", label: "세정 실적 확인", workflow: "update-semicon-cleaning.yml"};
  if (id === "semicon" && subtab === "cleanroom_summary") return {file: "data/semicon/cleanroom_state.json", label: "클린룸·공조 실적 확인", workflow: "update-cleanroom.yml"};
  if (id === "semicon" && ["process_chemicals", "specialty_gases", "test_components", "package_substrates", "equipment_infrastructure", "plasma_components", "pcb_boards"].includes(subtab)) return {file: "data/semicon/supplychain_state.json", label: "국내 소부장 실적 확인", workflow: "update-semicon-supplychain.yml"};
  if (id === "semicon" && subtab?.startsWith("osat_")) return {file: "data/semicon/osat_state.json", label: "패키징·테스트 실적 확인", workflow: "update-semicon-osat.yml"};
  if (id === "semicon" && subtab?.startsWith("equipment_")) return {file: "data/semicon/company_lam_revenue.json", label: "장비 실적 확인", workflow: "update-equipment.yml"};
  if (id === "semicon" && subtab === "wafer") return {file: "data/semicon/wafer_globalwafers_monthly.json", label: "월 매출 갱신"};
  if (id === "institution" && subtab === "us_managers") return {file: "data/institution/us_managers.json", label: "미국 운용사 갱신"};
  if (id === "institution" && subtab === "hedge_funds") return {file: "data/institution/hf_returns_composite.json", label: "헤지펀드 지표 갱신"};
  return REFRESH_TARGETS[id] || DEFAULT_TARGET;
}
const PAT_KEY = "gh_pat";
const API = "https://api.github.com";

const $ = (id) => document.getElementById(id);
const getPat = () => localStorage.getItem(PAT_KEY) || "";
const setPat = (v) => (v ? localStorage.setItem(PAT_KEY, v) : localStorage.removeItem(PAT_KEY));

function ghHeaders() {
  return {
    Authorization: `Bearer ${getPat()}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
  };
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ── 버튼 상태 ────────────────────────────────────────────────────
let busy = false;
function setBtn(state, text) {
  const btn = $("refresh-btn");
  const label = $("refresh-label");
  btn.classList.remove("is-loading", "is-ok", "is-err");
  if (state) btn.classList.add(state);
  if (text) label.textContent = text;
  btn.disabled = state === "is-loading";
}

// ── GitHub API 흐름 ──────────────────────────────────────────────
async function dispatchWorkflow(workflow = WORKFLOW) {
  const res = await fetch(`${API}/repos/${REPO}/actions/workflows/${workflow}/dispatches`, {
    method: "POST",
    headers: ghHeaders(),
    body: JSON.stringify({ ref: "main" }),
  });
  if (res.status === 204) return true;
  if (res.status === 401 || res.status === 403) throw new Error("AUTH");
  const body = await res.text();
  throw new Error(`dispatch 실패 (${res.status}): ${body.slice(0, 120)}`);
}

async function findRun(sinceMs, workflow = WORKFLOW) {
  // dispatch 이후 생성된 최신 workflow_dispatch 런을 찾음
  const res = await fetch(
    `${API}/repos/${REPO}/actions/workflows/${workflow}/runs?event=workflow_dispatch&per_page=5`,
    { headers: ghHeaders() }
  );
  if (!res.ok) return null;
  const data = await res.json();
  const runs = (data.workflow_runs || []).filter((r) => new Date(r.created_at).getTime() >= sinceMs - 60000);
  return runs.sort((a, b) => b.id - a.id)[0] || null;
}

async function waitForRun(run) {
  // status: queued | in_progress | completed / conclusion: success | failure | ...
  for (let i = 0; i < 360; i++) { // 최대 ~60분 (일일 수집은 17~40분 걸린다)
    const res = await fetch(`${API}/repos/${REPO}/actions/runs/${run.id}`, { headers: ghHeaders() });
    if (res.ok) {
      const r = await res.json();
      if (r.status === "completed") return r;
    }
    await sleep(10000);
  }
  return null;
}

// 새 값이 없어도 수집하면 fetched는 바뀐다. 둘 중 하나라도 바뀌면 반영된 것으로 본다.
const freshnessStamp = (j) => `${j.updated || ""}|${j.fetched_at || j.fetched || ""}`;

// 커밋 후 Pages 재배포까지 시간이 걸리므로, 대상 JSON의 갱신 표시가 바뀔 때까지 확인
async function waitForFreshData(prevUpdated, file) {
  for (let i = 0; i < 24; i++) { // 최대 ~2분
    try {
      const res = await fetch(`${file}?t=${Date.now()}`);
      if (res.ok) {
        const j = await res.json();
        if (freshnessStamp(j) !== prevUpdated) return true;
      }
    } catch (e) { /* 재시도 */ }
    await sleep(5000);
  }
  return false; // 타임아웃이어도 갱신 자체는 됐을 수 있음
}

async function currentUpdated(file) {
  try {
    const res = await fetch(`${file}?t=${Date.now()}`);
    if (res.ok) return freshnessStamp(await res.json());
  } catch (e) { /* noop */ }
  return "";
}

// ── 메인 클릭 핸들러 ─────────────────────────────────────────────
async function onRefresh() {
  if (busy) return;
  if (!getPat()) { openModal(); return; }
  busy = true;
  const target = currentTarget(); // 클릭 시점의 탭 기준으로 고정
  const started = Date.now();
  try {
    setBtn("is-loading", "실행 요청…");
    const prevUpdated = await currentUpdated(target.file);
    await dispatchWorkflow(target.workflow || WORKFLOW);

    setBtn("is-loading", "실행 대기…");
    let run = null;
    for (let i = 0; i < 12 && !run; i++) { await sleep(3000); run = await findRun(started, target.workflow || WORKFLOW); }
    if (!run) throw new Error("실행된 워크플로를 찾지 못함 (Actions 탭 확인)");

    setBtn("is-loading", "수집 중…");
    const done = await waitForRun(run);
    if (!done) throw new Error("시간 초과 — Actions 로그 확인");
    if (done.conclusion !== "success") {
      window._lastRunUrl = done.html_url;
      throw new Error(`실패(${done.conclusion})`);
    }

    setBtn("is-loading", "반영 대기…");
    await waitForFreshData(prevUpdated, target.file);
    await window.dashboard.reloadData();
    setBtn("is-ok", "갱신 완료 ✓");
    await sleep(3000);
    setBtn(null, target.label);
  } catch (e) {
    if (e.message === "AUTH") {
      setBtn("is-err", "토큰 오류");
      openModal("토큰이 유효하지 않거나 권한이 부족합니다 (Actions: Read and write 필요).");
    } else {
      setBtn("is-err", "실패");
      console.error(e);
      const url = window._lastRunUrl;
      $("refresh-btn").title = e.message + (url ? ` — ${url}` : "");
    }
    await sleep(4000);
    setBtn(null, target.label);
  } finally {
    busy = false;
  }
}

// ── PAT 설정 모달 ────────────────────────────────────────────────
function openModal(msg) {
  const owner = REPO.split("/")[0];
  $("pat-link").href = `https://github.com/settings/personal-access-tokens/new`;
  $("pat-input").value = getPat();
  $("pat-status").textContent = msg || "";
  $("pat-status").className = "modal-status" + (msg ? " err" : "");
  $("pat-modal").hidden = false;
  $("pat-input").focus();
}
function closeModal() { $("pat-modal").hidden = true; }

// 탭에 맞는 버튼 라벨 (app.js renderIndustry / 해시 변경 시 호출)
function setRefreshLabel() {
  if (busy) return;
  const label = $("refresh-label");
  const target = currentTarget();
  if (label) label.textContent = target.label;
  if ($("refresh-btn")) $("refresh-btn").title = `${target.label} — GitHub Actions로 최신 데이터를 수집합니다.`;
}
window.setRefreshLabel = setRefreshLabel;

function initRefresh() {
  $("refresh-btn").addEventListener("click", onRefresh);
  window.addEventListener("hashchange", setRefreshLabel);
  setRefreshLabel();
  $("settings-btn").addEventListener("click", () => openModal());
  $("pat-cancel").addEventListener("click", closeModal);
  $("pat-modal").addEventListener("click", (e) => { if (e.target.id === "pat-modal") closeModal(); });
  $("pat-save").addEventListener("click", () => {
    const v = $("pat-input").value.trim();
    setPat(v);
    $("pat-status").textContent = v ? `저장됨 — 이제 '${currentTarget().label}'을 누르세요.` : "토큰이 비었습니다.";
    $("pat-status").className = "modal-status ok";
    if (v) setTimeout(closeModal, 900);
  });
  $("pat-clear").addEventListener("click", () => {
    setPat("");
    $("pat-input").value = "";
    $("pat-status").textContent = "토큰을 삭제했습니다.";
    $("pat-status").className = "modal-status";
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initRefresh);
} else {
  initRefresh();
}
