// AC-REI ranges and KOMIS assessments refer to oxides, not elemental metal.
const names = {
  Y: "이트륨", Sm: "사마륨", Dy: "디스프로슘", Tb: "테르븀", Nd: "네오디뮴",
  Pr: "프라세오디뮴", La: "란탄", Ce: "세륨", Er: "에르븀", Gd: "가돌리늄",
  Lu: "루테튬", Sc: "스칸듐", Ho: "홀뮴", Eu: "유로퓸", Yb: "이터븀"
};
const controlled = new Set(["Sm", "Gd", "Tb", "Dy", "Lu", "Sc", "Y"]);
const fmt = (v, digits = 2) => Number.isFinite(v) ?
  v.toLocaleString("ko-KR", {minimumFractionDigits: digits, maximumFractionDigits: digits}) : "—";

export function compare(spec, issue, symbol) {
  const [low, high] = issue.cny[symbol];
  const midpoint = issue.cnyPerUsd > 0 ? (low + high) / 2 / issue.cnyPerUsd : null;
  const quote = issue.usd[symbol];
  const fob = spec.basis === "FOB" ? quote : null;
  const exw = spec.basis === "EXW" ? quote : null;
  const gap = fob > 0 && midpoint > 0 && spec.purity === spec.komisPurity ? (fob / midpoint - 1) * 100 : null;
  return {low, high, midpoint, fob, exw, gap};
}

function add(parent, tag, text, cls) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (cls) el.className = cls;
  parent.appendChild(el);
  return el;
}

function link(parent, title, url) {
  const a = add(parent, "a", title);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
}

export function renderRarePrices(doc) {
  const card = document.createElement("div");
  card.className = "card cmt-card rare-card";
  const dates = Object.keys(doc.history).sort().reverse();
  const tools = add(card, "div", "", "cmt-tools");
  const mode = add(tools, "select");
  mode.setAttribute("aria-label", "비교 방식");
  for (const [sym, label] of [["", "전체 산화물"], ["control", "수출통제 7종"], ...Object.entries(names)]) {
    add(mode, "option", names[sym] ? label + " · 날짜별" : label).value = sym;
  }
  const date = add(tools, "select");
  date.setAttribute("aria-label", "협회 발표일");
  for (const day of dates) add(date, "option", day + (day === "2025-04-03" ? " · 통제 전" : "")).value = day;
  // KOMIS can report a business day after the domestic bulletin.
  const common = dates.find(day => doc.history[day].cnyPerUsd &&
    Object.keys(doc.history[day].usd).some(sym => doc.specs[sym].basis === "FOB"));
  if (common) date.value = common;
  const summary = add(tools, "span", "", "cmt-muted");
  const scroll = add(card, "div", "", "cmt-scroll");
  scroll.tabIndex = 0;
  const table = add(scroll, "table", "", "cmt-table");
  table.setAttribute("aria-label", "중국 희토류 산화물 kg당 참고가격");
  const head = add(add(table, "thead"), "tr");
  const first = add(head, "th");
  for (const title of ["내수 중간값", "중국 수출 FOB", "FOB 차이", "중국 공장 EXW", "내수 범위", "순도 하한 · 내수 / KOMIS"]) {
    add(head, "th", title, "cmt-number");
  }
  const body = add(table, "tbody");
  const notes = add(card, "div", "", "cmt-muted rare-notes");
  if (common && common !== dates[0]) {
    add(notes, "div", dates[0] + " ???? ?? ???? ? ? ????. ?? ??? ??? ???? ?? ?? ?? ??????.");
  }
  add(notes, "div", "중국희토류업협회 참고가 범위의 중간값을 당일 환율로 환산했습니다. FOB는 중국 항구 선적 기준이며 해외 도착가·현지 현물가와 다릅니다.");
  add(notes, "div", "FOB 차이는 같은 날 최소 순도가 일치할 때만 (FOB ÷ 내수 중간값 − 1) × 100으로 계산합니다. 세금과 인도 조건 차이가 포함될 수 있습니다.");
  add(notes, "div", "2025년 4월 4일 수출통제 대상 원소 7종을 따로 볼 수 있습니다. 과거 내수가는 일부 발표일만 수록하며 2026년 KOMIS 자료원이 바뀌었습니다.");
  const sources = add(notes, "div", "", "rare-links");
  link(sources, "KOMIS", "https://www.komis.or.kr/Komis/RsrcPrice/MinorMetals");
  link(sources, "ECB 환율", "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html");
  link(sources, "중국 상무부 공고", "https://www.mofcom.gov.cn/zcfb/blgg/art/2025/art_a6c9fc3558e443d69950a6d814af8c21.html");
  const bulletin = add(sources, "span");

  function draw() {
    const series = !!names[mode.value];
    date.hidden = series;
    first.textContent = series ? "발표일" : "산화물";
    const issue = doc.history[date.value];
    summary.textContent = "USD/kg · 내수 범위는 CNY/kg" + (series ? "" :
      issue.cnyPerUsd ? " · 1달러 = " + fmt(issue.cnyPerUsd, 4) + "위안" : " · 당일 환율 미발표");
    bulletin.replaceChildren();
    const article = d => "https://www.ac-rei.org.cn/article/" + doc.history[d].article;
    if (!series) link(bulletin, "중국희토류업협회 원문", article(date.value));
    else bulletin.textContent = "발표일을 누르면 협회 원문이 열립니다.";
    body.replaceChildren();
    scroll.scrollTop = 0;
    const rows = series ? dates.map(day => [day, mode.value]) : Object.keys(names)
      .filter(sym => mode.value !== "control" || controlled.has(sym)).map(sym => [date.value, sym]);
    for (const [day, sym] of rows) {
      const spec = doc.specs[sym];
      const {low, high, midpoint, fob, exw, gap} = compare(spec, doc.history[day], sym);
      const row = add(body, "tr");
      const name = add(row, "th");
      name.scope = "row";
      if (series) link(name, day, article(day));
      else {
        const button = add(name, "button", names[sym] + " " + sym);
        button.title = names[sym] + " 발표일별 비교";
        button.onclick = () => { mode.value = sym; draw(); mode.focus(); };
      }
      const number = (text, cls = "") => add(row, "td", text, "cmt-number " + cls);
      number(fmt(midpoint));
      number(fmt(fob));
      if (gap != null) number((gap > 0 ? "+" : "") + fmt(gap, 1) + "%", gap > 0 ? "cmt-up" : gap < 0 ? "cmt-down" : "");
      else number(spec.basis === "FOB" && spec.purity !== spec.komisPurity ? "순도 다름" : "—", "cmt-muted");
      number(fmt(exw));
      number(fmt(low) + " – " + fmt(high));
      number(spec.purity + "% / " + spec.komisPurity + "%");
    }
  }
  mode.onchange = date.onchange = draw;
  draw();
  return card;
}
