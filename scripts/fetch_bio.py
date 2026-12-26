# -*- coding: utf-8 -*-
"""바이오 탭: ClinicalTrials.gov 등록 임상 3상 전부 + 같은 약의 1·2상과 공개 결과.

만드는 파일 (data/bio/):
  trials.json    기업 주관 3상: 진행 중 전부 + 최근 18개월 안에 끝나거나 멈춘 것 (한 줄에 한 시험)
  trials_other.json  병원·대학·정부 주관 진행 중 3상 (전체 목록에서 켤 때만 읽는다)
  drugs.json     기업 주관 3상의 약 목록(회사, FDA 승인 여부, 시험 번호)
  evidence/*.json  약별 1·2상 목록과 공개된 1차 지표 수치, 끝난 3상 결과 (약을 펼칠 때만 읽는다)
  past.json      승인된 약과 3상 결과가 나온 약: 판정·승인일·연 매출 (한 줄에 한 약), past/*.json 은 펼침 자료
  sales_sec.json 회사 공시에서 읽은 상표별 연 매출 원본(공시 통화). 새 공시만 더 읽는다
  changes.json   지난 수집과 비교한 새 등록·일정 이동·상태 변경 (180일 보관)
  benchmarks.json  manual/bio/benchmarks.json 에 FDA 승인 여부를 붙인 것
  state.json     기준일, 건수, 수집 상태
키가 필요 없는 공개 API 만 쓴다.
"""
import argparse
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bio_build
import bio_past
from bio_names import CODE, Aliases, clean, drugs_of

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data' / 'bio'
MANUAL = ROOT / 'manual' / 'bio'
API = 'https://clinicaltrials.gov/api/v2/'
FDA = 'https://download.open.fda.gov/drug/drugsfda/drug-drugsfda-0001-of-0001.json.zip'
KST = timezone(timedelta(hours=9))
ACTIVE = ('RECRUITING', 'ACTIVE_NOT_RECRUITING', 'NOT_YET_RECRUITING', 'ENROLLING_BY_INVITATION')
STATUS = {'RECRUITING': 'R', 'ACTIVE_NOT_RECRUITING': 'A', 'NOT_YET_RECRUITING': 'N', 'ENROLLING_BY_INVITATION': 'E',
          'COMPLETED': 'C', 'TERMINATED': 'T', 'SUSPENDED': 'S', 'WITHDRAWN': 'W', 'UNKNOWN': 'U'}
BASE = ('NCTId,BriefTitle,Acronym,LeadSponsorName,LeadSponsorClass,CollaboratorName,OverallStatus,WhyStopped,Phase,StartDate,'
        'PrimaryCompletionDate,PrimaryCompletionDateType,CompletionDate,EnrollmentCount,Condition,ConditionMeshTerm,ConditionAncestorTerm,'
        'InterventionType,InterventionName,InterventionOtherName,ArmGroupLabel,ArmGroupType,ArmGroupInterventionName,HasResults,LastUpdatePostDate')
FULL = BASE + ',LocationCountry,PrimaryOutcomeMeasure,PrimaryOutcomeTimeFrame,DesignMasking,StudyFirstPostDate'
SHARDS = 24

