/* 최근 신작 추이: 최근 1년 Steam 신작 전체(리뷰 500개 이상)에서 얼마나 팔렸나(리뷰 대리)와 얼마나 퍼졌나(유튜브)를 같이 본다.
   판매 추정 = 리뷰 × 20~60(경험칙), 매출 환산 = 추정 판매 × 정가(할인·지역 가격·환불·Steam 수수료 전 상한). 실제 판매량은 공개되지 않는다. */
const prefs = {tier: "all", price: "all", period: "365", tag: "all", sort: "reviews", game: null, limit: 100};
const store = id => `https://store.steampowered.com/app/${id}/`;
const DAY = 86400000;
export const TIERS = [["100k", "10만+", 100000], ["10k", "1만~10만", 10000], ["2k", "2천~1만", 2000], ["500", "500~2천", 500]];
export const VIEW_BUCKETS = [["50M+", 5e7], ["1천만~5천만", 1e7], ["100만~1천만", 1e6], ["100만 미만", 0]];

// 큰 수를 만·억으로 짧게(추정 범위라 유효숫자 2~3자리면 충분).
export const short = v => v == null ? "—" : v >= 1e8 ? `${(v / 1e8).toFixed(v >= 1e9 ? 0 : 1)}억` : v >= 1e6 ? `${Math.round(v / 1e4).toLocaleString("ko-KR")}만` : v >= 1e4 ? `${(v / 1e4).toFixed(1)}만` : Math.round(v).toLocaleString("ko-KR");
export const tierOf = reviews => (TIERS.find(t => reviews >= t[2]) || [null])[0];
export const daysBetween = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / DAY);
export function median(values){
  const v = values.filter(x => x != null && Number.isFinite(x)).sort((a,b) => a-b);
  if(!v.length) return null;
  const m = Math.floor(v.length/2);
  return v.length % 2 ? v[m] : (v[m-1]+v[m])/2;
}
// 주별 리뷰 흐름 요약. weeks[0] = 첫 리뷰 주. 마지막 주는 진행 중일 수 있다.
export function weekStats(weeks){
  weeks = weeks || [];  // 2년 넘은 게임은 주별 자료가 없어 null
  if(!weeks.length) return {peak: null, peakWeek: null, last4: null, front4: null, nowVsPeak: null};
  const total = weeks.reduce((s, n) => s + n, 0);
  const peak = Math.max(...weeks), peakWeek = weeks.indexOf(peak);
  const done = weeks.slice(0, -1);  // 진행 중인 마지막 주 제외
  const lastFull = done.length ? done.at(-1) : null;
  return {
    peak, peakWeek,
    last4: weeks.slice(-4).reduce((s, n) => s + n, 0),
    front4: weeks.length >= 9 && total > 0 ? weeks.slice(0, 4).reduce((s, n) => s + n, 0) / total * 100 : null,
    nowVsPeak: lastFull != null && peak > 0 && done.length > peakWeek ? lastFull / peak * 100 : null,
  };
}
// 게임 행: 수집 자료 + 유튜브(최근 신작 상위 → 없으면 바이럴 등록부).
export function recentRows(recent, ytRecent, ytViral, today){
  const yr = ytRecent?.games || {}, yv = ytViral?.games || {};
  return Object.entries(recent?.games || {}).map(([id, g]) => {
    const found = yr[id] || yv[id] || null;
    const y = found?.videos_matched ? found : null;  // 제목이 맞는 영상이 0개면(이름 불일치) 조회수 0이 아니라 '없음'
    const launch = g.launch || g.release;
    const w = weekStats(g.weeks);
    return {id: Number(id), g, y, launch, month: launch.slice(0, 7), age: daysBetween(launch, today), tier: tierOf(g.reviews), ...w,
      sales: g.free ? null : [g.reviews * 20, g.reviews * 60],
      revenue: g.free || !g.price ? null : [g.reviews * 20 * g.price, g.reviews * 60 * g.price],
      views: y?.views_total ?? null, viewsPerReview: y?.views_total != null && g.reviews ? y.views_total / g.reviews : null,
      shortShare: y?.views_total > 0 ? y.views_short / y.views_total * 100 : null};
  });
}
// 출시 달별: 출시 수(전체) + 리뷰 구간별 게임 수.
export function cohorts(rows, released = {}, fromMonth = ""){
  const months = new Set([...Object.keys(released), ...rows.map(r => r.month)].filter(m => m >= fromMonth));
  return [...months].sort().map(m => {
    const list = rows.filter(r => r.month === m);
    return {month: m, released: released[m] ?? null, n: list.length, byTier: Object.fromEntries(TIERS.map(t => [t[0], list.filter(r => r.tier === t[0]).length]))};
  });
}
export function viewBuckets(rows){
  return VIEW_BUCKETS.map(([label, min], i) => {
    const max = i ? VIEW_BUCKETS[i-1][1] : Infinity;
    const list = rows.filter(r => r.views != null && r.views >= min && r.views < max);
    return {label, n: list.length, reviews: median(list.map(r => r.g.reviews)), vpr: median(list.map(r => r.viewsPerReview)), short: median(list.map(r => r.shortShare))};
  });
}
function spark(weeks, peakWeek){
  if(!weeks?.length) return "—";
  const w = 120, hgt = 28, max = Math.max(...weeks) || 1, step = weeks.length > 1 ? w / (weeks.length - 1) : 0;
  const pts = weeks.map((n, i) => `${(i * step).toFixed(1)},${(hgt - 2 - n / max * (hgt - 4)).toFixed(1)}`).join(" ");
  return `<svg width="${w}" height="${hgt}" viewBox="0 0 ${w} ${hgt}" role="img" aria-label="주별 리뷰 흐름, 최고 ${peakWeek + 1}주차" style="color:var(--accent);display:block"><polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>`;
}

