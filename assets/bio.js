/* 바이오 탭: 임상 3상 모니터. 자료는 scripts/fetch_bio.py 가 만든 data/bio/*.json.
   app.js 가 탭을 열 때만 불러온다. */
const node = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const link = (text, url, cls) => { const a = node("a", cls, text); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; };
const trialUrl = id => `https://clinicaltrials.gov/study/${id}`;
const num = v => Number(v).toLocaleString("ko-KR");

export const STATUS = {R: "모집 중", A: "모집 끝 · 관찰 중", N: "시작 전", E: "초대 환자만 모집", C: "완료", T: "중단", S: "일시 중지", W: "시작 전 취소", U: "소식 끊김"};
const TONE = {R: "live", E: "live", A: "follow", N: "wait", C: "done", U: "done", T: "stop", S: "stop", W: "stop"};
export const isLive = t => "RANE".includes(t.s);
const AREA_ORDER = ["암", "비만·당뇨·대사", "심장·신장", "뇌·정신", "피부·면역", "간·소화기", "호흡기", "감염·백신", "안과", "혈액·희귀·유전", "여성·비뇨·호르몬", "기타"];

const CONDITIONS = [
  // 뒤의 넓은 규칙에 잘못 걸리는 이름을 먼저 거른다 (1형·2형은 당뇨 말고도 쓰이고, growth 는 유방암 수용체 이름에도 있다)
  [/non.diabetic.*kidney/i, "만성 콩팥병"], [/diabet.*(type ?(2|ii)\b)|(type ?(2|ii)\b).*diabet|\bt2dm?\b/i, "2형 당뇨"], [/diabet.*(type ?(1|i)\b)|(type ?(1|i)\b).*diabet|\bt1dm?\b/i, "1형 당뇨"],
  [/uveal melanoma/i, "포도막 흑색종"], [/meningioma/i, "수막종"], [/^(?!.*(ovar|fallop)).*peritoneal (cancer|carc|neopl)/i, "복막암"], [/nontubercul|non-tubercul/i, "비결핵 항산균 감염"], [/h(a)?emophilus/i, "Hib 감염"], [/melas|mitochondrial enceph/i, "미토콘드리아 뇌근육병증"], [/plaque, amyloid/i, "알츠하이머·치매"],
  [/hypertension, pulmonary/i, "폐동맥 고혈압"], [/bullous pemphigoid/i, "유천포창"], [/spondylotic myelo/i, "경추 척수병증"], [/multiple system atrophy/i, "다계통 위축증"], [/schizoaffective/i, "조현정동장애"], [/arthritis, psoriatic/i, "건선성 관절염"], [/nephritis, lupus/i, "루푸스 신염"], [/corneal neovasc/i, "각막 신생혈관"],
  [/diabetic foot/i, "당뇨 족부 궤양"], [/diabetic periph|diabetic neurop/i, "당뇨 신경병증"], [/allergic asthma|asthma, allergic/i, "천식"], [/milk allerg/i, "식품 알레르기"], [/osteopor/i, "골다공증"], [/myotonic/i, "근긴장성 이영양증"], [/hyperoxaluria/i, "원발 고수산뇨증"], [/immunodeficiency virus/i, "HIV"],
  [/promyelocytic/i, "급성 전골수구 백혈병"], [/acute myelo(genous|cytic)/i, "급성 골수성 백혈병"], [/chronic myelo(genous|cytic)/i, "만성 골수성 백혈병"], [/acute lymphoid/i, "림프모구 백혈병"], [/lung.*adenocarc|adenocarc.*lung/i, "비소세포폐암"], [/\bpdac\b/i, "췌장암"], [/\bgmg\b/i, "중증 근무력증"], [/\bpnh\b/i, "발작성 야간 혈색소뇨"], [/^sma\b/i, "척수성 근위축증"], [/wamd/i, "황반변성"],
  [/immunoglobulin a neph/i, "IgA 신장병"], [/dermatitis,? atopic/i, "아토피 피부염"], [/male pattern bald/i, "탈모"], [/interstitial lung/i, "간질성 폐질환"], [/hyperparathyroid/i, "부갑상선 기능 항진증"], [/hypoparathyroid/i, "부갑상선 기능 저하증"], [/short bowel/i, "단장 증후군"], [/prader.willi/i, "프래더·윌리 증후군"], [/idiopathic hypersomnia/i, "특발성 과다수면증"], [/rett syndrome/i, "레트 증후군"], [/fragile x/i, "취약 X 증후군"], [/mucopolysacch/i, "뮤코다당증"], [/hemolytic uremic/i, "용혈성 요독 증후군"],
  [/osteogenesis imperf/i, "골형성 부전증"], [/dermatomyos/i, "피부근염"], [/dysmenorrh/i, "생리통"], [/polymyalgia/i, "류마티스성 다발근통"], [/angelman/i, "엔젤만 증후군"], [/keratoconus/i, "원추각막"], [/essential thrombocyth/i, "본태성 혈소판 증가증"], [/dravet/i, "드라벳 증후군"], [/phenylketon/i, "페닐케톤뇨증"], [/erectile/i, "발기부전"], [/epidermolysis/i, "수포성 표피박리증"], [/hypochondroplasia/i, "저연골형성증"], [/hyperphosphat/i, "고인산혈증"], [/hypereosinophilic/i, "과호산구 증후군"], [/gingivitis|periodontitis/i, "잇몸병"], [/tetanus|diphtheria|pertussis/i, "파상풍·디프테리아·백일해"], [/verruca|common wart/i, "사마귀"], [/candid(a|emia|iasis)/i, "칸디다 감염"], [/hypoglyc/i, "저혈당"], [/^cough$/i, "기침"],
  [/^(cancer|neoplasms?|malignan\w*|advanced (cancer|malignanc\w+))$/i, "암"],
  [/non.?small.?cell|nsclc/i, "비소세포폐암"], [/small.?cell lung|sclc/i, "소세포폐암"], [/lung (cancer|neoplasm|carcinoma)/i, "폐암"],
  [/triple.?negative/i, "삼중음성 유방암"], [/breast.*(cancer|carcinoma|neoplasm|tumou?r|malignan)|(cancer|carcinoma|neoplasm|tumou?r|malignan).*breast|metastatic breast|her2.*breast/i, "유방암"], [/prostatic hyper|benign prost|\bbph\b/i, "전립선 비대증"], [/prostat.*(cancer|carcinoma|neoplasm|tumou?r|malignan)|(cancer|carcinoma|neoplasm|tumou?r|malignan).*prostat|crpc|\bmhspc\b/i, "전립선암"], [/(colorectal|colon|rectal|rectum).*(cancer|carcinoma|neoplasm|tumou?r|malignan)|\bm?crc\b/i, "대장암"],
  [/(gastro.?o?esophageal|gastric|stomach).*(cancer|carcinoma|neoplasm|tumou?r|malignan)/i, "위암"], [/hepatocellular|liver cancer/i, "간암"], [/pancrea.*(cancer|carcinoma|neoplasm|adeno)/i, "췌장암"],
  [/biliary.*(cancer|carcinoma|neoplasm|tumou?r|malignan)|cholangiocarc/i, "담도암"], [/(ovarian|fallopian|ovary).*(cancer|carcinoma|neoplasm|tumou?r|malignan)/i, "난소암"], [/endometri\w+.*(cancer|carcinoma|neoplasm|tumou?r|malignan)/i, "자궁내막암"], [/cervical (cancer|carc|intra)/i, "자궁경부암"],
  [/bladder.*(cancer|carcinoma|neoplasm|tumou?r|malignan)|urothelial|nmibc|mibc/i, "방광암"], [/renal cell|kidney cancer/i, "신장암"], [/head and neck|squamous cell carcinoma of the head/i, "두경부암"], [/nasopharyn.*(cancer|carcinoma|neoplasm|tumou?r|malignan)/i, "비인두암"],
  [/o?esophag\w+.*(cancer|carcinoma|neoplasm|tumou?r|malignan)/i, "식도암"], [/melanoma/i, "흑색종"], [/gliom|glioblast/i, "뇌종양"], [/thyroid (cancer|carc)/i, "갑상선암"], [/multiple myeloma|myeloma/i, "다발골수종"],
  [/chronic lymphocytic/i, "만성 림프구 백혈병"], [/acute myeloid/i, "급성 골수성 백혈병"], [/chronic myeloid/i, "만성 골수성 백혈병"], [/lymphoblastic/i, "림프모구 백혈병"],
  [/follicular lymph/i, "소포림프종"], [/diffuse large/i, "거대 B세포 림프종"], [/mantle cell/i, "외투세포 림프종"], [/anaplastic lymphoma kinase|alk.positive/i, "ALK 양성 암"], [/lymphom/i, "림프종"], [/myelodysplas/i, "골수형성이상증후군"], [/myelofibro/i, "골수섬유증"], [/polycythemia/i, "진성 적혈구 증가증"], [/leuk(a)?emia/i, "백혈병"], [/sarcoma/i, "육종"], [/mesothel/i, "중피종"], [/neuroendocrine/i, "신경내분비종양"], [/solid tumou?r/i, "고형암"],
  [/obes|overweight|weight (loss|manage|reduc|gain)/i, "비만"], [/diabetic (kidney|nephro)/i, "당뇨병 신장병"], [/diabetic (retino|macular)/i, "당뇨 망막병증"], [/diabet/i, "당뇨"],
  [/lipoprotein\(a\)|lp\(a\)/i, "지단백(a) 상승"], [/hypertriglycer|chylomicron/i, "고중성지방혈증"], [/hypercholest|ldl|dyslipid|hyperlipid/i, "고지혈증"], [/gout|hyperuric/i, "통풍"],
  [/steatohep|mash|nash|steatotic|fatty liver/i, "지방간염"], [/primary biliary/i, "원발 담즙성 담관염"], [/sclerosing cholang/i, "원발 경화성 담관염"], [/hepatitis b/i, "B형 간염"], [/hepatitis d|hepatitis delta/i, "D형 간염"], [/hepatitis c/i, "C형 간염"], [/cirrho/i, "간경변"],
  [/ulcerative/i, "궤양성 대장염"], [/crohn/i, "크론병"], [/eosinophilic esoph/i, "호산구 식도염"], [/irritable bowel/i, "과민성 장증후군"], [/reflux|erosive esoph/i, "위식도 역류"], [/helicobacter|h\.? ?pylori/i, "헬리코박터"], [/celiac/i, "셀리악병"],
  [/heart failure|hfpef|hfref/i, "심부전"], [/atrial fib/i, "심방세동"], [/pulmonary arterial|pulmonary hypert/i, "폐동맥 고혈압"], [/ocular hypert|glaucoma/i, "녹내장"], [/portal hypert/i, "문맥 고혈압"], [/intracranial hypert/i, "두개내 고혈압"], [/hypertension|blood pressure/i, "고혈압"], [/hypertrophic cardio/i, "비후성 심근병증"], [/amyloid.*cardio|\battr/i, "ATTR 아밀로이드증"], [/amyloid/i, "아밀로이드증"], [/stroke/i, "뇌졸중"], [/myocardial|coronary|acute coronary/i, "관상동맥 질환"], [/atheroscl|cardiovascular/i, "심혈관 질환"], [/thromboembol|thrombosis|embolism/i, "혈전증"], [/peripheral art/i, "말초동맥 질환"],
  [/iga neph/i, "IgA 신장병"], [/membranous/i, "막성 신장병"], [/focal segmental|fsgs/i, "국소분절 사구체경화증"], [/lupus neph/i, "루푸스 신염"], [/polycystic kidney/i, "다낭성 신장병"], [/chronic kidney|kidney disease|ckd|renal insuff/i, "만성 콩팥병"], [/kidney transplant/i, "신장 이식"], [/hyperkal/i, "고칼륨혈증"],
  [/alzheimer|dementia/i, "알츠하이머·치매"], [/parkinson/i, "파킨슨병"], [/migraine/i, "편두통"], [/epilep|seizure/i, "뇌전증"], [/schizo/i, "조현병"], [/major depress|depressi/i, "우울증"], [/bipolar/i, "양극성 장애"], [/multiple sclerosis/i, "다발성 경화증"], [/myasthenia/i, "중증 근무력증"], [/cidp|demyelinating poly/i, "만성 염증성 신경병증"], [/amyotrophic/i, "루게릭병"], [/spinal muscular/i, "척수성 근위축증"], [/muscular dystrophy/i, "근이영양증"], [/huntington/i, "헌팅턴병"], [/narcolep/i, "기면증"], [/insomnia/i, "불면증"], [/adhd|attention deficit/i, "ADHD"], [/autis/i, "자폐"], [/anxiety/i, "불안장애"], [/neuromyelitis/i, "시신경척수염"], [/tardive/i, "지연성 운동이상증"], [/essential tremor/i, "본태성 떨림"],
  [/atopic derm|eczema/i, "아토피 피부염"], [/psoriatic arth/i, "건선성 관절염"], [/psoria/i, "건선"], [/hidraden/i, "화농성 한선염"], [/urticaria/i, "두드러기"], [/alopecia|hair loss/i, "탈모"], [/vitiligo/i, "백반증"], [/acne/i, "여드름"], [/prurigo/i, "결절성 양진"], [/pemphig/i, "천포창"], [/glabellar|wrinkle|crow/i, "주름"], [/rheumatoid/i, "류마티스 관절염"], [/spondyl/i, "척추관절염"], [/lupus/i, "루푸스"], [/sj[oö]gren/i, "쇼그렌 증후군"], [/systemic scler|scleroderma/i, "전신 경화증"], [/giant cell art/i, "거대세포 동맥염"], [/osteoarth/i, "골관절염"], [/food allerg|peanut/i, "식품 알레르기"], [/allergic conj/i, "알레르기 결막염"], [/rhinitis|rhinoconj/i, "알레르기 비염"], [/allerg/i, "알레르기"],
  [/copd|chronic obstructive/i, "COPD"], [/asthma/i, "천식"], [/idiopathic pulmonary fib|pulmonary fibrosis/i, "폐섬유증"], [/bronchiectasis/i, "기관지 확장증"], [/cystic fibrosis/i, "낭성 섬유증"], [/nasal polyp|rhinosinus/i, "비용종·부비동염"], [/sleep apn(o)?ea|^osa$/i, "수면 무호흡"], [/chronic cough/i, "만성 기침"],
  [/hiv/i, "HIV"], [/covid|sars-cov/i, "코로나19"], [/influenza/i, "독감"], [/respiratory syncytial|rsv/i, "RSV"], [/pneumococ/i, "폐렴구균"], [/meningococ/i, "수막구균"], [/meningit/i, "수막염"], [/zoster|shingles/i, "대상포진"], [/papilloma|hpv/i, "HPV"], [/dengue/i, "뎅기열"], [/varicella|chickenpox/i, "수두"], [/rabies/i, "광견병"], [/neuralgia/i, "신경통"], [/malaria/i, "말라리아"], [/tubercul/i, "결핵"], [/urinary tract inf/i, "요로 감염"], [/difficile/i, "클로스트리디움 감염"], [/pneumonia/i, "폐렴"], [/cytomegalo|cmv/i, "거대세포바이러스"], [/lyme/i, "라임병"],
  [/macular degen|namd|neovascular/i, "황반변성"], [/geographic atrophy/i, "지도형 위축"], [/macular edema/i, "황반부종"], [/dry eye/i, "안구건조증"], [/thyroid eye|graves.*(orbit|ophth)/i, "갑상선 눈병증"], [/myopia/i, "근시"], [/presbyopia/i, "노안"], [/uveit/i, "포도막염"], [/retinitis pig/i, "망막색소변성"],
  [/h(a)?emophilia/i, "혈우병"], [/sickle/i, "겸상 적혈구병"], [/thalass/i, "지중해빈혈"], [/paroxysmal nocturnal/i, "발작성 야간 혈색소뇨"], [/immune thrombocytop/i, "면역 혈소판 감소증"], [/an(a)?emia/i, "빈혈"], [/hereditary angioedema/i, "유전성 혈관부종"], [/achondro/i, "연골무형성증"], [/estrogen receptor|hormone receptor/i, "유방암"], [/growth (hormone|fail|disord|retard|delay)|short stature/i, "성장 장애"], [/fabry/i, "파브리병"], [/pompe/i, "폼페병"], [/gaucher/i, "고셔병"], [/graves/i, "그레이브스병"], [/graft.versus/i, "이식편대숙주병"],
  [/vasomotor|menopaus|hot flash/i, "폐경 증상"], [/endometriosis/i, "자궁내막증"], [/contracep/i, "피임"], [/overactive bladder|urge incont/i, "과민성 방광"], [/pain/i, "통증"], [/acromegaly/i, "말단비대증"], [/cushing/i, "쿠싱 증후군"], [/adrenal hyper/i, "부신 과형성"], [/healthy/i, "건강한 사람"],
];
export function conditionKo(text) { const hit = CONDITIONS.find(([rx]) => rx.test(text)); return hit ? hit[1] : text; }
const conditionsOf = t => [...new Set((t.cd || []).map(conditionKo))];