AREAS = [  # (이름, MeSH 상위어·질환명 정규식). 위에서부터 먼저 맞는 분야로.
    ('암', r'neoplasm|cancer|carcinoma|tumou?r|lymphom|leuk(?:a)?emi|myeloma|melanom|sarcom|gliom|glioblastom|myelodysplas|metasta|blastoma|mesothelioma|\bnsclc\b|\bsclc\b'),
    ('안과', r'eye diseases|macular|retin(?:a|o|i)|glaucom|ocular|ophthalm|myopi|presbyop|conjunctiv|uveitis|cataract|keratitis|blephar|thyroid eye'),
    ('감염·백신', r'infection|virus|viral|vaccin|influenza|covid|sars-cov|hiv|hepatitis [bcd]|pneumococ|mening|malaria|tubercul|rsv|sepsis|bacter|fung|candid|zoster|dengue|papilloma|immuni[sz]ation|clostrid'),
    ('비만·당뇨·대사', r'obes|overweight|diabet|glucose metabol|insulin resist|weight|lipid|cholesterol|triglycerid|lipoprotein|gout|hyperuric|metabolic dis|nutrition'),
    ('간·소화기', r'liver|hepat|steato|cholang|crohn|colitis|bowel|gastr|digestive|esophag|duoden|celiac|constipat|pancreatit|reflux|helicobacter'),
    ('심장·신장', r'cardi|heart|hypertens|vascular|atrial|coronary|stroke|thrombo|embol|amyloid|kidney|renal|nephro|nephrit|dialysis|hyperkal|hyperphosph|proteinuria'),
    ('뇌·정신', r'nervous system|alzheimer|dementia|parkinson|epilep|seizure|migraine|headache|schizo|depress|bipolar|psych|mental|anxiety|autis|attention|insomni|narcoleps|sleep|multiple sclerosis|myasthen|neuropath|huntington|amyotroph|muscular dystroph|spinal musc|pain|smok|alcohol|opioid|anesth|sedat|agitat'),
    ('피부·면역', r'dermat|eczema|psoria|skin|urticar|hidraden|alopecia|vitiligo|acne|arthrit|lupus|spondyl|sjogren|autoimmun|rheumat|sclerod|pemphig|prurig|allerg|immune system|hives|vasculit|sarcoid|igg4|scleroderm|wrinkle|glabell'),
    ('호흡기', r'respirat|asthma|copd|pulmon|lung|bronch|cough|cystic fibrosis|nasal polyp|sinusit|rhinit'),
    ('혈액·희귀·유전', r'hemophil|haemophil|sickle|thalass|anemi|anaemi|hemoglobin|hematolog|genetic diseases|metabolism, inborn|fabry|gaucher|pompe|mucopolysacch|growth|dwarf|achondro|angioedema|porphyr|thrombocytop|hemat|von willebrand'),
    ('여성·비뇨·호르몬', r'menopaus|vasomotor|endometrio|uterine|contracep|pregnan|infertil|prostatic|overactive|urin|erectile|testost|hypogonad|breast|vagin|osteopor|bone|thyroid|endocrin|adrenal|acromegal|cushing|fibroid'),
]
AREAS = [(name, re.compile(rx, re.I)) for name, rx in AREAS]


def get(url, tries=4):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'industry-dashboard/1.0'}), timeout=120) as r:
                return r.read()
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(3 * (attempt + 1))


def studies(expr, fields, size=1000):
    out, token = [], None
    while True:
        q = {'filter.advanced': expr, 'pageSize': size, 'fields': fields, 'countTotal': 'true'}
        if token:
            q['pageToken'] = token
        doc = json.loads(get(API + 'studies?' + urllib.parse.urlencode(q)))
        if not token:
            total = doc.get('totalCount', 0)
        out += doc['studies']
        token = doc.get('nextPageToken')
        if not token:
            break
    if abs(len(out) - total) > 5:
        raise RuntimeError(f'{len(out)}건만 받음 (전체 {total})')
    return out


def company_table():
    doc = json.loads((MANUAL / 'companies.json').read_text(encoding='utf-8'))
    return [dict(c, rx=re.compile(c['pattern'], re.I)) for c in doc['companies']]


SUFFIX = re.compile(r'[,.]?\s*\b(?:co|ltd|inc|llc|corp|corporation|company|limited|gmbh|ag|s\.?a\.?|sas|b\.?v\.?|n\.?v\.?|plc|a/s|pty|s\.?p\.?a|srl|kg|llp|sa de c\.?v)\b\.?', re.I)