export function renderSteamRecent(root, data, h){
  const {header, panel, table, stats, note, link, esc, num, compact, options, chart, chartRaw, on, palette, rerender} = h;
  const recent = data.steam_recent;
  if(!recent?.games){ root.innerHTML = header("데이터 확인 필요", "최근 신작 자료를 불러오지 못했습니다. 다음 자동 수집 뒤 다시 확인해 주세요."); return; }
  const today = recent.date;
  const all = recentRows(recent, data.youtube_recent, data.youtube_viral, today);
  const windowStart = new Date(Date.parse(today) - 365 * DAY).toISOString().slice(0, 10);
  const fresh = all.filter(r => r.launch >= windowStart);  // 앞서 해보기를 1년 넘게 전에 시작한 게임은 '최근 신작'에서 뺀다
  const tags = [...new Set(fresh.flatMap(r => r.g.tags || []))].sort();
  const tagCount = t => fresh.filter(r => (r.g.tags || []).includes(t)).length;
  const topTags = tags.filter(t => tagCount(t) >= 5).sort((a,b) => tagCount(b) - tagCount(a)).slice(0, 40);
  const released = Object.entries(recent.released_by_month || {}).filter(([m]) => !recent.complete_from || m > recent.complete_from.slice(0, 7));
  const releasedTotal = released.reduce((s, [, n]) => s + n, 0);
  const fromMonth = recent.complete_from ? recent.complete_from.slice(0, 7) : "";
  const coh = cohorts(fresh, Object.fromEntries(released), fromMonth).filter(c => c.month > fromMonth);
  const ym = m => `${m.slice(2, 4)}.${m.slice(5, 7)}`;
  const money = v => v == null ? "—" : `$${short(v)}`;
  const range = (r, f) => r ? `${f(r[0])}~${f(r[1])}` : "—";
  const pct = v => v == null ? "—" : `${num(v, 0)}%`;
  const count = (list, min) => list.filter(r => r.g.reviews >= min).length;

  const shown = fresh.filter(r => (prefs.tier === "all" || r.tier === prefs.tier) && (prefs.price === "all" || (prefs.price === "free" ? r.g.free : !r.g.free))
      && r.age <= Number(prefs.period) && (prefs.tag === "all" || (r.g.tags || []).includes(prefs.tag)))
    .sort((a,b) => prefs.sort === "last4" ? (b.last4 ?? -1) - (a.last4 ?? -1) : prefs.sort === "views" ? (b.views ?? -1) - (a.views ?? -1)
      : prefs.sort === "vpr" ? (a.viewsPerReview ?? 1e12) - (b.viewsPerReview ?? 1e12) : prefs.sort === "new" ? b.launch.localeCompare(a.launch)
      : prefs.sort === "revenue" ? (b.revenue?.[0] ?? -1) - (a.revenue?.[0] ?? -1) : b.g.reviews - a.g.reviews);
  const withYt = fresh.filter(r => r.views != null);
  const charted = fresh.filter(r => r.g.weeks?.length);
  const picked = charted.find(r => r.id === Number(prefs.game)) || shown.find(r => r.g.weeks?.length) || charted[0];
  const buckets = viewBuckets(withYt);

  root.innerHTML = header("최근 1년 신작: 얼마나 퍼졌고 얼마나 팔렸나", `최근 1년 Steam에 나온 게임 ${releasedTotal ? `약 ${num(releasedTotal)}개` : ""} 중 리뷰 500개(추정 1만~3만 장) 이상인 게임을 전부 모아, 판매 흐름(주별 신규 리뷰)과 유튜브 확산을 같이 봅니다. 판매·매출은 리뷰로 거꾸로 추정한 범위이며 실제 값은 공개되지 않습니다.`) +
    stats([
      ["1년 출시 게임", releasedTotal ? `${num(releasedTotal)}개` : "—", `Steam 상점 게임만 · ${esc(recent.complete_from || "")} 이후`],
      ["리뷰 500+ (추정 1만 장+)", `${num(fresh.length)}개`, releasedTotal ? `출시작의 ${num(fresh.length / releasedTotal * 100, 1)}%` : ""],
      ["리뷰 1만+ (추정 20만 장+)", `${num(count(fresh, 1e4))}개`, releasedTotal ? `출시작의 ${num(count(fresh, 1e4) / releasedTotal * 100, 2)}%` : ""],
      ["리뷰 10만+ (추정 200만 장+)", `${num(count(fresh, 1e5))}개`, "대작·초대형 바이럴"],
    ]) +
    panel("출시 달별 흥행 분포",
      `<div class="gm-chart"><canvas id="sr-cohorts" role="img" aria-label="출시 달별 리뷰 구간별 게임 수"></canvas></div>` +
      table(["출시 달","출시 게임","리뷰 500+",...TIERS.map(t => t[1]),"500+ 비율"], coh.slice().reverse().map(c => [
        `${esc(c.month)}${c.month === today.slice(0, 7) ? "<small>진행 중</small>" : ""}`, c.released == null ? "—" : num(c.released), num(c.n), ...TIERS.map(t => num(c.byTier[t[0]])), c.released ? `${num(c.n / c.released * 100, 1)}%` : "—"])) +
      note("최근 달은 아직 리뷰가 쌓이는 중이라 적게 보입니다(출시 후 1~2개월에 대부분 쌓임). 출시 게임 수는 상점 검색의 최신 출시 순에서 센 값이고, 리뷰 구간은 첫 출시(앞서 해보기 포함) 달 기준입니다.")) +
    panel("유튜브 조회수와 판매",
      `<div class="gm-chart"><canvas id="sr-scatter" role="img" aria-label="유튜브 조회수와 리뷰 수 산점도"></canvas></div>` +
      table(["유튜브 조회수 (출시 전후 상위 50개 영상 합)","게임 수","리뷰 중앙값","추정 판매 중앙값","조회수 ÷ 리뷰","쇼츠 비중"], buckets.map(b => [
        esc(b.label), num(b.n), b.reviews == null ? "—" : compact(b.reviews), b.reviews == null ? "—" : `${short(b.reviews * 20)}~${short(b.reviews * 60)}`, b.vpr == null ? "—" : num(b.vpr), pct(b.short)])) +
      note(`유튜브는 리뷰 많은 순 상위 ${num(data.youtube_recent?.rules?.top || 120)}개 + 바이럴 해부 등록부 게임만 붙입니다(하루 무료 할당량 한도). 현재 ${num(withYt.length)}개. 조회수는 출시 30일 전~120일 뒤 게임 분류 영상 중 조회수 상위 50개의 누적 합이고, 조회수 ÷ 리뷰가 낮을수록 영상이 구매로 잘 이어진 쪽입니다. 대작은 광고·기존 팬이 있어 조회수 대비 판매가 높게 나옵니다.`)) +
    panel("게임별 추이",
      `<div class="gm-toolbar"><label>게임<select id="sr-game">${options(charted.slice().sort((a,b) => b.g.reviews - a.g.reviews).map(r => [String(r.id), r.g.name]), String(picked?.id))}</select></label></div>` +
      `<div class="gm-chart"><canvas id="sr-game-chart" role="img" aria-label="선택한 게임의 주별 신규 리뷰와 유튜브 조회수"></canvas></div>` +
      (picked ? note(`${esc(picked.g.name)} · 첫 출시 ${esc(picked.launch)}${picked.g.ea ? " · 앞서 해보기" : ""} · 리뷰 ${num(picked.g.reviews)}개(긍정 ${picked.g.positive ?? "—"}%) · 추정 판매 ${range(picked.sales, short)}장 · 최고 주 ${picked.peakWeek + 1}주차(${num(picked.peak)}개)${picked.y?.first_big ? ` · 큰 채널 첫 등장 ${esc(picked.y.first_big.channel)} 출시 ${picked.y.first_big.day}일${picked.y.first_big.day < 0 ? " 전" : " 뒤"}` : ""}. 막대 = 주별 신규 리뷰(판매 대리), 선 = 그 주에 올라온 영상의 지금까지 누적 조회수(출시 전후 상위 50개만).`) : "")) +
    panel("게임별 성적표",
      `<div class="gm-toolbar">
        <label>리뷰 구간<select id="sr-tier">${options([["all","전체 (500+)"], ...TIERS.map(t => [t[0], t[1]])], prefs.tier)}</select></label>
        <label>출시<select id="sr-period">${options([["365","최근 1년"],["180","최근 6개월"],["90","최근 3개월"],["30","최근 30일"]], prefs.period)}</select></label>
        <label>가격<select id="sr-price">${options([["all","전체"],["paid","유료"],["free","무료"]], prefs.price)}</select></label>
        <label>태그<select id="sr-tag">${options([["all","전체"], ...topTags.map(t => [t, `${t} (${tagCount(t)})`])], prefs.tag)}</select></label>
        <label>정렬<select id="sr-sort">${options([["reviews","리뷰 많은 순"],["revenue","매출 환산 순"],["last4","최근 4주 리뷰 순 (지금 팔리는)"],["views","유튜브 조회수 순"],["vpr","조회 대비 판매 효율 순"],["new","최근 출시 순"]], prefs.sort)}</select></label>
      </div>` +
      table(["게임","첫 출시","리뷰","추정 판매 (장)","정가 매출 환산","주별 흐름","최근 4주 리뷰","유튜브 조회수","조회수 ÷ 리뷰"], shown.slice(0, prefs.limit).map(r => [
        `${link(store(r.id), r.g.name)}<small>${esc((r.g.tags || []).join(" · "))}</small><small>${r.g.free ? "무료" : r.g.price != null ? `$${r.g.price.toFixed(2)}` : ""}${r.g.ea ? " · 앞서 해보기" : ""}</small>`,
        `${esc(r.launch)}<small>${num(r.age)}일째</small>`,
        `${compact(r.g.reviews)}<small>긍정 ${r.g.positive ?? "—"}%</small>`,
        r.g.free ? "무료<small>판매 아님</small>" : range(r.sales, short),
        range(r.revenue, money),
        `${spark(r.g.weeks, r.peakWeek)}<small>최고 ${r.peakWeek == null ? "—" : `${r.peakWeek + 1}주차`}${r.nowVsPeak != null ? ` · 지금 ${pct(r.nowVsPeak)}` : ""}</small>`,
        r.last4 == null ? "—" : compact(r.last4),
        r.views == null ? "—" : `${compact(r.views)}<small>쇼츠 ${pct(r.shortShare)}</small>`,
        r.viewsPerReview == null ? "—" : num(r.viewsPerReview)])) +
      (shown.length > prefs.limit ? `<p><button type="button" class="gm-more" id="sr-more">${num(shown.length - prefs.limit)}개 더 보기</button></p>` : "") +
      note(`조건에 맞는 게임 ${num(shown.length)}개. 추정 판매 = 리뷰 × 20~60, 정가 매출 환산 = 추정 판매 × 정가(할인·지역 가격·환불·Steam 수수료 30% 전이라 실제 개발사 수입은 훨씬 적음). '지금 %'는 마지막으로 끝난 주의 신규 리뷰 ÷ 최고 주. 첫 출시는 첫 리뷰 날과 상점 출시일 중 이른 날(앞서 해보기 포함). 앞서 해보기를 1년 넘게 전에 시작한 게임은 뺐습니다(${num(all.length - fresh.length)}개). 출시 45일 안에 리뷰 100개를 못 넘긴 게임은 이후 추적하지 않습니다.`));

  for(const [id, key] of [["#sr-tier","tier"],["#sr-period","period"],["#sr-price","price"],["#sr-tag","tag"],["#sr-sort","sort"],["#sr-game","game"]])
    on(id, "change", e => { prefs[key] = e.target.value; if(key !== "game") prefs.limit = 100; rerender(); });
  on("#sr-more", "click", () => { prefs.limit += 200; rerender(); });

  chart("sr-cohorts", "bar", coh.map(c => ym(c.month)), TIERS.slice().reverse().map((t, i) => ({label: `리뷰 ${t[1]}`, data: coh.map(c => c.byTier[t[0]]), backgroundColor: palette[i]})), {stacked: true});
  const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const ink = css("--ink-2"), grid = css("--grid");
  const logTick = v => [1, 2, 5].includes(Math.round(v / 10 ** Math.floor(Math.log10(v)))) && Math.abs(v / 10 ** Math.floor(Math.log10(v)) - Math.round(v / 10 ** Math.floor(Math.log10(v)))) < 1e-9 ? compact(v) : "";
  chartRaw?.("sr-scatter", {type: "scatter",
    data: {datasets: [{label: "게임", data: withYt.map(r => ({x: r.views, y: r.g.reviews, name: r.g.name})), backgroundColor: palette[0] + "aa", pointRadius: 3.5}]},
    options: {responsive: true, maintainAspectRatio: false, animation: false, plugins: {legend: {display: false},
      tooltip: {callbacks: {label: c => `${c.raw.name}: 조회수 ${compact(c.raw.x)} · 리뷰 ${compact(c.raw.y)}`}}},
      scales: {x: {type: "logarithmic", title: {display: true, text: "유튜브 조회수 (로그)", color: ink}, ticks: {color: ink, autoSkip: false, callback: logTick}, grid: {color: grid}},
        y: {type: "logarithmic", title: {display: true, text: "리뷰 수 (로그)", color: ink}, ticks: {color: ink, autoSkip: false, callback: logTick}, grid: {color: grid}}}}});
  if(picked?.g.weeks?.length){
    const weeks = picked.g.weeks, yw = new Map((picked.y?.by_week || []).map(([w, , v]) => [w, v]));
    const first = Math.min(0, ...yw.keys()), last = weeks.length - 1;
    const labels = [], rev = [], views = [];
    for(let w = first; w <= last; w++){ labels.push(w < 0 ? `출시 전 ${-w}주` : `${w + 1}주차`); rev.push(w >= 0 ? weeks[w] : null); views.push(yw.get(w) ?? (picked.y ? 0 : null)); }
    chartRaw?.("sr-game-chart", {type: "bar",
      data: {labels, datasets: [
        {type: "bar", label: "주별 신규 리뷰", data: rev, backgroundColor: palette[0], yAxisID: "y"},
        ...(picked.y ? [{type: "line", label: "그 주 영상 조회수", data: views, borderColor: palette[2], backgroundColor: palette[2], pointRadius: 2, borderWidth: 1.5, yAxisID: "y2"}] : [])]},
      options: {responsive: true, maintainAspectRatio: false, animation: false, interaction: {mode: "index", intersect: false},
        plugins: {legend: {position: "bottom", labels: {color: ink, boxWidth: 12}}, tooltip: {callbacks: {label: c => `${c.dataset.label}: ${num(c.parsed.y)}`}}},
        scales: {x: {ticks: {color: ink, maxTicksLimit: 12}, grid: {display: false}},
          y: {min: 0, ticks: {color: ink, callback: v => compact(v)}, grid: {color: grid}, title: {display: true, text: "신규 리뷰", color: ink}},
          ...(picked.y ? {y2: {min: 0, position: "right", ticks: {color: ink, callback: v => compact(v)}, grid: {display: false}, title: {display: true, text: "영상 조회수", color: ink}}} : {})}}});
  }
}