export function drugName(name) {
  if (!name) return "";
  if (name === "cagrisema") return "CagriSema";
  if (/^[a-z]{1,8}-?\d/.test(name)) return name.toUpperCase();
  return name.charAt(0).toUpperCase() + name.slice(1);
}

let countryNames;
function countryKo(en) {
  if (!countryNames) {
    countryNames = new Map([["Turkey (Türkiye)", "튀르키예"], ["Turkey", "튀르키예"], ["Czechia", "체코"], ["Hong Kong", "홍콩"], ["Russia", "러시아"], ["Puerto Rico", "푸에르토리코"], ["Bosnia and Herzegovina", "보스니아"], ["United Kingdom", "영국"], ["South Korea", "한국"], ["United States", "미국"]]);
    try {
      const e = new Intl.DisplayNames(["en"], {type: "region"}), k = new Intl.DisplayNames(["ko"], {type: "region"});
      for (let a = 65; a < 91; a++) for (let b = 65; b < 91; b++) {
        const code = String.fromCharCode(a, b), name = e.of(code);
        if (name !== code && !countryNames.has(name)) countryNames.set(name, k.of(code));
      }
    } catch { /* 이름표를 못 만들면 영어 그대로 */ }
  }
  return countryNames.get(en) || en;
}

const monthIndex = s => s ? +s.slice(0, 4) * 12 + +(s.slice(5, 7) || 6) - 1 : null;
const monthText = s => s ? (s.length >= 7 ? `${s.slice(0, 4)}.${s.slice(5, 7)}` : s) : "미정";
const nowMonth = () => { const d = new Date(); return d.getFullYear() * 12 + d.getMonth(); };
export function isSoon(t, base = nowMonth(), months = 12) { const m = monthIndex(t.pc); return isLive(t) && m != null && m >= base && m <= base + months; }

/** 앞으로 끝날 시험을 가까운 순으로, 그다음 예정일이 지난 시험, 끝난 시험. */
export function byNextReadout(trials, base = nowMonth()) {
  const rank = t => { const m = monthIndex(t.pc) ?? 1e6; return !isLive(t) ? 2e7 - m : m >= base ? m : 1e7 - m; };
  return [...trials].sort((a, b) => rank(a) - rank(b));
}

/** 검색·필터. 화면과 시험(test_bio.cjs)이 같이 쓴다. */
export function filterTrials(trials, f = {}) {
  const words = (f.query || "").toLowerCase().trim().split(/\s+/).filter(Boolean);
  return trials.filter(t => {
    if (f.area && t.a !== f.area) return false;
    if (f.status === "live" ? !isLive(t) : f.status === "stop" ? !"TSW".includes(t.s) : f.status && t.s !== f.status) return false;
    if (f.group && f.groupOf && f.groupOf(t) !== f.group) return false;
    if (f.head && !(t.vs || []).length) return false;
    if (f.korea && !(t.co || []).some(([c]) => c === "South Korea")) return false;
    if (!words.length) return true;
    const hay = [t.id, t.t, t.ac, t.cn, t.sp, ...(t.d || []), ...(t.vs || []), ...(t.cd || []), ...conditionsOf(t)].join(" ").toLowerCase();
    return words.every(w => hay.includes(w));
  });
}