def company_of(sponsor, table):
    """(집단 id, 이름). 표에 없는 회사는 법인 꼬리말만 뗀 이름."""
    for c in table:
        if c['rx'].search(sponsor):
            return c['id'], c['ko']
    name = re.split(r', (?:a|an) .*(?:company|subsidiary)', sponsor)[0]
    name = SUFFIX.sub('', name)
    name = re.sub(r'\s*&?\s*KG$', '', name).strip(' ,.&')
    return 'x-' + re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-'), name or sponsor


def area_of(study):
    p = study['protocolSection']
    cond = study.get('derivedSection', {}).get('conditionBrowseModule', {})
    own = ' | '.join(p.get('conditionsModule', {}).get('conditions', []))
    mesh = ' | '.join(m.get('term', '') for m in cond.get('meshes', []))
    above = ' | '.join(m.get('term', '') for m in cond.get('ancestors', []))
    title = p['identificationModule'].get('briefTitle', '')
    for text in (own + ' | ' + mesh, above, title):
        for name, rx in AREAS:
            if rx.search(text):
                return name
    return '기타'


def phase_of(study):
    ph = study['protocolSection'].get('designModule', {}).get('phases', [])
    return '/'.join(x.replace('EARLY_PHASE1', '1').replace('PHASE', '') for x in ph)


def day(struct):
    return (struct or {}).get('date', '')


def arms_of(p):
    kinds = {'PLACEBO_COMPARATOR': 'P', 'ACTIVE_COMPARATOR': 'A', 'SHAM_COMPARATOR': 'P', 'NO_INTERVENTION': 'N'}
    return ''.join(sorted({kinds.get(g.get('type'), '') for g in p.get('armsInterventionsModule', {}).get('armGroups', [])}))


def trial_row(study, aliases, table):
    p = study['protocolSection']
    ident, status = p['identificationModule'], p['statusModule']
    lead = p['sponsorCollaboratorsModule']['leadSponsor']
    industry = lead.get('class') == 'INDUSTRY'
    cid, cname = company_of(lead['name'], table) if industry else ('', lead['name'])
    test, versus, backbone = drugs_of(p.get('armsInterventionsModule', {}), aliases)
    countries = Counter(x.get('country', '') for x in p.get('contactsLocationsModule', {}).get('locations', []))
    outcomes = p.get('outcomesModule', {}).get('primaryOutcomes', [])
    row = {'id': ident['nctId'], 't': ident.get('briefTitle', ''), 'ac': ident.get('acronym', ''), 'c': cid, 'cn': cname,
           'ind': int(industry), 's': STATUS.get(status['overallStatus'], 'U'), 'ph': phase_of(study),
           'st': day(status.get('startDateStruct')), 'pc': day(status.get('primaryCompletionDateStruct')),
           'pa': int((status.get('primaryCompletionDateStruct') or {}).get('type') == 'ACTUAL'), 'en': day(status.get('completionDateStruct')),
           'n': p.get('designModule', {}).get('enrollmentInfo', {}).get('count'), 'a': area_of(study),
           'cd': p.get('conditionsModule', {}).get('conditions', [])[:4], 'd': test, 'vs': versus, 'bb': backbone,
           'arms': arms_of(p),
           'co': countries.most_common(), 'o': [[o.get('measure', '')[:220], o.get('timeFrame', '')[:80]] for o in outcomes[:2]],
           'on': len(outcomes), 'fp': day(status.get('studyFirstPostDateStruct')), 'up': day(status.get('lastUpdatePostDateStruct')), 'r': int(bool(study.get('hasResults')))}
    if lead['name'] != cname:
        row['sp'] = lead['name']
    partners = [c['name'] for c in p['sponsorCollaboratorsModule'].get('collaborators', [])][:3]
    if partners:
        row['pt'] = partners
    if status.get('whyStopped'):
        row['w'] = status['whyStopped'][:240]
    return {k: v for k, v in row.items() if v not in ('', None, [], 0) or k in ('id', 'ind')}


