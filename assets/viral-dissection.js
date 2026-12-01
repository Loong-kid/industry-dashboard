/* 바이럴 해부: 등록부(manual/games/viral_games.json)의 정성 해부 + 수집 수치(리뷰 이력·유튜브)를 설계 요소별로 비교한다.
   해부 항목은 공개 자료 기반 판단이고, 수치는 대리 지표다. 게임 수가 적은 묶음은 경향으로만 읽는다. */
const prefs = {dim: "hooks", hook: "all", sort: "reviews"};
const store = id => `https://store.steampowered.com/app/${id}/`;
export const DIMENSIONS = [
  ["hooks", "도파민 요소"], ["players", "인원"], ["session", "한 판 길이"], ["progression", "성장 구조"], ["solo_fun", "혼자 할 때 재미"],
  ["depth", "콘텐츠 깊이"], ["updates", "출시 후 업데이트"], ["streamer_fit", "영상 유형"], ["scope", "개발 규모"], ["demo", "출시 전 데모·선공개"], ["year", "출시 연도"],
];

export function median(values){
  const v = values.filter(x => x != null && Number.isFinite(x)).sort((a,b) => a-b);
  if(!v.length) return null;
  const m = Math.floor(v.length/2);
  return v.length % 2 ? v[m] : (v[m-1]+v[m])/2;
}
// rows: [경과 개월, 월, 값, ...] — 첫 n개월(0~n-1) 비중. 아직 n개월이 안 지났으면 null.
export function frontShare(rows, n = 3){
  if(!rows?.length || rows.at(-1)[0] < n) return null;
  const total = rows.reduce((s, r) => s + r[2], 0);
  return total > 0 ? rows.filter(r => r[0] < n).reduce((s, r) => s + r[2], 0) / total * 100 : null;
}
// 최고 달 k개월 뒤 값 ÷ 최고 달 값.
export function afterPeak(rows, k = 3){
  if(!rows?.length) return null;
  const best = rows.reduce((a,b) => b[2] > a[2] ? b : a);
  const row = rows.find(r => r[0] === best[0] + k);
  return row && best[2] > 0 ? row[2] / best[2] * 100 : null;
}

// 첫 출시 달(YYYY-MM). 앞서 해보기 게임은 Steam 표기 출시일이 정식(1.0) 날짜라, 수집기의 launch(SteamCharts 첫 달)와
// 첫 리뷰 달 중 이른 쪽을 쓴다(SteamCharts는 첫 달을 놓치기도 함: Brotato 2022-09 앞서 해보기 → 첫 기록 2022-10).
export function launchMonth(app){
  const cands = [app?.launch, app?.release, app?.review_months?.[0]?.[0]].filter(Boolean).map(d => String(d).slice(0, 7));
  return cands.length ? cands.sort()[0] : null;
}
// 정식 출시 달 — 첫 출시보다 늦으면(앞서 해보기) 표시, 아니면 null.
export function fullReleaseMonth(app){
  const first = launchMonth(app), rel = app?.release ? String(app.release).slice(0, 7) : null;
  return rel && first && rel > first ? rel : null;
}
// 출시 달별 묶음(최근 달부터).
export function byLaunchMonth(rows){
  const m = new Map();
  for(const r of rows) if(r.launch){ if(!m.has(r.launch)) m.set(r.launch, []); m.get(r.launch).push(r); }
  return [...m.entries()].sort((a,b) => b[0].localeCompare(a[0])).map(([month, list]) => ({month, list}));
}

// 등록부 게임마다 수집 수치를 붙인다.
export function gameRows(registry, trends, youtube){
  const apps = trends?.apps || {}, yt = youtube?.games || {};
  return (registry?.games || []).map(g => {
    const app = apps[g.appid] || {}, y = yt[g.appid] || null;
    const lc = app.review_lifecycle || [];
    const reviews = app.reviews?.count ?? null;
    const launch = launchMonth(app);
    return {g, app, y, reviews, launch, year: launch ? launch.slice(0, 4) : null, fullRelease: fullReleaseMonth(app), front: frontShare(lc), fade3: afterPeak(lc, 3),
      viewsPerReview: y && reviews ? y.views_total / reviews : null,
      shortShare: y && y.views_total > 0 ? y.views_short / y.views_total * 100 : null,
      firstBigDay: y?.first_big?.day ?? null};
  });
}

const valuesOf = (row, dim) => dim === "hooks" ? row.g.hooks || [] : dim === "demo" ? [row.g.demo ? "있음" : "없음"] : dim === "year" ? [row.year ?? "확인 필요"] : [row.g[dim] ?? "확인 필요"];