/* ---------- 공통 조각 ---------- */
let tipBox;
function tip(target, lines) {
  target.addEventListener("pointerenter", e => {
    if (!tipBox) { tipBox = node("div", "bio-tip"); tipBox.setAttribute("role", "status"); document.body.append(tipBox); }
    tipBox.replaceChildren(...lines().map((x, i) => node(i ? "p" : "strong", "", x)));
    tipBox.hidden = false; move(e);
  });
  const move = e => { const w = tipBox.offsetWidth, h = tipBox.offsetHeight; tipBox.style.left = Math.max(8, Math.min(innerWidth - w - 8, e.clientX + 14)) + "px"; tipBox.style.top = (e.clientY + h + 24 > innerHeight ? e.clientY - h - 12 : e.clientY + 16) + "px"; };
  target.addEventListener("pointermove", e => tipBox && !tipBox.hidden && move(e));
  target.addEventListener("pointerleave", () => { if (tipBox) tipBox.hidden = true; });
}
function select(label, options, value, change) {
  const wrap = node("label", "bio-field"); wrap.append(node("span", "", label));
  const s = node("select"); for (const [v, t] of options) { const o = node("option", "", t); o.value = v; s.append(o); }
  s.value = value; s.onchange = () => change(s.value); wrap.append(s); return wrap;
}
function search(label, value, change, hint = "약 · 질환 · 회사 · NCT 번호") {
  const wrap = node("label", "bio-field bio-search"); wrap.append(node("span", "", label));
  const i = node("input"); i.type = "search"; i.value = value; i.placeholder = hint;
  let timer; i.oninput = () => { clearTimeout(timer); timer = setTimeout(() => change(i.value), 180); }; wrap.append(i); return wrap;
}
function check(label, value, change) {
  const wrap = node("label", "bio-check"), i = node("input"); i.type = "checkbox"; i.checked = value; i.onchange = () => change(i.checked); wrap.append(i, node("span", "", label)); return wrap;
}
function button(text, action, cls = "bio-btn") { const b = node("button", cls, text); b.type = "button"; b.onclick = action; return b; }
function table(label, heads) {
  const wrap = node("div", "bio-scroll"); wrap.tabIndex = 0; wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", label);
  const t = node("table"), tr = node("tr"), body = node("tbody"); for (const h of heads) { const th = node("th", "", h); th.scope = "col"; tr.append(th); }
  const head = node("thead"); head.append(tr); t.append(head, body); wrap.append(t); return {wrap, body};
}
const cell = (cls, ...kids) => { const td = node("td", cls); td.append(...kids.filter(k => k != null && k !== "")); return td; };
function badge(t) { return node("span", `bio-status is-${TONE[t.s]}`, STATUS[t.s] || t.s); }
function legend() {
  const l = node("div", "bio-legend");
  for (const [tone, text] of [["live", "모집 중"], ["follow", "모집 끝 · 관찰 중"], ["wait", "시작 전"], ["done", "완료"], ["stop", "중단"]]) { const s = node("span"); s.append(node("i", `bio-bar is-${tone}`), document.createTextNode(text)); l.append(s); }
  const s = node("span"); s.append(node("i", "bio-today-key"), document.createTextNode("오늘")); l.append(s);
  return l;
}
/** FDA 의약품 목록(CDER)에 없는 종류. 승인 여부를 이 자료로는 알 수 없다. */
export const outsideFdaList = name => /vaccin|valent|leucel|vec\b|gene\b|cells?\b|immunoglobulin|immune globulin|factor (viii|ix)|shingrix|rsvpref|mrna|toxoid/i.test(name);
function fdaTag(d) { return d.fda ? node("span", "bio-tag is-ok", `FDA 승인 ${d.fda[0].slice(0, 4)}`) : node("span", "bio-tag is-new", outsideFdaList(d.name) ? "백신·세포치료제 등, 승인 미확인" : "FDA 승인 기록 없음"); }
function comparison(t) {
  if ((t.vs || []).length) return t.vs.map(drugName).join(", ");
  const add = (t.bb || []).length ? ` (기존 약에 추가: ${t.bb.slice(0, 3).map(drugName).join(", ")})` : "";
  if ((t.arms || "").includes("P")) return "위약" + add;
  if ((t.arms || "").includes("A")) return "용량·요법끼리" + add;
  if ((t.arms || "").includes("N")) return "치료 안 함" + add;
  return "등록상 대조군 없음";
}
function countriesCell(t) {
  const list = t.co || [], total = list.reduce((s, [, n]) => s + n, 0);
  if (!list.length) return node("span", "bio-dim", "병원 미공개");
  const box = node("span", "bio-countries", `${list.length}개국 · ${num(total)}곳`), kr = list.find(([c]) => c === "South Korea");
  box.append(node("small", "", list.slice(0, 3).map(([c, n]) => `${countryKo(c)} ${n}`).join(" · ")));
  if (kr && !list.slice(0, 3).includes(kr)) box.append(node("small", "", `한국 ${kr[1]}`));
  tip(box, () => [`${list.length}개국 ${num(total)}개 병원`, list.slice(0, 24).map(([c, n]) => `${countryKo(c)} ${n}`).join(", ") + (list.length > 24 ? " 외" : "")]);
  return box;
}

/* 시간축: 오늘 기준 3년 전 ~ 6년 뒤 */
function axis() { const y = new Date().getFullYear(), from = (y - 3) * 12, to = (y + 6) * 12; return {from, to, y0: y - 3, y1: y + 6, at: m => Math.max(0, Math.min(100, (m - from) / (to - from) * 100))}; }
function axisHead() { const ax = axis(), h = node("div", "bio-axis"); for (let y = ax.y0; y < ax.y1; y++) { const s = node("span", "", String(y)); s.style.left = ax.at(y * 12) + "%"; h.append(s); } return h; }
function lanes(trials, limit = 8) {
  const ax = axis(), box = node("div", "bio-lanes");
  const today = node("i", "bio-today"); today.style.left = ax.at(nowMonth()) + "%"; box.append(today);
  for (const t of trials.slice(0, limit)) {
    const a = monthIndex(t.st), b = monthIndex(t.pc); const lane = node("div", "bio-lane");
    if (a != null && b != null) {
      const bar = node("i", `bio-bar is-${TONE[t.s]}`), l = ax.at(a), r = ax.at(b); bar.style.left = l + "%"; bar.style.width = Math.max(.8, r - l) + "%";
      if (a < ax.from) bar.classList.add("cut-left"); if (b > ax.to) bar.classList.add("cut-right"); lane.append(bar);
      tip(lane, () => [t.ac || t.id, conditionsOf(t).slice(0, 3).join(", "), `${monthText(t.st)} 시작 → ${monthText(t.pc)} 1차 완료${t.pa ? "" : " 예정"}`, `${STATUS[t.s]}${t.n ? " · " + num(t.n) + "명" : ""}`, `비교: ${comparison(t)}`]);
    }
    box.append(lane);
  }
  if (trials.length > limit) box.append(node("small", "bio-dim", `외 ${trials.length - limit}건`));
  return box;
}

/* ---------- 결과 수치 ---------- */
const PARAM = [[/hazard/i, "위험비"], [/odds/i, "승산비"], [/risk ratio|relative risk/i, "상대위험도"], [/risk difference|difference in (prop|perc|response)/i, "비율 차이"], [/mean difference|ls ?mean|difference/i, "평균 차이"], [/slope/i, "기울기"], [/ratio/i, "비"]];
const paramKo = k => (PARAM.find(([rx]) => rx.test(k)) || [0, k])[1];
export function resultBlock(x) {
  const box = node("div", "bio-result");
  const title = node("p", "bio-result-title", x.t); if (x.sec) title.prepend(node("span", "bio-tag", "2차 지표")); box.append(title);
  box.append(node("p", "bio-dim", [x.tf, x.u].filter(Boolean).join(" · ")));
  const single = x.rows.length === 1;
  const {wrap, body} = table(x.t, ["시험군", "인원", ...x.rows.map(r => single ? "값" : r[0] || "값")]);
  x.g.forEach((g, i) => { const tr = node("tr"), th = node("th", "", g); th.scope = "row"; tr.append(th, cell("bio-num", x.n[i] ? num(x.n[i]) : "—"), ...x.rows.map(r => cell("bio-num", r[i + 1]))); body.append(tr); });
  box.append(wrap);
  if (x.cut) box.append(node("p", "bio-dim", `전체 ${x.cut}개 구간 중 마지막 ${x.rows.length}개만 표시`));
  if (x.an.length) { const ul = node("ul", "bio-an"); for (const a of x.an) ul.append(node("li", "", [(a.g || []).join(" 대 "), a.v ? `${paramKo(a.k || "차이")} ${a.v}${a.ci ? ` (${a.ci})` : ""}` : "", a.p ? `p ${/^[<>=]/.test(a.p) ? a.p : "= " + a.p}` : ""].filter(Boolean).join(" · "))); box.append(ul); }
  return box;
}
function priorItem(t) {
  const item = node("details", "bio-prior"), sum = node("summary");
  sum.append(node("span", "bio-phase", `${t.ph.replace("/", "·")}상`), node("b", "", t.ac || t.t));
  sum.append(node("span", "bio-dim", [[...new Set((t.cd || []).map(conditionKo))].join(", "), t.n ? num(t.n) + "명" : "", `${monthText(t.st)}~${monthText(t.pc)}`].filter(Boolean).join(" · ")), badge(t));
  sum.append(node("span", t.x?.length ? "bio-tag is-ok" : "bio-tag", t.x?.length ? "결과 수치 있음" : t.r ? "결과 등록됨" : "결과 미등록"));
  if ((t.vs || []).length) sum.append(node("span", "bio-tag is-head", "대조약 " + t.vs.slice(0, 2).map(drugName).join(", ")));
  item.append(sum);
  item.addEventListener("toggle", () => {
    if (!item.open || item.dataset.ready) return; item.dataset.ready = "1";
    const p = node("p", "bio-dim"); if (t.ac) p.append(t.t + " · "); p.append(`주관 ${t.sp} · `, link(t.id + " 원문", trialUrl(t.id))); item.append(p);
    if (t.w) item.append(node("p", "bio-warn", "멈춘 이유(원문): " + t.w));
    if (t.x?.length) t.x.forEach(x => item.append(resultBlock(x)));
    else if (t.r) item.append(node("p", "bio-dim", "결과가 등록돼 있다. 대표 시험만 표로 옮겼으니 이 시험은 원문에서 확인하면 된다."));
    else item.append(node("p", "bio-dim", "이 등록 사이트에는 수치가 올라와 있지 않다. 학회나 논문으로만 발표됐을 수 있다."));
  });
  return item;
}