def fda_index():
    """성분 → [최초 승인일, 제품명]. 백신·세포·유전자 치료제(CBER)는 이 목록에 없다."""
    blob = zipfile.ZipFile(io.BytesIO(get(FDA)))
    doc = json.loads(blob.read(blob.namelist()[0]))
    index = {}
    for app in doc['results']:
        if not re.match(r'NDA|BLA', app.get('application_number', '')):
            continue
        dates = [s['submission_status_date'] for s in app.get('submissions', []) if s.get('submission_type') == 'ORIG' and s.get('submission_status') == 'AP' and s.get('submission_status_date')]
        if not dates:
            continue
        first = min(dates)
        first = f'{first[:4]}-{first[4:6]}-{first[6:8]}'
        for prod in app.get('products', []):
            if 'tentative' in prod.get('marketing_status', '').lower():
                continue
            names = [clean(i.get('name', '')) for i in prod.get('active_ingredients', [])]
            for key in ([names[0]] if len(names) == 1 else []) + [clean(prod.get('brand_name', ''))]:
                if key and (key not in index or first < index[key][0]):
                    index[key] = [first, prod.get('brand_name', '').title()]
    return index


NUM = lambda v: v if v not in (None, '') else '—'


def outcome_table(measure):
    """결과 표 하나를 작게: 군 이름, 인원, 마지막 측정 구간의 값, 통계 분석."""
    groups = measure.get('groups', [])[:8]
    if not groups or not measure.get('classes'):
        return None
    ids = [g['id'] for g in groups]
    rows = []
    for cl in measure['classes']:
        for cat in cl.get('categories', []):
            values = {m['groupId']: m for m in cat.get('measurements', [])}
            label = ' · '.join(x for x in (cl.get('title', ''), cat.get('title', '')) if x)
            cells = []
            for i in ids:
                m = values.get(i, {})
                text = str(NUM(m.get('value')))
                if m.get('lowerLimit') and m.get('upperLimit'):
                    text += f" ({m['lowerLimit']}~{m['upperLimit']})"
                elif m.get('spread'):
                    text += f" ±{m['spread']}"
                cells.append(text)
            if any(c != '—' for c in cells):
                rows.append([label[:90]] + cells)
    if not rows:
        return None
    denoms = {c['groupId']: c['value'] for d in measure.get('denoms', [])[:1] for c in d.get('counts', [])}
    analyses = []
    for a in measure.get('analyses', []):
        if not (a.get('paramValue') or a.get('pValue')):
            continue
        titles = [next((g['title'] for g in groups if g['id'] == i), '') for i in a.get('groupIds', [])]
        analyses.append({k: v for k, v in {'g': [t[:60] for t in titles if t], 'k': a.get('paramType', ''), 'v': a.get('paramValue', ''),
                         'ci': f"{a.get('ciLowerLimit', '')}~{a.get('ciUpperLimit', '')}" if a.get('ciLowerLimit') and a.get('ciUpperLimit') else '',
                         'p': a.get('pValue', '')}.items() if v})
    out = {'t': measure.get('title', '')[:240], 'tf': measure.get('timeFrame', '')[:90], 'u': measure.get('unitOfMeasure', '')[:60],
           'g': [g.get('title', '')[:80] for g in groups], 'n': [denoms.get(i, '') for i in ids], 'rows': rows[-4:], 'an': analyses[:6]}
    if len(rows) > 4:
        out['cut'] = len(rows)
    return out


SAFETY = re.compile(r'adverse|safety|tolerab|toxicit|dlt|laboratory|vital sign|ecg|pharmacokinetic|concentration|\bauc|cmax|tmax|clearance|half-life|antibod(?:y|ies)|discontinu', re.I)


def extract_results(study):
    measures = study.get('resultsSection', {}).get('outcomeMeasuresModule', {}).get('outcomeMeasures', [])
    primary = [m for m in measures if m.get('type') == 'PRIMARY']
    chosen = [t for t in map(outcome_table, primary[:3]) if t]
    if all(SAFETY.search(m.get('title', '')) for m in primary):  # 안전성·농도만 본 시험이면 효과 지표를 찾아 덧붙인다
        extra = [m for m in measures if m.get('type') == 'SECONDARY' and not SAFETY.search(m.get('title', ''))]
        chosen = chosen[:1] + [dict(t, sec=1) for t in map(outcome_table, extra[:2]) if t]
    return chosen