// 설계 요소별 묶음. 도파민 요소처럼 한 게임이 여러 값을 가지면 각 묶음에 모두 들어간다.
export function groupRows(rows, dim, order = []){
  const groups = new Map();
  for(const row of rows) for(const key of valuesOf(row, dim)){
    if(!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  const rank = k => { const i = order.indexOf(k); return i < 0 ? 999 : i; };
  return [...groups.entries()].map(([key, list]) => ({key, n: list.length, list,
    front: median(list.map(r => r.front)), fade3: median(list.map(r => r.fade3)), vpr: median(list.map(r => r.viewsPerReview)),
    reviews: median(list.map(r => r.reviews)), short: median(list.map(r => r.shortShare)), bigDay: median(list.map(r => r.firstBigDay))}))
    .sort((a,b) => dim === "hooks" ? b.n - a.n || (a.front ?? 999) - (b.front ?? 999) : rank(a.key) - rank(b.key));
}

export function renderViralDissection(root, data, h){
  const {header, panel, table, stats, note, link, esc, num, compact, options, chart, on, palette, rerender} = h;
  const registry = data.viral_games, schema = registry?.schema || {};
  const hookLabel = id => (schema.hooks?.[id] || id).split(" — ")[0];
  const hookFull = id => schema.hooks?.[id] || id;
  const pct = v => v == null ? "—" : `${num(v, 0)}%`;
  const day = d => d == null ? "—" : d < 0 ? `${-d}일 전` : d === 0 ? "출시일" : `${d}일 뒤`;
  const rows = gameRows(registry, data.steam_trends, data.youtube_viral);
  const years = [...new Set(rows.map(r => r.year).filter(Boolean))].sort();
  const groups = groupRows(rows, prefs.dim, schema[prefs.dim] || (prefs.dim === "demo" ? ["있음", "없음"] : prefs.dim === "year" ? years : []));
  const label = key => prefs.dim === "hooks" ? hookLabel(key) : prefs.dim === "year" && /^\d{4}$/.test(key) ? `${key}년` : key;
  const ym = m => m ? `${m.slice(0, 4)}년 ${Number(m.slice(5, 7))}월` : "—";
  const monthsAgo = m => { if(!m || !data.steam_trends?.date) return null; const [y1, m1] = data.steam_trends.date.split("-").map(Number), [y0, m0] = m.split("-").map(Number); return (y1 - y0) * 12 + (m1 - m0); };
  const launchCell = r => r.launch ? `${esc(ym(r.launch))}${r.fullRelease ? `<small>앞서 해보기 · 정식 ${esc(ym(r.fullRelease))}</small>` : ""}${monthsAgo(r.launch) != null ? `<small>${num(monthsAgo(r.launch))}개월 전</small>` : ""}` : "—";
  const shown = rows.filter(r => prefs.hook === "all" || (r.g.hooks || []).includes(prefs.hook))
    .sort((a,b) => prefs.sort === "front" ? (a.front ?? 999) - (b.front ?? 999) : prefs.sort === "vpr" ? (a.viewsPerReview ?? 1e12) - (b.viewsPerReview ?? 1e12) : prefs.sort === "launch" ? (b.launch || "").localeCompare(a.launch || "") : (b.reviews ?? -1) - (a.reviews ?? -1));
  const wrap = text => `<span style="display:block;white-space:normal;text-align:left;min-width:260px;max-width:420px">${text}</span>`;

  root.innerHTML = header("터진 게임들은 무엇이 달랐나?", "바이럴 게임을 같은 틀(도파민 요소, 한 판 길이, 성장 구조, 혼자 할 때 재미, 영상 유형 등)로 해부하고, 리뷰 이력(판매 대리)·유튜브 수치와 겹쳐 봅니다. 해부는 공개 자료와 플레이 영상에 근거한 판단이며, 게임이 늘수록 비교가 단단해집니다.") +
    stats([
      ["등록한 게임", `${rows.length}개`, `해부 기준일 ${esc(registry?.reviewed || "—")}`],
      ["첫 3개월 판매 비중 · 중앙값", pct(median(rows.map(r => r.front))), "지금까지 리뷰 중 출시 후 0~2개월 비율 · 높을수록 출시 직후 몰림"],
      ["최고 달 3개월 뒤 판매 · 중앙값", pct(median(rows.map(r => r.fade3))), "월별 신규 리뷰가 가장 많던 달 대비"],
    ]) +
    panel("설계 요소별 비교",
      `<div class="gm-toolbar"><label>기준<select id="vd-dim">${options(DIMENSIONS, prefs.dim)}</select></label></div>` +
      `<div class="gm-chart"><canvas id="vd-groups" role="img" aria-label="설계 요소별 첫 3개월 판매 비중과 3개월 뒤 판매"></canvas></div>` +
      table(["항목","게임 수","첫 3개월 판매 비중","최고 달 3개월 뒤 판매","조회수 ÷ 리뷰","리뷰 수","쇼츠 비중","큰 채널 첫 등장","게임"], groups.map(gr => [
        `${esc(label(gr.key))}${prefs.dim === "hooks" ? `<small>${esc(hookFull(gr.key).split(" — ")[1] || "")}</small>` : ""}`,
        gr.n < 3 ? `${gr.n}<small>표본 적음</small>` : gr.n, pct(gr.front), pct(gr.fade3), gr.vpr == null ? "—" : num(gr.vpr), compact(gr.reviews), pct(gr.short), day(gr.bigDay == null ? null : Math.round(gr.bigDay)),
        wrap(esc(gr.list.map(r => r.g.name).join(", ")))])) +
      note("모든 값은 묶음 안 게임들의 중앙값입니다. 첫 3개월 판매 비중이 낮고 3개월 뒤 판매가 높을수록 오래 팔린 쪽, 조회수 ÷ 리뷰가 낮을수록 유튜브 조회가 구매로 잘 이어진 쪽입니다. 한 게임이 여러 도파민 요소를 가지면 여러 묶음에 함께 들어갑니다. 게임 수 3개 미만 묶음은 우연일 수 있습니다.")) +
    panel("출시 시기",
      table(["출시 달","게임 수","게임 (리뷰 수)"], byLaunchMonth(rows).map(({month, list}) => [
        `${esc(ym(month))}`, list.length,
        wrap(list.map(r => `${link(store(r.g.appid), r.g.name)} <small style="display:inline">${r.reviews == null ? "" : compact(r.reviews)}${r.fullRelease ? ` · 정식 ${esc(ym(r.fullRelease))}` : ""}</small>`).join("<br>"))])) +
      note("첫 출시 달 기준입니다. 앞서 해보기로 먼저 낸 게임은 앞서 해보기 시작 달에 넣고 정식 출시 달을 따로 적었습니다(Steam 상점 표기 날짜는 정식 출시일이라 다를 수 있음). 연도별 판매 지속 비교는 위 '설계 요소별 비교'에서 기준을 '출시 연도'로 고르면 됩니다. 최근 출시 게임은 아직 3개월이 안 지나 일부 값이 비어 있습니다.")) +
    panel("게임별 해부",
      `<div class="gm-toolbar"><label>도파민 요소<select id="vd-hook">${options([["all","전체"], ...Object.keys(schema.hooks || {}).map(id => [id, hookLabel(id)])], prefs.hook)}</select></label><label>정렬<select id="vd-sort">${options([["reviews","리뷰 많은 순"],["front","오래 팔린 순 (첫 3개월 비중 낮은 순)"],["vpr","조회 대비 판매 효율 순"],["launch","최근 출시 순"]], prefs.sort)}</select></label></div>` +
      table(["게임","출시","도파민 요소","핵심 루프 · 클립이 나오는 순간","구조","리뷰","첫 3개월","3개월 뒤","조회수 ÷ 리뷰","큰 채널 첫 등장"], shown.map(r => [
        `${link(store(r.g.appid), r.g.name)}<small>${esc(r.g.scope)} · ${esc((r.app.developers || []).join(", ") || "")}</small><small>${r.app.free ? "무료" : r.app.price_usd != null ? `$${r.app.price_usd.toFixed(2)}` : ""}</small>`,
        launchCell(r),
        wrap(esc((r.g.hooks || []).map(hookLabel).join(" · "))),
        wrap(`${esc(r.g.core_loop)}<small>클립: ${esc(r.g.clip_moment)}</small>${r.g.notes ? `<small>${esc(r.g.notes)}</small>` : ""}`),
        `${esc(r.g.players)} · 최대 ${num(r.g.max_players)}명<small>한 판 ${esc(r.g.session)} · 성장 ${esc(r.g.progression)}</small><small>혼자 재미 ${esc(r.g.solo_fun)} · 깊이 ${esc(r.g.depth)} · 업데이트 ${esc(r.g.updates)}</small><small>영상 ${esc(r.g.streamer_fit)} · 데모 ${r.g.demo ? "있음" : "없음"}</small>`,
        r.reviews == null ? "—" : `${compact(r.reviews)}<small>긍정 ${r.app.reviews?.positive ?? "—"}%</small>`, pct(r.front), pct(r.fade3),
        r.viewsPerReview == null ? "—" : num(r.viewsPerReview),
        r.y?.first_big ? `${esc(r.y.first_big.channel)}<small>${day(r.y.first_big.day)} · 구독 ${compact(r.y.first_big.subs)}</small>` : "—"])) +
      note(`해부 항목은 공개 자료·Steam 상점·플레이 영상을 근거로 정리한 판단입니다. 게임 추가는 manual/games/viral_games.json에 한 줄을 넣으면 다음 자동 수집(매일 아침)부터 화면과 리뷰 이력·유튜브 수치가 붙습니다. 도파민 요소 정의: ${esc(Object.values(schema.hooks || {}).join(" / "))}.`));

  on("#vd-dim", "change", e => { prefs.dim = e.target.value; rerender(); });
  on("#vd-hook", "change", e => { prefs.hook = e.target.value; rerender(); });
  on("#vd-sort", "change", e => { prefs.sort = e.target.value; rerender(); });
  chart("vd-groups", "bar", groups.map(gr => `${label(gr.key)} (${gr.n})`), [
    {label: "첫 3개월 판매 비중 (%)", data: groups.map(gr => gr.front), backgroundColor: palette[0]},
    {label: "최고 달 3개월 뒤 판매 (%)", data: groups.map(gr => gr.fade3), backgroundColor: palette[1]},
  ], {percentAxis: true});
}