/* ---------- 약 펼친 내용 ---------- */
async function drugDetail(d, trials, ctx) {
  const box = node("div", "bio-detail");
  box.append(node("h4", "", "3상 시험"));
  const {wrap, body} = table(drugName(d.name) + " 3상 시험", ["시험", "질환", "비교 대상", "인원", "어디서", "시작 → 1차 완료", "상태", "1차 지표(원문)"]);
  for (const t of trials) {
    const tr = node("tr"), name = cell("", link(t.ac || t.id, trialUrl(t.id))); name.append(node("small", "", t.ac ? t.id : t.t.slice(0, 80)));
    const when = cell("bio-nowrap", `${monthText(t.st)} → ${monthText(t.pc)}`); when.append(node("small", "", t.pa ? "완료됨" : "예정"));
    const st = cell("", badge(t)); if (t.w) st.append(node("small", "", t.w));
    const goal = cell("bio-goal", (t.o?.[0]?.[0]) || "—"); if (t.o?.[0]?.[1]) goal.append(node("small", "", t.o[0][1])); if (t.on > 1) goal.append(node("small", "", `외 ${t.on - 1}개`));
    tr.append(name, cell("", conditionsOf(t).slice(0, 3).join(", ")), cell((t.vs || []).length ? "bio-vs" : "", comparison(t)), cell("bio-num", t.n ? num(t.n) : "—"), cell("", countriesCell(t)), when, st, goal); body.append(tr);
  }
  box.append(wrap);
  const bench = (ctx.bench?.groups || []).filter(g => g.rows.some(r => r.drug === d.name));
  if (bench.length) { box.append(node("h4", "", "시판약과 비교")); bench.forEach(g => box.append(benchChart(g, d.name))); }
  const evidence = d.sh ? (await ctx.load("evidence/" + d.sh))?.drugs.find(x => x.name === d.name) : null;
  const late = (evidence?.late || []).filter(t => t.x?.length || t.r), early = evidence?.early || [];
  box.append(node("h4", "", `1상 · 2상${early.length ? ` ${evidence.ne}건` : ""}`));
  if (!early.length) box.append(node("p", "bio-dim", "이 이름으로 등록된 기업 주관 1 · 2상을 찾지 못했다. 다른 이름으로 등록했거나 미국 밖에서만 진행했을 수 있다."));
  else { if (evidence.ne > early.length) box.append(node("p", "bio-dim", `결과가 공개된 것과 최근 것 위주로 ${early.length}건 표시`)); early.forEach(t => box.append(priorItem(t))); }
  if (late.length) { box.append(node("h4", "", "이미 결과가 나온 3상")); box.append(node("p", "bio-dim", "대조약이 적힌 시험은 시판약과 같은 조건에서 직접 맞붙은 값이다.")); late.forEach(t => box.append(priorItem(t))); }
  return box;
}