def fetch_results(wanted, cache):
    """wanted: {nct: 마지막 갱신일}. 바뀌지 않은 시험은 저장해 둔 추출값을 쓴다."""
    todo = [n for n, up in wanted.items() if cache.get(n, {}).get('up') != up]
    print(f'  결과 표: {len(wanted)}건 중 새로 받을 것 {len(todo)}건', flush=True)
    fields = 'NCTId,OutcomeMeasuresModule'
    chunks = [todo[i:i + 40] for i in range(0, len(todo), 40)]

    def one(chunk):
        q = urllib.parse.urlencode({'filter.ids': ','.join(chunk), 'pageSize': 100, 'fields': fields})
        return [(s['protocolSection']['identificationModule']['nctId'], extract_results(s)) for s in json.loads(get(API + 'studies?' + q))['studies']]
    with ThreadPoolExecutor(5) as pool:
        for got in pool.map(one, chunks):
            for nct, tables in got:
                cache[nct] = {'up': wanted[nct], 'x': tables}
    return {n: cache[n] for n in wanted if n in cache}


def early_row(study, drug_names):
    p = study['protocolSection']
    status = p['statusModule']
    row = {'id': p['identificationModule']['nctId'], 't': p['identificationModule'].get('briefTitle', '')[:200], 'ac': p['identificationModule'].get('acronym', ''),
           'ph': phase_of(study), 's': STATUS.get(status['overallStatus'], 'U'), 'st': day(status.get('startDateStruct')), 'pc': day(status.get('primaryCompletionDateStruct')),
           'n': p.get('designModule', {}).get('enrollmentInfo', {}).get('count'), 'cd': p.get('conditionsModule', {}).get('conditions', [])[:2],
           'sp': p['sponsorCollaboratorsModule']['leadSponsor']['name'], 'vs': drug_names[1], 'r': int(bool(study.get('hasResults')))}
    if status.get('whyStopped'):
        row['w'] = status['whyStopped'][:200]
    return {k: v for k, v in row.items() if v not in ('', None, [], 0) or k == 'id'}


def months(a, b):
    f = lambda s: int(s[:4]) * 12 + int(s[5:7])
    return f(b) - f(a)


def diff(old, new, today):
    """지난 수집과 비교. 새 등록·일정 이동(1개월 이상)·상태 변경만."""
    events = []
    for t in new.values():
        base = {'on': today, 'id': t['id']}
        o = old.get(t['id'])
        if not o:
            if t.get('fp', '') >= (date.fromisoformat(today) - timedelta(days=45)).isoformat():
                events.append(dict(base, k='new'))
            continue
        if o.get('s') != t.get('s'):
            events.append(dict(base, k='status', a=o.get('s'), b=t.get('s')))
        if o.get('pc') and t.get('pc') and abs(months(o['pc'], t['pc'])) >= 1:
            events.append(dict(base, k='date', a=o['pc'], b=t['pc'], m=months(o['pc'], t['pc'])))
    return events


def dump_lines(path, head, key, rows):
    """한 줄에 한 항목: 매일 커밋해도 git 차이가 바뀐 줄만 남는다."""
    body = ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in rows)
    text = json.dumps(head, ensure_ascii=False)[:-1] + f',"{key}":[\n{body}\n]}}\n'
    json.loads(text)
    path.write_text(text, encoding='utf-8', newline='\n')


def shard_of(name, company, big):
    return company if company in big else f'x{zlib.crc32(name.encode()) % SHARDS:02d}'