/* ---------- 지난 3상 · 승인 · 매출 ---------- */
/** 백만 달러 → 읽기 쉬운 금액. */
export function money(v) {
  if (v == null) return "—";
  if (v < 100) return `${num(Math.round(v * 100))}만 달러`;
  return `${(v / 100).toLocaleString("ko-KR", {maximumFractionDigits: v < 10000 ? 1 : 0})}억 달러`;
}
/** 성장률(%). 올해 누적이 있으면 지난해 같은 기간과, 없으면 마지막 두 해를 견준다. 5천만 달러가 안 되는 약은 뺀다. */
export function growthOf(s, year = new Date().getFullYear()) {
  if (!s || s.ls[0] < year - 2) return null; // 오래전에 공개가 끊긴 약은 견주지 않는다
  if (s.ytd?.[1] && s.ytd[1] >= 50) return {v: (s.ytd[0] / s.ytd[1] - 1) * 100, on: `${s.ytd[2].slice(0, 4)}년 ${+s.ytd[2].slice(5, 7)}월까지`};
  const [y, v] = s.ls, before = s.y[y - 1];
  return before >= 50 ? {v: (v / before - 1) * 100, on: `${y}년`} : null;
}
export const VERDICT = {W: "유의", P: "일부만 유의", L: "유의하지 않음", N: "비열등성 시험"};
export function outcomeText(d) {
  if (d.o === "sold") return "시판 중";
  if (d.o === "pulled") return "승인 뒤 판매 중단";
  if (d.o === "missed") return "3상 유의하지 않음";
  return "3상 유의 · 미국 · 유럽 승인 없음";
}
const approvedOn = d => [d.fda?.[0], d.ema?.[0]].filter(Boolean).sort()[0] || "";
const OUTCOMES = [["", "전체"], ["sold", "시판 중"], ["pulled", "승인 뒤 판매 중단"], ["met", "3상 유의 · 승인 없음"], ["missed", "3상 유의하지 않음"]];
export function filterPast(list, f = {}) {
  const words = (f.query || "").toLowerCase().trim().split(/\s+/).filter(Boolean);
  const out = list.filter(d => (!f.outcome || d.o === f.outcome) && (!f.area || d.a === f.area) && (!f.company || d.cn === f.company) && (!f.big || (d.s?.pk[1] || 0) >= 1000) && (!f.since || approvedOn(d) >= f.since)
    && words.every(w => (d.hay ||= [d.k, d.b, d.cn, d.s?.co, ...(d.s?.with || []), ...(d.cd || []), ...(d.cd || []).map(conditionKo)].join(" ").toLowerCase()).includes(w)));
  const now = d => d.s?.ls[1] || 0, by = {
    now: (a, b) => (b.s ? b.s.ls[0] >= f.year - 1 : 0) - (a.s ? a.s.ls[0] >= f.year - 1 : 0) || now(b) - now(a),
    peak: (a, b) => (b.s?.pk[1] || 0) - (a.s?.pk[1] || 0),
    growth: (a, b) => (growthOf(b.s)?.v ?? -1e9) - (growthOf(a.s)?.v ?? -1e9),
    approved: (a, b) => approvedOn(b).localeCompare(approvedOn(a)),
    ended: (a, b) => (b.pe || "").localeCompare(a.pe || ""),
    trials: (a, b) => (b.nt || 0) - (a.nt || 0),
  };
  return out.sort((a, b) => by[f.sort || "now"](a, b) || (b.nt || 0) - (a.nt || 0) || a.k.localeCompare(b.k));
}
const pastName = d => d.b || drugName(d.k);
const signedPct = v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v) >= 1000 ? num(Math.round(Math.abs(v))) : Math.abs(v).toFixed(0)}%`;
function pastTags(d) {
  const tags = node("span", "bio-tags"); tags.append(node("span", d.o === "sold" ? "bio-tag is-ok" : d.o === "met" ? "bio-tag is-new" : "bio-tag is-head", outcomeText(d)));
  if (d.fda) tags.append(node("span", "bio-tag", `미국 ${d.fda[0].slice(0, 4)}`)); if (d.ema) tags.append(node("span", "bio-tag", `유럽 ${d.ema[0].slice(0, 4)}`));
  if (d.ew) tags.append(node("span", "bio-tag", "다른 곳 승인: " + d.ew)); if (d.gen) tags.append(node("span", "bio-tag", "복제약 있음")); if (d.live) tags.append(node("span", "bio-tag", `지금 3상 ${d.live}건`));
  return tags;
}
function verdictLine(d) {
  const n = d.n || {}, bits = ["W", "P", "L", "N"].filter(k => n[k]).map(k => `${VERDICT[k]} ${n[k]}`); if (n["-"]) bits.push(`판정 자료 없음 ${n["-"]}`);
  return d.nt ? `끝난 3상 ${d.nt}건${bits.length ? ": " + bits.join(" · ") : ""}` : "이 이름으로 끝난 기업 3상 기록 없음";
}
/** 연 매출 막대. 높이는 약마다 자기 최고치를 기준으로 한다. */
function salesBars(d, y0, y1, tall) {
  const box = node("span", tall ? "bio-cols is-tall" : "bio-cols"), max = d.s.pk[1]; box.setAttribute("role", "img");
  box.setAttribute("aria-label", `${pastName(d)} 연 매출 ${Object.entries(d.s.y).map(([y, v]) => `${y}년 ${money(v)}`).join(", ")}`);
  for (let y = y0; y <= y1; y++) {
    const v = d.s.y[y], col = node("span", "bio-col"), cut = (d.s.cut || []).includes(y);
    if (tall) col.append(node("small", "bio-colv", v == null ? "" : (v / 100).toLocaleString("ko-KR", {maximumFractionDigits: v < 1000 ? 1 : 0})));
    if (v != null) { const b = node("i", y === d.s.pk[0] ? "is-peak" : ""); b.style.height = Math.max(2, v / max * (tall ? 78 : 100)) + "%"; col.append(b); } else if (tall && cut) col.append(node("i", "is-cut"));
    if (tall) col.append(node("small", "bio-coly", String(y).slice(2)));
    if (v != null || cut) tip(col, () => [`${y}년 ${v == null ? "이어 그리지 않음" : money(v)}`, v == null ? "보고한 회사가 바뀌어 일부 몫만 공개된 해다. 아래 회사별 표에는 있다." : y === d.s.pk[0] ? "지금까지 가장 많이 팔린 해" : `최고치의 ${Math.round(v / max * 100)}%`]);
    box.append(col);
  }
  return box;
}
function pastRow(d, y0, y1, ctx) {
  const wrap = node("div", "bio-drug"), row = node("button", "bio-row bio-past-row"); row.type = "button"; row.setAttribute("aria-expanded", "false");
  const left = node("span", "bio-drug-name"); left.append(node("b", "", pastName(d)));
  if (d.b && d.b.toLowerCase() !== d.k) left.append(node("small", "", d.k.length > 70 ? d.k.slice(0, 68) + "…" : d.k));
  left.append(pastTags(d), node("small", "", [d.cn, [...new Set((d.cd || []).map(conditionKo))].join(" · ")].filter(Boolean).join(" — ")));
  const mid = node("span", "bio-past-mid"), right = node("span", "bio-drug-meta");
  if (d.s) {
    const [y, v] = d.s.ls, g = growthOf(d.s); mid.append(salesBars(d, y0, y1)); right.append(node("b", "", money(v)), node("small", "", `${y}년${y < y1 - 1 ? " · 이후 미공개" : ""}`));
    if (g) right.append(node("small", "", `${g.on} ${signedPct(g.v)}`)); if (d.s.pk[0] !== y) right.append(node("small", "", `최고 ${money(d.s.pk[1])} (${d.s.pk[0]})`));
  } else {
    mid.append(node("small", "", verdictLine(d))); if (d.bad) mid.append(node("small", "bio-warn", d.bad));
    const m = d.m && Object.entries(d.m).at(-1); if (m) { right.append(node("b", "", money(m[1])), node("small", "", `미국 메디케어 지출 ${m[0]}년`)); } else right.append(node("small", "", d.fda || d.ema ? "약별 매출 자료 없음" : "매출 자료 없음"));
  }
  row.append(left, mid, right); const panel = node("div", "bio-panel"); panel.hidden = true;
  row.onclick = async () => { const open = panel.hidden; panel.hidden = !open; row.setAttribute("aria-expanded", String(open)); if (open && !panel.dataset.ready) { panel.dataset.ready = "1"; panel.append(node("p", "bio-dim", "불러오는 중…")); try { panel.replaceChildren(await pastDetail(d, y0, y1, ctx)); } catch (e) { delete panel.dataset.ready; panel.replaceChildren(node("p", "bio-warn", "자료를 불러오지 못했다: " + e.message)); } } };
  wrap.append(row, panel); return wrap;
}
async function pastDetail(d, y0, y1, ctx) {
  const doc = await ctx.load("past/" + d.sh), x = doc?.drugs.find(r => r.k === d.k); if (!x) throw new Error("약 자료 없음");
  const box = node("div", "bio-detail");
  if (d.s) {
    box.append(node("h4", "", "연 매출 (억 달러)"), salesBars(d, Math.min(y0, +Object.keys(d.s.y)[0]), y1, true));
    const g = growthOf(d.s), notes = [`${d.s.co} 보고 기준`, d.s.with ? `${[pastName(d), ...d.s.with].join(" · ")} 합산` : "", g && d.s.ytd ? `${g.on} ${money(d.s.ytd[0])}, 지난해 같은 기간보다 ${signedPct(g.v)}` : ""].filter(Boolean); box.append(node("p", "bio-dim", notes.join(" · ")));
    if (d.note) box.append(node("p", "bio-dim", d.note));
    if (d.s.cut) box.append(node("p", "bio-dim", `빗금 친 해(${d.s.cut[0]}${d.s.cut.length > 1 ? `~${d.s.cut.at(-1)}` : ""})는 다른 회사가 자기 몫만 공개했거나 인수 첫해라 몇 달 치만 있어 이어 그리지 않았다.`));
  }
  if (x.sales || d.m) {
    const ys = [...new Set([...(x.sales || []).flatMap(c => Object.keys(c.y)), ...Object.keys(d.m || {})])].sort().reverse(), {wrap, body} = table(`${pastName(d)} 회사별 매출`, ["억 달러", ...ys]); wrap.classList.add("is-tight");
    const line = (name, sub, values, cls) => { const tr = node("tr", cls), th = node("th"); th.scope = "row"; th.append(node("span", "", name)); if (sub) th.append(node("small", "", sub)); tr.append(th, ...ys.map(y => cell("bio-num", values[y] == null ? "—" : (values[y] / 100).toLocaleString("ko-KR", {maximumFractionDigits: values[y] < 100 ? 2 : 1})))); body.append(tr); };
    for (const c of x.sales || []) {
      line(c.n, `${c.src === "SEC" ? "미국 SEC 공시" : "회사 실적 자료"}${c.cur !== "USD" ? ` · ${c.cur} 연평균 환산` : ""}${c.mix ? " · 여러 약을 묶어 공개" : ""}`, c.y);
      const brands = Object.entries(c.b || {}); if (brands.length > 1) for (const [b, v] of brands) line(b, "", v, "is-sub"); if (Object.keys(c.us || {}).length) line("그중 미국", "", c.us, "is-sub");
    }
    if (d.m) line("미국 메디케어 지출", "정부 보험이 낸 돈 · 리베이트 빼기 전", d.m, "is-other");
    if ((x.sales || []).length > 1) box.append(node("p", "bio-dim", "같은 약을 여러 회사가 나눠 팔면 값이 겹칠 수 있다. 그래서 회사끼리 더하지 않고 가장 크게 보고한 회사를 대표로 쓴다."));
    box.append(wrap);
  }
  if (x.prod?.length) {
    box.append(node("h4", "", "승인 기록")); const ul = node("ul", "bio-an");
    for (const [on, brand, src, live] of x.prod) ul.append(node("li", "", `${on} ${src === "FDA" ? "미국 FDA" : "유럽 EMA"} · ${brand}${live ? "" : " · 지금은 판매 안 함"}`)); box.append(ul);
    if (x.also?.length) box.append(node("p", "bio-dim", `같은 성분의 다른 제품(바이오시밀러 · 새 제형 등): ${x.also.join(", ")}`));
  }
  box.append(node("h4", "", d.nt ? `끝난 3상 ${d.nt}건${d.nt > x.trials.length ? ` 중 ${x.trials.length}건` : ""}` : "끝난 3상"), node("p", "bio-dim", d.nt ? verdictLine(d) : "이 약 이름으로 끝난 기업 주관 3상을 찾지 못했다. 2상 결과로 승인됐거나 복합제 · 옛 이름으로 등록했을 수 있다."));
  if (d.bad) box.append(node("p", "bio-warn", "통계 칸만 보면 유의로 읽히지만 실패한 약이다: " + d.bad));
  if (x.trials.length) {
    const {wrap, body} = table(`${pastName(d)} 끝난 3상`, ["시험", "질환", "비교 대상", "인원", "기간", "1차 목표", "지표와 수치(원문)"]);
    for (const t of x.trials) {
      const tr = node("tr"), name = cell("", link(t.ac || t.id, trialUrl(t.id))); name.append(node("small", "", t.ac ? t.id : (t.t || "").slice(0, 80)));
      const mark = cell("bio-verdict", node("span", t.v === "W" ? "bio-tag is-ok" : t.v === "L" ? "bio-tag is-head" : "bio-tag is-new", VERDICT[t.v] || (t.r ? "통계 없음" : "결과 미등록"))); if ("TSW".includes(t.s)) mark.append(node("small", "", STATUS[t.s] + (t.w ? ": " + t.w : "")));
      const goal = cell("bio-goal", t.m || "—"); if (t.p || t.e) goal.append(node("small", "", [t.e, t.p ? `p ${/^\s*[<>=]/.test(t.p) ? t.p : "= " + t.p}` : ""].filter(Boolean).join(" · ")));
      tr.append(name, cell("", conditionsOf(t).slice(0, 3).join(", ")), cell((t.vs || []).length ? "bio-vs" : "", comparison(t)), cell("bio-num", t.n ? num(t.n) : "—"), cell("bio-nowrap", `${monthText(t.st)} → ${monthText(t.pc)}`), mark, goal); body.append(tr);
    }
    box.append(wrap);
  }
  return box;
}
function yearHead(y0, y1) { const h = node("span", "bio-cols bio-cols-head"); for (let y = y0; y <= y1; y++) h.append(node("span", "bio-col", (y1 - y) % 5 ? "" : String(y))); return h; }
function pastBoard(ctx, y0, y1) {
  const board = node("div", "bio-board"), head = node("div", "bio-row bio-row-head bio-past-row"), rows = node("div"); head.append(node("span", "", "약"), yearHead(y0, y1), node("span", "bio-drug-meta", "최근 연 매출")); board.append(head, rows);
  return {board, fill: list => { rows.replaceChildren(...list.map(d => pastRow(d, y0, y1, ctx))); if (!list.length) rows.append(node("p", "bio-empty", "조건에 맞는 약이 없다.")); }};
}
async function past(root, ctx) {
  const doc = await ctx.load("past"); if (!doc) throw new Error("past 자료를 읽지 못했다");
  const list = doc.drugs, c = doc.counts, y1 = doc.years[1], y0 = y1 - 14, f = {query: "", outcome: "", area: "", company: "", since: "", big: false, sort: "now", year: y1}; let limit = 30;
  root.append(node("p", "bio-lead", `기업이 끝낸 3상 ${num(c.trials)}건을 약 하나로 묶어, 1차 목표를 넘었는지 · 승인됐는지 · 얼마나 팔렸는지를 이어 본다. 약을 누르면 연도별 매출과 시험별 결과가 나온다.`));
  const tiles = node("div", "bio-tiles"), big = list.filter(d => (d.s?.pk[1] || 0) >= 1000), now = big.filter(d => d.s.ls[0] >= y1 - 1 && d.s.ls[1] >= 1000);
  for (const [k, v, note] of [["시판 중인 약", c.sold, `${num(c.sales)}개는 회사 매출 공개`], ["연 10억 달러를 넘긴 약", big.length, `${y1}년에도 넘긴 약 ${now.length}개`], ["3상 유의 · 승인 없음", c.met, "미국 · 유럽 승인 기록 기준"], ["3상 유의하지 않음", c.missed, `승인 뒤 판매 중단은 ${c.pulled}개`]]) { const t = node("div", "bio-tile"); t.append(node("span", "", k), node("strong", "", num(v) + "개"), node("small", "", note)); tiles.append(t); }
  const firms = new Map(); for (const d of list) if (d.cn) firms.set(d.cn, (firms.get(d.cn) || 0) + 1 + (d.s ? 1 : 0)); const top = [...firms].sort((a, b) => b[1] - a[1]).slice(0, 60).map(([n]) => n).sort((a, b) => a.localeCompare(b, "ko"));
  const set = k => v => { f[k] = v; limit = 30; draw(); }, bar = node("div", "bio-filters"), count = node("p", "bio-dim"), {board, fill} = pastBoard(ctx, y0, y1), more = button("30개 더 보기", () => { limit += 30; draw(); });
  bar.append(search("찾기", "", set("query"), "약 · 상표 · 질환 · 회사"), select("결과", OUTCOMES, "", set("outcome")), select("질환 분야", [["", "전체"], ...AREA_ORDER.map(a => [a, a])], "", set("area")), select("회사", [["", "전체"], ...top.map(n => [n, n])], "", set("company")),
    select("첫 승인", [["", "전체"], [`${y1 - 2}-01-01`, `${y1 - 2}년부터`], [`${y1 - 5}-01-01`, `${y1 - 5}년부터`], [`${y1 - 10}-01-01`, `${y1 - 10}년부터`]], "", set("since")), select("정렬", [["now", "최근 연 매출 많은 순"], ["peak", "최고 연 매출 많은 순"], ["growth", "매출 성장률 높은 순"], ["approved", "최근 승인한 순"], ["ended", "3상이 최근 끝난 순"], ["trials", "끝난 3상 많은 순"]], "now", set("sort")), check("연 10억 달러 넘긴 약만", false, set("big")));
  root.append(tiles, bar, count, node("p", "bio-dim", "막대는 연 매출이고 높이는 약마다 자기 최고치가 기준이다. 진한 막대가 가장 많이 팔린 해. 1차 목표 판정은 등록된 통계값(p < 0.05)을 자동으로 읽은 것이다."), board, more);
  function draw() { const hit = filterPast(list, f); count.textContent = `${num(hit.length)}개 · ${num(Math.min(limit, hit.length))}개 표시`; fill(hit.slice(0, limit)); more.hidden = hit.length <= limit; }
  draw();
}
/** 기업 화면 아래: 이 회사가 파는 약. 펼칠 때만 불러온다. */
function companySales(id, name, ctx) {
  const box = node("details", "bio-month"), s = node("summary"); s.append(node("b", "", "이 회사의 지난 3상 약과 매출"), node("span", "bio-dim", "승인된 약, 연도별 매출, 실패한 3상")); box.append(s);
  box.addEventListener("toggle", async () => {
    if (!box.open || box.dataset.ready) return; box.dataset.ready = "1"; const wait = node("p", "bio-dim", "불러오는 중…"); box.append(wait);
    try {
      const doc = await ctx.load("past"), y1 = doc.years[1], hit = filterPast(doc.drugs.filter(d => d.c === id || d.cn === name), {year: y1}); let limit = 15;
      const {board, fill} = pastBoard(ctx, y1 - 14, y1), more = button("더 보기", () => { limit += 30; draw(); }), draw = () => { fill(hit.slice(0, limit)); more.hidden = hit.length <= limit; };
      wait.textContent = `${num(hit.length)}개. 매출 많은 순. 여러 회사가 같이 파는 약은 가장 크게 보고한 회사 쪽에만 나온다.`; box.append(board, more); draw();
    } catch (e) { delete box.dataset.ready; wait.textContent = "자료를 불러오지 못했다: " + e.message; }
  });
  return box;
}

/* ---------- 기업 화면 ---------- */
function companyView(root, id, ctx) {
  const {trials, drugs} = ctx, byId = ctx.byId, info = drugs.companies[id] || {ko: trials.find(t => t.c === id)?.cn || id};
  const own = trials.filter(t => t.c === id), live = own.filter(isLive), list = drugs.drugs.filter(d => d.c === id).map(d => ({...d, trials: d.ids.map(i => byId.get(i)).filter(Boolean)})).map(d => ({...d, live: d.trials.filter(isLive)}));
  const head = node("div", "bio-company-head"); head.append(node("h3", "", info.ko)); head.append(node("span", "bio-dim", [info.en !== info.ko ? info.en : "", info.country].filter(Boolean).join(" · "))); root.append(head);
  const tiles = node("div", "bio-tiles"), fresh = list.filter(d => !d.fda && !outsideFdaList(d.name) && d.live.length);
  for (const [k, v, note] of [["진행 중 3상", num(live.length) + "건", "모집 전 · 관찰 중 포함"], ["3상에 올라간 약", num(list.filter(d => d.live.length).length) + "개", "여러 회사 약을 같이 쓰면 모두 셈"], ["아직 승인 안 된 약", num(fresh.length) + "개", "FDA 승인 기록 없음 · 백신 등 제외"], ["12개월 안 1차 완료", num(live.filter(t => isSoon(t)).length) + "건", "결과 발표가 가까운 시험"]]) { const c = node("div", "bio-tile"); c.append(node("span", "", k), node("strong", "", v), node("small", "", note)); tiles.append(c); }
  root.append(tiles);
  const f = {query: "", area: "", fresh: false, sort: "count"}; let limit = 25;
  const areas = AREA_ORDER.filter(a => own.some(t => t.a === a)).map(a => [a, `${a} (${live.filter(t => t.a === a).length})`]);
  const bar = node("div", "bio-filters");
  bar.append(search("찾기", "", v => { f.query = v; draw(); }), select("질환 분야", [["", "전체"], ...areas], "", v => { f.area = v; draw(); }), select("정렬", [["count", "시험 많은 순"], ["soon", "1차 완료 가까운 순"], ["new", "최근 시작한 순"]], "count", v => { f.sort = v; draw(); }), check("승인 기록 없는 약만", false, v => { f.fresh = v; draw(); }));
  root.append(bar, legend());
  const board = node("div", "bio-board"), headRow = node("div", "bio-row bio-row-head"); headRow.append(node("span", "", "약"), axisHead(), node("span", "", "진행 중 · 다음 완료")); board.append(headRow);
  const rows = node("div"), more = button("약 더 보기", () => { limit += 25; draw(); }); board.append(rows, more); root.append(board, companySales(id, info.ko, ctx));
  const next = d => { const m = d.live.map(t => t.pc).filter(p => p && monthIndex(p) >= nowMonth()).sort(); return m[0] || ""; };
  function draw() {
    let shown = list.map(d => ({...d, hit: filterTrials(d.trials, {query: f.query, area: f.area})})).filter(d => d.hit.length && (!f.fresh || (!d.fda && !outsideFdaList(d.name))));
    const latest = d => d.trials.map(t => t.st || "").sort().at(-1) || "";
    shown.sort((a, b) => f.sort === "soon" ? (next(a) || "9") .localeCompare(next(b) || "9") : f.sort === "new" ? latest(b).localeCompare(latest(a)) : b.live.length - a.live.length || b.trials.length - a.trials.length);
    rows.replaceChildren(); if (!shown.length) rows.append(node("p", "bio-empty", "조건에 맞는 약이 없다."));
    for (const d of shown.slice(0, limit)) {
      const wrap = node("div", "bio-drug"), row = node("button", "bio-row"); row.type = "button"; row.setAttribute("aria-expanded", "false");
      const left = node("span", "bio-drug-name"), title = node("b", "", drugName(d.name)); left.append(title);
      const tags = node("span", "bio-tags"); tags.append(fdaTag(d)); if (d.trials.some(t => (t.vs || []).length)) tags.append(node("span", "bio-tag is-head", "기존 약과 직접 비교")); left.append(tags);
      left.append(node("small", "", [...new Set(d.hit.flatMap(conditionsOf))].slice(0, 4).join(" · ")));
      const right = node("span", "bio-drug-meta", `${d.live.length}건`); right.append(node("small", "", next(d) ? monthText(next(d)) : d.live.length ? "완료 예정일 지남" : "모두 끝남"));
      const sorted = byNextReadout(d.hit); row.append(left, lanes(sorted), right);
      const panel = node("div", "bio-panel"); panel.hidden = true;
      row.onclick = async () => { const open = panel.hidden; panel.hidden = !open; row.setAttribute("aria-expanded", String(open)); if (open && !panel.dataset.ready) { panel.dataset.ready = "1"; panel.append(node("p", "bio-dim", "불러오는 중…")); try { panel.replaceChildren(await drugDetail(d, sorted, ctx)); } catch (e) { delete panel.dataset.ready; panel.replaceChildren(node("p", "bio-warn", "자료를 불러오지 못했다: " + e.message)); } } };
      wrap.append(row, panel); rows.append(wrap);
    }
    more.hidden = shown.length <= limit;
  }
  draw();
}

function bigpharma(root, ctx) {
  const groups = Object.entries(ctx.drugs.companies).filter(([, c]) => c.group === "bigpharma").map(([id, c]) => ({id, ...c, n: ctx.trials.filter(t => t.c === id && isLive(t)).length})).sort((a, b) => b.n - a.n);
  let picked = localStorage.getItem("bio_company"); if (!groups.some(g => g.id === picked)) picked = groups[0].id;
  root.append(node("p", "bio-lead", "회사를 고르면 3상에 올라간 약마다 진행 기간이 막대로 나온다. 약을 누르면 비교 대상, 진행 국가, 1상과 2상 결과가 펼쳐진다."));
  const chips = node("div", "bio-chips"); chips.setAttribute("role", "group"); chips.setAttribute("aria-label", "회사 선택"); const stage = node("div");
  const draw = () => { chips.replaceChildren(...groups.map(g => { const b = button(g.ko, () => { picked = g.id; localStorage.setItem("bio_company", g.id); draw(); }, "bio-chip"); b.append(node("small", "", String(g.n))); b.setAttribute("aria-pressed", String(g.id === picked)); return b; })); stage.replaceChildren(); companyView(stage, picked, ctx); };
  root.append(chips, stage); draw();
}

/* ---------- 전체 목록 ---------- */
const groupOfFactory = ctx => t => !t.ind ? "other" : ctx.drugs.companies[t.c]?.group || "company";
function all(root, ctx) {
  const f = {query: "", area: "", status: "live", group: "", head: false, korea: false}, groupOf = groupOfFactory(ctx); let limit = 50, sort = "fp", others = null;
  root.append(node("p", "bio-lead", `ClinicalTrials.gov에 등록된 진행 중 3상 ${num(ctx.state.counts.active)}건 전부. 기업이 맡은 ${num(ctx.state.counts.industry)}건을 먼저 보여 주고, 병원 · 대학 · 정부가 맡은 시험은 '맡은 곳'에서 고르면 불러온다.`));
  const bar = node("div", "bio-filters"), count = node("p", "bio-dim"), {wrap, body} = table("전체 3상 시험", ["약", "질환", "맡은 곳", "비교 대상", "인원", "어디서", "시작 → 1차 완료", "상태"]);
  const set = k => async v => { f[k] = v; limit = 50; if (k === "group" && v === "other" && !others) { count.textContent = "병원 · 대학 시험 불러오는 중…"; others = (await ctx.load("trials_other"))?.trials || []; } draw(); };
  bar.append(search("찾기", "", set("query")), select("질환 분야", [["", "전체"], ...AREA_ORDER.map(a => [a, a])], "", set("area")), select("맡은 곳", [["", "기업 전체"], ["bigpharma", "빅파마"], ["korea", "국내 기업"], ["company", "그 밖의 기업"], ["other", "병원 · 대학 · 정부"]], "", set("group")),
    select("상태", [["live", "진행 중 전부"], ["R", "모집 중"], ["A", "모집 끝 · 관찰 중"], ["N", "시작 전"], ["C", "최근 완료"], ["stop", "최근 중단"], ["", "전부"]], "live", set("status")), select("정렬", [["fp", "최근 등록한 순"], ["pc", "1차 완료 가까운 순"], ["n", "인원 많은 순"]], sort, v => { sort = v; draw(); }), check("기존 약과 직접 비교", false, set("head")), check("한국 병원 참여", false, set("korea")));
  const more = button("50건 더 보기", () => { limit += 50; draw(); }); root.append(bar, count, wrap, more);
  function draw() {
    const rows = filterTrials(f.group === "other" ? others || [] : ctx.trials, {...f, groupOf});
    const base = nowMonth(), key = t => { const m = monthIndex(t.pc); return m == null ? 1e9 : m >= base ? m : 1e6 - m; };
    rows.sort((a, b) => sort === "pc" ? key(a) - key(b) : sort === "n" ? (b.n || 0) - (a.n || 0) : (b.fp || "").localeCompare(a.fp || ""));
    count.textContent = `${num(rows.length)}건 · ${num(new Set(rows.map(t => t.c || t.cn)).size)}곳 · ${num(Math.min(limit, rows.length))}건 표시`; body.replaceChildren();
    if (!rows.length) { const tr = node("tr"), td = cell("bio-empty", "조건에 맞는 시험이 없다."); td.colSpan = 8; tr.append(td); body.append(tr); }
    for (const t of rows.slice(0, limit)) {
      const tr = node("tr"), name = node("th"); name.scope = "row"; name.append(link((t.d || []).slice(0, 3).map(drugName).join(" + ") || t.t.slice(0, 60), trialUrl(t.id)), node("small", "", [t.ac, t.id].filter(Boolean).join(" · ")));
      const who = cell("", t.cn); if (t.sp && ctx.drugs.companies[t.c]) who.append(node("small", "", t.sp)); if (t.pt) who.append(node("small", "", "함께: " + t.pt.join(", ")));
      const st = cell("", badge(t)); if (t.w) st.append(node("small", "", t.w));
      const cond = cell("", conditionsOf(t).slice(0, 3).join(", ")); cond.append(node("small", "", t.a));
      tr.append(name, cond, who, cell((t.vs || []).length ? "bio-vs" : "", comparison(t)), cell("bio-num", t.n ? num(t.n) : "—"), cell("", countriesCell(t)), cell("bio-nowrap", `${monthText(t.st)} → ${monthText(t.pc)}`), st); body.append(tr);
    }
    more.hidden = rows.length <= limit;
  }
  draw();
}

/* ---------- 기업 순위 ---------- */
export function rankCompanies(trials, drugs) {
  const map = new Map();
  for (const t of trials) if (t.ind && isLive(t)) { const r = map.get(t.c) || {id: t.c, name: t.cn, n: 0, soon: 0, areas: {}, people: 0}; r.n++; r.people += t.n || 0; r.soon += isSoon(t) ? 1 : 0; r.areas[t.a] = (r.areas[t.a] || 0) + 1; map.set(t.c, r); }
  const live = new Set(trials.filter(isLive).map(t => t.id));
  for (const d of drugs) { const r = map.get(d.c); if (r && d.ids.some(i => live.has(i))) { r.drugs = (r.drugs || 0) + 1; if (!d.fda && !outsideFdaList(d.name)) r.fresh = (r.fresh || 0) + 1; } }
  return [...map.values()].sort((a, b) => b.n - a.n || a.name.localeCompare(b.name));
}
function companies(root, ctx) {
  const ranked = rankCompanies(ctx.trials, ctx.drugs.drugs), stage = node("div"); root.append(stage); const f = {q: "", g: "", limit: 40};
  const open = id => { stage.replaceChildren(button("← 기업 순위로", list)); companyView(stage, id, ctx); scrollTo({top: 0}); };
  function list() {
    stage.replaceChildren(node("p", "bio-lead", `지금 3상을 돌리는 기업은 ${num(ranked.length)}곳이다. 자회사는 모회사로 묶었다. 이름을 누르면 그 회사의 약이 전부 나온다.`));
    const bar = node("div", "bio-filters"), count = node("p", "bio-dim"), {wrap, body} = table("3상 진행 기업 순위", ["순위", "기업", "진행 중 3상", "약", "승인 기록 없는 약", "12개월 안 1차 완료", "많이 하는 분야"]), more = button("40곳 더 보기", () => { f.limit += 40; draw(); });
    bar.append(search("기업 찾기", f.q, v => { f.q = v; f.limit = 40; draw(); }, "이름 · 나라"), select("구분", [["", "전체"], ["bigpharma", "빅파마"], ["korea", "국내 기업"], ["company", "그 밖의 기업"]], f.g, v => { f.g = v; f.limit = 40; draw(); })); stage.append(bar, count, wrap, more);
    function draw() {
      const q = f.q.toLowerCase().trim(), rows = ranked.map((r, i) => ({...r, rank: i + 1, info: ctx.drugs.companies[r.id] || {}})).filter(r => (!f.g || (r.info.group || "company") === f.g) && (!q || [r.name, r.info.en, r.info.country].join(" ").toLowerCase().includes(q)));
      count.textContent = `${num(rows.length)}곳`; body.replaceChildren(); const max = ranked[0]?.n || 1;
      for (const r of rows.slice(0, f.limit)) { const tr = node("tr"), th = node("th"); th.scope = "row"; th.append(button(r.name, () => open(r.id), "bio-linkbtn")); if (r.info.country) th.append(node("small", "", r.info.country)); const n = cell("bio-meter"), b = node("i"); b.style.width = r.n / max * 100 + "%"; n.append(node("span", "", num(r.n)), b);
        tr.append(cell("bio-num", String(r.rank)), th, n, cell("bio-num", num(r.drugs || 0)), cell("bio-num", num(r.fresh || 0)), cell("bio-num", num(r.soon)), cell("", Object.entries(r.areas).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([a, c]) => `${a} ${c}`).join(" · "))); body.append(tr); }
      more.hidden = rows.length <= f.limit;
    }
    draw();
  }
  list();
}

/* ---------- 결과 발표 일정 ---------- */
function readouts(root, ctx) {
  const f = {g: "bigpharma", area: "", span: "next"}, groupOf = groupOfFactory(ctx), stage = node("div");
  root.append(node("p", "bio-lead", "1차 완료일은 마지막 환자의 핵심 측정이 끝나는 날이다. 회사 발표는 보통 그 뒤에 나온다. 사건 수로 끝나는 암 · 심혈관 시험은 날짜가 자주 밀린다."));
  const bar = node("div", "bio-filters"); bar.append(select("기간", [["next", "앞으로 12개월"], ["past", "지난 6개월 (발표 대기 · 완료)"]], f.span, v => { f.span = v; draw(); }), select("맡은 곳", [["bigpharma", "빅파마"], ["korea", "국내 기업"], ["", "기업 전체"]], f.g, v => { f.g = v; draw(); }), select("질환 분야", [["", "전체"], ...AREA_ORDER.map(a => [a, a])], "", v => { f.area = v; draw(); })); root.append(bar, stage);
  function draw() {
    const base = nowMonth(), [a, b] = f.span === "next" ? [base, base + 12] : [base - 6, base - 1], months = new Map();
    for (const t of filterTrials(ctx.trials, {area: f.area, group: f.g, groupOf})) { const m = monthIndex(t.pc); if (m == null || m < a || m > b || "TSW".includes(t.s)) continue; const key = `${Math.floor(m / 12)}년 ${m % 12 + 1}월`; if (!months.has(key)) months.set(key, {m, list: []}); months.get(key).list.push(t); }
    const ordered = [...months].sort((x, y) => f.span === "next" ? x[1].m - y[1].m : y[1].m - x[1].m); stage.replaceChildren(); if (!ordered.length) stage.append(node("p", "bio-empty", "이 조건에 맞는 시험이 없다."));
    ordered.forEach(([name, {list}], i) => {
      const box = node("details", "bio-month"); box.open = i < 2; const s = node("summary"); s.append(node("b", "", name), node("span", "bio-dim", `${list.length}건`)); box.append(s);
      const {wrap, body} = table(name + " 1차 완료", ["약", "기업", "질환", "비교 대상", "인원", "상태"]);
      for (const t of list.sort((x, y) => (y.n || 0) - (x.n || 0))) { const tr = node("tr"), th = node("th"); th.scope = "row"; th.append(link((t.d || []).slice(0, 3).map(drugName).join(" + ") || t.id, trialUrl(t.id)), node("small", "", [t.ac, t.pc].filter(Boolean).join(" · "))); tr.append(th, cell("", t.cn), cell("", conditionsOf(t).slice(0, 3).join(", ")), cell((t.vs || []).length ? "bio-vs" : "", comparison(t)), cell("bio-num", t.n ? num(t.n) : "—"), cell("", badge(t))); body.append(tr); }
      box.append(wrap); stage.append(box);
    });
  }
  draw();
}

/* ---------- 시판약 비교 ---------- */
const signed = v => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v);
export function benchValue(r, g) { if (g.use === "hr") return r.hr; if (g.use === "diff") return r.diff ?? +(r.value - r.control).toFixed(1); return r.value; }
export function benchChart(g, focus) {
  const box = node("section", "bio-bench"); box.append(node("h5", "", `${g.name} · ${g.metric}`), node("p", "bio-dim", g.why));
  const key = node("div", "bio-legend"); for (const [c, t] of [["is-market", "FDA 승인 약"], ["is-cand", "승인 전 후보"], ...(g.use ? [] : [["is-control", "대조군"]])]) { const s = node("span"); s.append(node("i", "bio-bbar " + c), document.createTextNode(t)); key.append(s); } box.append(key);
  const values = g.rows.flatMap(r => [benchValue(r, g), g.use ? 0 : r.control || 0, r.hi || 0]).map(Number), max = g.use === "hr" ? 1.1 : Math.max(...values.map(Math.abs)) * 1.08;
  for (const r of g.rows) {
    const approved = r.fda && !r.other_use, v = benchValue(r, g), row = node("div", "bio-brow" + (focus && r.drug === focus ? " is-focus" : ""));
    const name = node("div", "bio-bname"); name.append(node("b", "", (r.ko ? r.ko + " " : "") + (r.ko ? `(${r.drug})` : drugName(r.drug)))); name.append(node("small", "", [r.co, r.dose].filter(Boolean).join(" · ")));
    const tags = node("span", "bio-tags"); tags.append(node("span", approved ? "bio-tag is-ok" : "bio-tag is-new", approved ? "FDA 승인 약" : r.other_use && r.fda ? `${r.other_use}로만 승인` : "승인 전")); if (r.head) tags.append(node("span", "bio-tag is-head", "직접 비교")); name.append(tags);
    const plot = node("div", "bio-bplot");
    if (g.use === "hr") { const line = node("i", "bio-one"); line.style.left = 1 / max * 100 + "%"; const ci = node("i", "bio-ci"); ci.style.left = r.lo / max * 100 + "%"; ci.style.width = (r.hi - r.lo) / max * 100 + "%"; const dot = node("i", "bio-dot " + (approved ? "is-market" : "is-cand")); dot.style.left = r.hr / max * 100 + "%"; plot.append(line, ci, dot, node("span", "bio-bval", `${r.hr} (${r.lo}~${r.hi})`)); plot.classList.add("is-hr"); }
    else { const line = (val, cls, text) => { const l = node("div", "bio-bline"), b = node("i", "bio-bbar " + cls); b.style.width = Math.max(.6, Math.abs(val) / max * 72) + "%"; l.append(b, node("span", "bio-bval", text)); return l; };
      plot.append(line(v, approved ? "is-market" : "is-cand", `${signed(v)}${g.unit}`)); if (!g.use && r.control != null) plot.append(line(r.control, "is-control", `${r.control_label || g.control_label} ${signed(r.control)}${g.unit}`)); }
    const src = node("div", "bio-bsrc"); src.append(link(r.trial, `https://pubmed.ncbi.nlm.nih.gov/${r.pmid}/`), node("small", "", [`${r.phase}상`, r.when, r.n ? num(r.n) + "명" : ""].filter(Boolean).join(" · "))); if (r.note || (g.use && r.control_label)) src.append(node("small", "", [g.use && r.control_label ? `대조군 ${r.control_label}` : "", r.note].filter(Boolean).join(" · ")));
    row.append(name, plot, src); box.append(row);
  }
  return box;
}
function compare(root, ctx) {
  root.append(node("p", "bio-lead", "이미 팔리는 약과 3상에 있는 약을 같은 지표로 놓고 본다. '직접 비교' 표시가 있는 줄만 한 시험 안에서 맞붙은 값이고, 나머지는 서로 다른 시험이라 순위로 읽으면 안 된다."));
  const chips = node("div", "bio-chips"), stage = node("div"); let picked = ctx.bench.groups[0].id;
  const draw = () => { chips.replaceChildren(...ctx.bench.groups.map(g => { const b = button(g.name, () => { picked = g.id; draw(); }, "bio-chip"); b.setAttribute("aria-pressed", String(g.id === picked)); return b; })); const g = ctx.bench.groups.find(x => x.id === picked); stage.replaceChildren(benchChart(g)); };
  root.append(chips, stage, node("p", "bio-dim", `수치는 모두 PubMed 논문 초록에서 옮겼다(${ctx.bench.checked} 확인). 시험 이름을 누르면 논문으로 간다. 이 표는 손으로 관리하며 자동으로 늘지 않는다.`)); draw();
}