def cached_get(cache_dir):
    if not cache_dir:
        return get
    folder = Path(cache_dir) / 'http'
    folder.mkdir(parents=True, exist_ok=True)

    def load(url):
        path = folder / f'{zlib.crc32(url.encode()):08x}'
        if not path.exists():
            path.write_bytes(get(url))
        return path.read_bytes()
    return load


def collect(cache_dir=None):
    today = datetime.now(KST).date()
    active = 'AREA[OverallStatus](' + ' OR '.join(ACTIVE) + ')'
    industry = 'AREA[LeadSponsorClass]INDUSTRY'
    since = (today - timedelta(days=548)).isoformat()
    early = f'AREA[Phase](PHASE1 OR PHASE2) AND NOT AREA[Phase]PHASE3 AND {industry}'
    jobs = {
        'active': (f'AREA[Phase]PHASE3 AND AREA[StudyType]INTERVENTIONAL AND {active}', FULL),
        'closed': (f'AREA[Phase]PHASE3 AND {industry} AND AREA[OverallStatus](COMPLETED OR TERMINATED OR SUSPENDED OR WITHDRAWN) AND AREA[PrimaryCompletionDate]RANGE[{since},MAX]', FULL),
    }
    over = f'AREA[Phase]PHASE3 AND AREA[StudyType]INTERVENTIONAL AND {industry} AND AREA[OverallStatus](COMPLETED OR TERMINATED OR SUSPENDED OR WITHDRAWN OR UNKNOWN)'
    marks = ['MIN', '2007-01-01', '2010-01-01', '2013-01-01', '2017-01-01', '2021-01-01', 'MAX']
    for a, b in zip(marks, marks[1:]):
        end = b if b == 'MAX' else (date.fromisoformat(b) - timedelta(days=1)).isoformat()
        jobs[f'ended3-{a}'] = (f'{over} AND AREA[StudyFirstPostDate]RANGE[{a},{end}]', BASE)
        jobs[f'verdict-{a}'] = (f'{over} AND AREA[HasResults]true AND AREA[StudyFirstPostDate]RANGE[{a},{end}]', bio_past.VERDICT_FIELDS)
    cuts = ['MIN', '2010-01-01', '2014-01-01', '2017-01-01', '2020-01-01', '2022-07-01', '2024-07-01', 'MAX']
    for a, b in zip(cuts, cuts[1:]):
        end = b if b == 'MAX' else (date.fromisoformat(b) - timedelta(days=1)).isoformat()
        jobs[f'early-{a}'] = (f'{early} AND AREA[StudyFirstPostDate]RANGE[{a},{end}]', BASE)
    if a_cached := cache_dir and (Path(cache_dir) / 'raw.json'):
        if a_cached.exists():
            return json.loads(a_cached.read_text(encoding='utf-8')), today
    with ThreadPoolExecutor(5) as pool:
        got = dict(zip(jobs, pool.map(lambda j: studies(*j), jobs.values())))
    if cache_dir:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        a_cached.write_text(json.dumps(got), encoding='utf-8')
    return got, today


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', help='원자료를 저장해 두고 다시 쓸 폴더(개발용)')
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'evidence').mkdir(exist_ok=True)
    started = time.time()
    got, today = collect(args.cache)
    print({k: len(v) for k, v in got.items()}, round(time.time() - started), '초', flush=True)
    if len(got['active']) < 5000:
        raise RuntimeError('진행 중 3상이 너무 적다 — 응답 이상으로 보고 기존 자료를 보존')
    verdicts = {s['protocolSection']['identificationModule']['nctId']: v for key in list(got) if key.startswith('verdict-') for s in got.pop(key) if (v := bio_past.verdict(s))}
    ended = [s for key in got if key.startswith('ended3-') for s in got[key]]
    if len(ended) < 15000:
        raise RuntimeError('끝난 3상이 너무 적다 — 기존 자료를 보존')
    table = company_table()
    big = {c['id'] for c in table if c.get('group') == 'bigpharma'}
    aliases = Aliases(json.loads((MANUAL / 'drug_aliases.json').read_text(encoding='utf-8')))
    everything = {s['protocolSection']['identificationModule']['nctId']: s for group in got.values() for s in group}
    for s in everything.values():
        for i in s['protocolSection'].get('armsInterventionsModule', {}).get('interventions', []):
            if i.get('type') in ('DRUG', 'BIOLOGICAL', 'GENETIC', 'COMBINATION_PRODUCT'):
                aliases.add(i)
    aliases.build()

    rows = {}
    for s in got['active'] + got['closed']:
        r = trial_row(s, aliases, table)
        rows[r['id']] = r
    rows = dict(sorted(rows.items()))

    # 약 목록: 기업이 주관하는 3상의 시험약
    drugs = {}
    for r in rows.values():
        if r['ind']:
            for d in r.get('d', []):
                drugs.setdefault((r['c'], d), []).append(r['id'])
    names = {d for _, d in drugs}
    fda = fda_index()

    def approved(name):
        hits = [fda[n] for n in {name} | aliases.members.get(name, set()) if n in fda]
        return min(hits) if hits else None

    # 같은 약의 1·2상, 결과가 공개된 끝난 3상
    prior = defaultdict(list)
    for key, group in got.items():
        if key == 'active' or key == 'closed':
            continue
        for s in group:
            if key.startswith('ended3-') and not s.get('hasResults'):
                continue
            found = drugs_of(s['protocolSection'].get('armsInterventionsModule', {}), aliases)
            for d in found[0]:
                if d in names:
                    prior[d].append((s, found))
    for s in got['active'] + got['closed']:
        if s.get('hasResults') and s['protocolSection']['sponsorCollaboratorsModule']['leadSponsor'].get('class') == 'INDUSTRY':
            found = drugs_of(s['protocolSection'].get('armsInterventionsModule', {}), aliases)
            for d in found[0]:
                prior[d].append((s, found))

    picked = {}
    for d, items in prior.items():
        uniq = {s['protocolSection']['identificationModule']['nctId']: (s, f) for s, f in items}
        def rank(item):
            s, f = item
            p = s['protocolSection']
            ph = phase_of(s)
            return (bool(s.get('hasResults')), '3' in ph and bool(f[1]), '2' in ph, day(p['statusModule'].get('primaryCompletionDateStruct')))
        early = sorted([v for v in uniq.values() if '3' not in phase_of(v[0])], key=rank, reverse=True)
        late = sorted([v for v in uniq.values() if '3' in phase_of(v[0])], key=rank, reverse=True)
        picked[d] = (early[:14], late[:8], len(early), len(late))
    wanted = {}
    for early, late, _, _ in picked.values():
        for s, _f in early[:8] + late:
            if s.get('hasResults'):
                p = s['protocolSection']
                wanted[p['identificationModule']['nctId']] = day(p['statusModule'].get('lastUpdatePostDateStruct'))
    store = {}
    for path in (OUT / 'evidence').glob('*.json'):
        for rec in json.loads(path.read_text(encoding='utf-8'))['drugs']:
            for t in rec['early'] + rec['late']:
                if 'x' in t:
                    store[t['id']] = {'up': t.get('up', ''), 'x': t['x']}
    results = fetch_results(wanted, store)

    evidence, catalog = defaultdict(dict), []
    for (company, d), ids in sorted(drugs.items()):
        shard = shard_of(d, company, big)
        early, late, ne, nl = picked.get(d, ([], [], 0, 0))
        def pack(items):
            out = []
            for s, f in items:
                r = early_row(s, f)
                if r['id'] in results:
                    r['x'], r['up'] = results[r['id']]['x'], results[r['id']]['up']
                out.append(r)
            return out
        if (early or late) and d not in evidence[shard]:
            evidence[shard][d] = {'name': d, 'early': pack(early), 'late': pack(late), 'ne': ne, 'nl': nl}
        rec = {'name': d, 'c': company, 'ids': ids, 'sh': shard, 'ne': ne, 'nl': nl,
               'nr': sum(1 for s, _ in early + late if s.get('hasResults')), 'fda': approved(d),
               'alt': sorted((aliases.members.get(d, set()) - {d}), key=lambda n: (not CODE.match(n), n))[:4]}
        catalog.append({k: v for k, v in rec.items() if v or k in ('name', 'c', 'ids')})

    versus = {v for r in rows.values() for v in r.get('vs', [])}
    comparators = {v: a for v in sorted(versus) if (a := approved(v))}

    now = today.isoformat()
    past, _ = bio_build.build(OUT, ended, [r for r in rows.values() if r['ind'] and r['s'] in 'RANE'], aliases, table,
                              SimpleNamespace(arms_of=arms_of, early_row=early_row, company_of=company_of, area_of=area_of, day=day, dump_lines=dump_lines),
                              cached_get(args.cache), verdicts, now, args.cache)
    old_path = OUT / 'trials.json'
    old = {t['id']: t for t in json.loads(old_path.read_text(encoding='utf-8'))['trials']} if old_path.exists() else {}
    log_path = OUT / 'changes.json'
    log = json.loads(log_path.read_text(encoding='utf-8')) if log_path.exists() else {'since': now, 'events': []}
    if old:
        fresh = [e for e in diff(old, {k: r for k, r in rows.items() if r['ind']}, now)]
        seen = {(e['on'], e['id'], e['k']) for e in log['events']}
        log['events'] += [e for e in fresh if (e['on'], e['id'], e['k']) not in seen]
        limit = (today - timedelta(days=180)).isoformat()
        log['events'] = [e for e in log['events'] if e['on'] >= limit]
    names_of = {r['c']: r['cn'] for r in rows.values() if r['ind']}
    meta = {c['id']: {k: c[k] for k in ('ko', 'en', 'country', 'group') if k in c} for c in table if c['id'] in names_of}
    bench = json.loads((MANUAL / 'benchmarks.json').read_text(encoding='utf-8'))
    for group in bench['groups']:
        for row in group['rows']:
            row['fda'] = approved(row['drug'])
    version = json.loads(get(API + 'version'))
    head = {'updated': version['dataTimestamp'][:10], 'fetched': now, 'source': 'ClinicalTrials.gov', 'source_url': 'https://clinicaltrials.gov/'}
    dump_lines(old_path, head, 'trials', [r for r in rows.values() if r['ind']])
    dump_lines(OUT / 'trials_other.json', head, 'trials', [r for r in rows.values() if not r['ind']])
    dump_lines(OUT / 'drugs.json', dict(head, companies=meta, comparators=comparators), 'drugs', catalog)
    (OUT / 'benchmarks.json').write_text(json.dumps(dict(bench, fetched=now), ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
    keep = set()
    for shard, recs in evidence.items():
        keep.add(f'{shard}.json')
        dump_lines(OUT / 'evidence' / f'{shard}.json', {'id': shard}, 'drugs', recs.values())
    for path in (OUT / 'evidence').glob('*.json'):
        if path.name not in keep:
            path.unlink()
    log_path.write_text(json.dumps({'since': log['since'], 'fetched': now, 'events': log['events']}, ensure_ascii=False, separators=(',', ':')).replace('},{', '},\n{'), encoding='utf-8', newline='\n')
    live = [r for r in rows.values() if r['s'] in 'RANE']
    state = dict(head, id='state', counts={'active': len(live), 'industry': sum(r['ind'] for r in live), 'bigpharma': sum(r.get('c') in big for r in live),
                 'closed': len(rows) - len(live), 'companies': len({r['c'] for r in live if r['ind']}), 'drugs': len(catalog), 'results': len(results), 'past': past['drugs'], 'past_trials': past['trials'], 'sales': past['sales']},
                 collection_status={'ok': True, 'checked': datetime.now(KST).isoformat(timespec='minutes')})
    (OUT / 'state.json').write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
    print(state['counts'], round(time.time() - started), '초')


if __name__ == '__main__':
    main()