/* ---------- 최근 변화 ---------- */
function changes(root, ctx, log) {
  const f = {g: "", k: "date"}, groupOf = groupOfFactory(ctx), stage = node("div"), byId = ctx.byId;
  root.append(node("p", "bio-lead", `매일 수집할 때 지난번과 달라진 점을 쌓는다. 기록은 ${log?.since || "오늘"}부터다.`));
  const bar = node("div", "bio-filters"); bar.append(select("종류", [["new", "새로 등록된 3상 (45일)"], ["stop", "중단 · 취소된 3상"], ["date", "완료일이 바뀐 3상"], ["status", "상태가 바뀐 3상"]], "new", v => { f.k = v; draw(); }), select("맡은 곳", [["", "기업 전체"], ["bigpharma", "빅파마"], ["korea", "국내 기업"], ["company", "그 밖의 기업"]], "", v => { f.g = v; draw(); })); f.k = "new"; root.append(bar, stage);
  function draw() {
    const cut = new Date(Date.now() - 45 * 864e5).toISOString().slice(0, 10); let rows;
    if (f.k === "new") rows = ctx.trials.filter(t => (t.fp || "") >= cut).map(t => ({t, on: t.fp, text: `${monthText(t.pc)} 1차 완료 예정`}));
    else if (f.k === "stop") rows = ctx.trials.filter(t => "TSW".includes(t.s)).map(t => ({t, on: t.up, text: t.w || "이유 미기재"}));
    else rows = (log?.events || []).filter(e => e.k === f.k && byId.has(e.id)).map(e => ({t: byId.get(e.id), on: e.on, text: f.k === "date" ? `${monthText(e.a)} → ${monthText(e.b)} (${Math.abs(e.m)}개월 ${e.m > 0 ? "늦춰짐" : "앞당겨짐"})` : `${STATUS[e.a]} → ${STATUS[e.b]}`}));
    rows = rows.filter(r => !f.g || groupOf(r.t) === f.g).sort((a, b) => (b.on || "").localeCompare(a.on || "")); stage.replaceChildren(node("p", "bio-dim", `${num(rows.length)}건${rows.length > 150 ? " · 최근 150건 표시" : ""}`));
    if (!rows.length) return stage.append(node("p", "bio-empty", ["date", "status"].includes(f.k) ? "아직 쌓인 변화가 없다. 다음 수집부터 기록된다." : "해당하는 시험이 없다."));
    const {wrap, body} = table("3상 변화", [f.k === "stop" ? "마지막 갱신" : "날짜", "약", "맡은 곳", "질환", f.k === "stop" ? "이유(원문)" : "내용", "상태"]);
    for (const {t, on, text} of rows.slice(0, 150)) { const tr = node("tr"), th = node("th"); th.scope = "row"; th.append(link((t.d || []).slice(0, 3).map(drugName).join(" + ") || t.t.slice(0, 60), trialUrl(t.id)), node("small", "", [t.ac, t.id].filter(Boolean).join(" · "))); tr.append(cell("bio-nowrap", on || "—"), th, cell("", t.cn), cell("", conditionsOf(t).slice(0, 3).join(", ")), cell("bio-goal", text), cell("", badge(t))); body.append(tr); }
    stage.append(wrap);
  }
  draw();
}

function sources(root, ctx) {
  const box = node("section", "bio-notes"), item = (h, ...ps) => { box.append(node("h4", "", h)); ps.forEach(p => box.append(node("p", "", p))); };
  item("무엇을 모으나", `미국 ClinicalTrials.gov의 진행 중 3상(2/3상 포함) ${num(ctx.state.counts.active)}건, 최근 18개월 안에 끝나거나 멈춘 기업 3상 ${num(ctx.state.counts.closed)}건. 매일 다시 받는다. 원자료 기준일은 ${ctx.state.updated}.`);
  item("빠지는 것", "미국 등록 사이트에 올리지 않은 시험은 없다. 중국 · 일본 · 유럽 · 한국(CRIS)에만 등록한 시험이 여기 해당한다. 미국 허가를 노리는 약은 거의 다 들어 있다.");
  item("약과 회사를 묶는 방법", "개발 코드명과 상품명을 등록 자료의 '다른 이름' 칸으로 이어 한 약으로 묶는다. 시험군에만 있는 약을 시험약으로, 활성 대조군에만 있는 약을 비교 대상으로 본다. 자동 분류라 드물게 틀린다. 이상하면 원문 링크로 확인하면 된다.");
  item("FDA 승인 표시", "openFDA의 의약품 승인 목록과 성분 이름을 맞춘 것이다. 그 약이 어떤 병으로든 승인된 적이 있다는 뜻이고, 지금 3상 중인 병으로 승인됐다는 뜻은 아니다. 백신 · 세포 · 유전자 치료제는 이 목록에 없어서 승인 여부를 따로 표시하지 못한다. '승인 기록 없음'은 미국 기준이라 다른 나라에서는 팔리고 있을 수 있다.");
  const p = ctx.state.counts; if (p.past) {
    item("지난 3상과 매출에 들어 있는 것", `기업이 끝낸 3상 ${num(p.past_trials)}건에 나온 약 가운데, 미국 FDA나 유럽 EMA에서 승인된 약과 미승인으로 확인한 약을 합쳐 ${num(p.past)}개다. 이 가운데 ${num(p.sales)}개는 회사가 공개한 약별 매출이 있다. 한 나라에서만 승인된 약은 아는 범위에서 나라를 적었다.`);
    item("1차 목표 판정", "회사가 등록 사이트에 올린 1차 지표의 p값을 자동으로 읽었다. 0.05보다 작으면 '유의', 여러 지표 중 일부만 작으면 '일부만 유의'다. 등록된 숫자만 보므로 임상적 성공과 다를 수 있다. 비열등성 시험은 판정하지 않고, 통계가 등록되지 않은 시험은 '판정 자료 없음'이다. 옛 시험은 결과를 올릴 의무가 없어 비어 있는 경우가 많다. 유의했지만 나빠진 방향이었던 약은 찾아서 따로 고쳤다.");
    item("승인과 판매 중단", "미국은 FDA 의약품 목록과 생물의약품 목록(백신 · 세포 · 유전자 치료제 포함), 유럽은 EMA 중앙 허가 목록이다. 유럽 나라별로만 허가된 약은 빠질 수 있다. 오리지널은 철수했어도 복제약이 팔리면 '시판 중'으로 본다.");
    item("약별 매출", "미국에 상장한 회사는 SEC 공시(10-K · 20-F · 10-Q)의 약별 숫자를 자동으로 읽는다. 로슈 · GSK · 베링거인겔하임 · 다이이찌산쿄 · 아스텔라스 · UCB는 실적 자료에서 손으로 옮긴다. 달러가 아닌 값은 유럽중앙은행 연평균 환율로 바꿨다. 대체로 2010년대부터 있고, 비상장 회사와 일본 · 중국 · 국내 회사 다수, 바이엘은 약별 매출이 빠져 있다.");
    item("대표 매출을 고르는 법", "여러 회사가 같은 약을 팔면 해마다 가장 크게 보고한 회사의 값을 쓴다. 더하면 같은 매출이 두 번 잡히는 약이 있기 때문이다. 그래서 지역을 나눠 파는 약은 세계 매출보다 작게 보일 수 있다. 메디케어 지출은 미국 정부 보험이 낸 돈이고 제약사가 돌려주는 리베이트를 빼기 전이라 회사 매출과 다르다.");
  }
  item("1 · 2상 결과", "회사가 등록 사이트에 올린 수치를 그대로 옮긴다. 결과 등록은 보통 시험이 끝나고 1년 넘게 걸리고, 1상은 올리지 않아도 되는 경우가 많다. 군 이름과 지표는 영어 원문이다.");
  root.append(box);
}

export async function mount(root, tab, load) {
  const need = async (id, required = true) => { const doc = await load(id); if (!doc && required) throw new Error(`${id} 자료를 읽지 못했다`); return doc; };
  const [state, main, drugs, bench] = await Promise.all([need("state"), need("trials"), need("drugs"), need("benchmarks", false)]);
  const ctx = {state, trials: main.trials, drugs, bench, load, byId: new Map(main.trials.map(t => [t.id, t]))};
  const view = node("div", "bio"); root.append(view);
  if (tab === "all") all(view, ctx); else if (tab === "past") await past(view, ctx); else if (tab === "companies") companies(view, ctx); else if (tab === "readouts") readouts(view, ctx);
  else if (tab === "compare") compare(view, ctx); else if (tab === "changes") changes(view, ctx, await need("changes", false)); else if (tab === "sources") sources(view, ctx); else bigpharma(view, ctx);
  return state;
}
