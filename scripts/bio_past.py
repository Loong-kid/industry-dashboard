# -*- coding: utf-8 -*-
"""바이오 탭 '지난 3상과 매출': 끝난 3상의 1차 목표 판정, 승인 기록, 약별 매출을 약 하나로 묶는다.

승인: FDA(openFDA drugsfda) + FDA 생물의약품(Purple Book, 백신·세포·유전자 치료제 포함) + 유럽(EMA 의약품 목록).
매출: 회사 공시(SEC XBRL, bio_sales.py) + 로슈 등 손 정리(manual/bio/sales_manual.json) + 미국 메디케어 지출(CMS).
"""
import csv
import io
import json
import re
import urllib.parse
import zipfile
from collections import defaultdict
from datetime import datetime

import openpyxl

from bio_names import BACKGROUND, CODE, clean, is_drug, parts

FDA = 'https://download.open.fda.gov/drug/drugsfda/drug-drugsfda-0001-of-0001.json.zip'
EMA = 'https://www.ema.europa.eu/en/documents/report/medicines-output-medicines-report_en.xlsx'
PURPLE = 'https://purplebooksearch.fda.gov/downloads'
MONTHS = 'january february march april may june july august september october november december'.split()
SAFETY = re.compile(r'adverse|safety|tolerab|toxicit|laboratory|vital sign|\becg\b|pharmacokinetic|plasma concentration|serum concentration|\bauc|cmax|tmax|trough|discontinu|anti-?drug antibod', re.I)


def norm(name):
    return re.sub(r'[^a-z0-9]', '', name.lower())


SALT = re.compile(r'\s+(?:(?:hemi|sesqui|mono|di|tri)?(?:hydrate|hydrochloride|fumarate|phosphate|sodium|potassium|acetate)|hcl|mesylate|mesilate|esylate|ethanesulfonate|etexilate|benzoate|tartrate|'
                  r'meglumine|maleate|dimaleate|aspartate|saccharate|sulfate|sulphate|succinate|citrate|besylate|besilate|tosylate|xinafoate|trifenatate|ditosylate|camsylate|malate|lactate|nitrate|gluconate|oxalate|'
                  r'medocaril|bitartrate|edisylate|erbumine|arginine|tromethamine|olamine|calcium|magnesium|strontium|lysine|zinc|bromide|chloride|hydrobromide|iodide|anhydrous|synthetic|'
                  r'recombinant|human|pamoate|palmitate|decanoate|hemihydrate|heptahydrate|alfa|alpha|beta|soproxil|bismuth subcitrate)$')
# 이 말이 붙어 있어도 같은 성분의 다른 제형·용량일 뿐이다
SHAPE = set('''mr sr er xr ir cr dr la pmdi mdi dpi hfa ds ns ods odt fdc ius foam aerosol metered nasal ophthalmic topical system liquid lozenge lozenges spray patch transdermal depot implant ring
extended immediate modified delayed controlled release fast rapid soluble micronized generic branded brand less more intensive high low dose doses lot at approximately before only after preprandial postprandial basal
spiromax respimat ellipta diskus handihaler turbuhaler kwikpen flextouch pen kit new current formulation combination fixed free plus and of the with to in by as a or daily weekly monthly twice once strength concentration
liposome liposomal pegylated intravenous subcutaneous inhaled inhalation solution suspension powder capsule capsules tablet tablets cream gel ointment drops eye auto injector prefilled syringe loading maintenance
part cohort group arm phase blinded open label adult pediatric children treatment therapy monotherapy continued early late standard immediate-release extended-release long acting short'''.split())
# 성분명 첫 낱말만으로는 약을 가릴 수 없는 것
VAGUE = set('''insulin interferon peginterferon tenofovir human recombinant pneumococcal meningococcal influenza hepatitis vaccine immune antihemophilic coagulation factor botulinum sodium potassium calcium magnesium zinc
ferric iron estradiol testosterone allergen pollen short grass mixed technetium fluorine gallium lutetium concentrated synthetic conjugated esterified pegylated liposomal cholera typhoid rabies tetanus diphtheria measles
varicella rotavirus poliovirus respiratory covid-19 yellow zoster anthrax smallpox albumin fibrin thrombin hyaluronic antithymocyte autologous allogeneic nitrogen oxygen water glucose dextrose amino acids sulfur ethinyl
polyethylene glycol sterile urea lactic acetic citric salicylic hydrogen aluminum activated collagen protein live inactivated plasma protamine lipid perflutren xenon indium iodine thallium rubidium'''.split())
PAYLOAD = re.compile(r'\b\w+(?:tecan|mazine|tansine|vedotin|mafodotin|tesirine|ozogamicin|sudotox|tox|pelin|pexin)\b')


BIO = re.compile(r'(?:mab|tansine|vedotin|tecan|toxina|chrysanthemi|cept|ase|leucel|vec|kin|stim|alfa|tide|grastim|ermin|bart|tug|ment|mig|fusp|tarcept)\s*-[a-z]{4}$')


def base(name):
    """염·수화물 같은 꼬리말을 뗀 성분 이름."""
    s = re.sub(r'^(?:fam-|ado-|and )', '', name)
    s = re.sub(r'(?<=[a-z]{7})\s*-[a-z]{4}$|(?<=[a-z]{5})\s-[a-z]{4}$', '', s) if BIO.search(s) else s
    s = s.strip(' ,')
    for _ in range(3):
        t = SALT.sub('', s).strip(' ,')
        if t == s or len(t) < 4:
            break
        s = t
    return s


def tidy_brand(brand, strength=True):
    b = re.sub(r'\s*\((?:copackaged|autoinjector|preservative free|previously)[^)]*\)', '', brand, flags=re.I).strip()
    return (re.sub(r'(?:\s+(?:Kit|Flextouch|Flexpen|Kwikpen|Solostar|Sureclick|Autoinjector|\d[\d.]*%?))+$', '', b, flags=re.I) if strength else b) or b


def iso(text, forms=('%d/%m/%Y', '%d-%b-%y', '%m/%d/%Y', '%d-%b-%Y', '%B %d, %Y')):
    for f in forms:
        try:
            return datetime.strptime(str(text).strip(), f).date().isoformat()
        except ValueError:
            pass
    return ''


def fda_products(get):
    """(승인 제품 목록, 복제약이 팔리는 성분 묶음)"""
    blob = zipfile.ZipFile(io.BytesIO(get(FDA)))
    out, generic = [], set()
    for app in json.loads(blob.read(blob.namelist()[0]))['results']:
        number = app.get('application_number', '')
        if number.startswith('ANDA'):
            for p in app.get('products', []):
                if 'Discontinued' not in p.get('marketing_status', '') and 'tentative' not in p.get('marketing_status', '').lower():
                    generic.add(frozenset(base(clean(i.get('name', ''))) for i in p.get('active_ingredients', [])))
            continue
        if not re.match(r'NDA|BLA', number):
            continue
        origs = [s for s in app.get('submissions', []) if s.get('submission_type') == 'ORIG' and s.get('submission_status') == 'AP' and s.get('submission_status_date')]
        if not origs:
            continue
        first = min(origs, key=lambda s: s['submission_status_date'])
        d = first['submission_status_date']
        by_brand = defaultdict(list)
        for p in app.get('products', []):
            if 'tentative' not in p.get('marketing_status', '').lower():
                by_brand[p.get('brand_name', '').strip()].append(p)
        for brand, items in by_brand.items():
            names = list(dict.fromkeys(clean(n) for i in items[0].get('active_ingredients', []) for n in i.get('name', '').split(', ')))
            code = first.get('submission_class_code') or ''
            # 바이오시밀러는 분류가 UNKNOWN 인 BLA 로 들어온다
            novel = bool(re.search(r'TYPE (?:1|1/4|4)$', code)) and not (number.startswith('BLA') and code == 'UNKNOWN')
            out.append({'brand': brand.title(), 'ing': [n for n in names if n], 'date': f'{d[:4]}-{d[4:6]}-{d[6:]}', 'on': any('Discontinued' not in p.get('marketing_status', '') for p in items),
                        'src': 'FDA', 'novel': novel, 'cder': 1, 'co': app.get('sponsor_name', '').title()})
    return out, generic


def purple_url(html):
    found = re.findall(r'https://[^"]*/PurpleBook/(\d{4})/purplebook-search-(\w+)-data-download\.csv', html, re.I)
    year, month = max(found, key=lambda f: (int(f[0]), MONTHS.index(f[1].lower())))
    return re.search(rf'https://[^"]*/PurpleBook/{year}/purplebook-search-{month}-data-download\.csv', html).group(0)


def purple_products(get):
    """CBER 담당(백신·혈액·세포·유전자)만. CDER 생물의약품은 openFDA 쪽에 있다."""
    text = get(purple_url(get(PURPLE).decode('utf-8', 'replace'))).decode('utf-8-sig', 'replace')
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('N/R/U,'))
    group = defaultdict(list)
    for r in csv.DictReader(io.StringIO('\n'.join(lines[start:]))):
        if r.get('Center') == 'CBER' and (r.get('License Type') or r.get('BLA Type') or '').startswith('351(a)') and r.get('Proprietary Name'):
            group[(r['BLA Number'], r['Proprietary Name'])].append(r)
    out = []
    for (_, brand), rows in group.items():
        dates = [d for r in rows if (d := iso(r.get('Approval Date', '')))]
        if dates:
            out.append({'brand': re.sub(r'\s+(?:Trivalent|Quadrivalent)$', '', brand.strip(), flags=re.I), 'ing': [clean(re.sub(r'-[a-z]{4}$', '', rows[0].get('Proper Name', '').replace('–', '-')))], 'date': min(dates),
                        'on': any(r.get('Marketing Status') != 'Disc' and r.get('Licensure') == 'Licensed' for r in rows), 'src': 'FDA', 'novel': True, 'co': rows[0]['Applicant']})
    return out


def ema_products(get):
    sheet = openpyxl.load_workbook(io.BytesIO(get(EMA)), read_only=True).worksheets[0]
    head, out = None, []
    for row in sheet.iter_rows(values_only=True):
        if head is None:
            if row and row[0] == 'Category':
                head = [re.sub(r'\s+', ' ', str(c or '')) for c in row]
            continue
        r = dict(zip(head, row))
        if r.get('Category') != 'Human' or r.get('Generic') == 'Yes' or r.get('Biosimilar') == 'Yes':
            continue
        date = iso(r.get('Marketing authorisation date') or '')
        inn = r.get('International non-proprietary name (INN) / common name') or r.get('Active substance') or ''
        ing = [clean(x) for x in re.split(r'\s*[;/,]\s*', re.sub(r'\([^)]*\)|\[[^\]]*\]', ' ', inn)) if clean(x)][:5]
        if not date or not ing:
            continue
        out.append({'brand': str(r['Name of medicine']).split(' (previously')[0].strip(), 'ing': ing, 'date': date, 'on': r.get('Medicine status') == 'Authorised', 'src': 'EMA',
                    'novel': True, 'co': str(r.get('Marketing authorisation developer / applicant / holder') or '')})
    return out


def p_value(text):
    """(값, 부등호). '<0.001' 은 0.001 미만이므로 유의로 본다."""
    m = re.search(r'([<>≤≥=]*)\s*(\d*\.?\d+(?:[eE]-?\d+)?)', str(text or '').replace(',', '.').replace(' ', ''))
    if not m:
        return None
    try:
        v = float(m[2])
    except ValueError:
        return None
    if '<' in m[1] and 0.01 < v < 0.05:  # '<0.0249' 처럼 결과가 아니라 기준값을 적은 칸
        return None
    return (v, '>' in m[1]) if v <= 1 else None


def verdict(study):
    """1차 지표의 통계 결과: W 모두 유의, P 일부만 유의, L 유의하지 않음, N 비열등성(자동 판정 안 함), '' 판정할 통계 없음."""
    measures = [m for m in study.get('resultsSection', {}).get('outcomeMeasuresModule', {}).get('outcomeMeasures', []) if m.get('type') == 'PRIMARY']
    marks, best, ni = [], None, False
    for m in measures:
        if SAFETY.search(m.get('title', '')):
            continue
        hits = []
        for a in m.get('analyses', []):
            kind = a.get('nonInferiorityType', '')
            p = p_value(a.get('pValue'))
            if ('INFERIOR' in kind or 'EQUIV' in kind) and not (p and p[0] < 0.05 and not p[1]):
                ni = True
                continue
            if p is None:
                continue
            ok = p[0] < 0.05 and not p[1] or p[0] == 0.05 and '<' in str(a.get('pValue'))
            hits.append((not ok, p[0], a))
        if hits:
            top = min(hits, key=lambda h: h[:2])
            marks.append(not top[0])
            if best is None:
                best = (m, top[2])
    if marks:
        mark = 'W' if all(marks) else 'P' if any(marks) else 'L'
    else:
        mark = 'N' if ni else ''
    out = {'v': mark} if mark else {}
    if best:
        m, a = best
        out['m'] = m.get('title', '')[:130]
        out['p'] = str(a.get('pValue', ''))[:12]
        if a.get('paramValue'):
            out['e'] = f"{a.get('paramType', '')[:34]} {a['paramValue']}" + (f" ({a['ciLowerLimit']}~{a['ciUpperLimit']})" if a.get('ciLowerLimit') and a.get('ciUpperLimit') else '')
    return out


VERDICT_FIELDS = ('NCTId,OutcomeMeasureType,OutcomeMeasureTitle,OutcomeAnalysisPValue,OutcomeAnalysisNonInferiorityType,OutcomeAnalysisParamType,'
                  'OutcomeAnalysisParamValue,OutcomeAnalysisCILowerLimit,OutcomeAnalysisCIUpperLimit')


class Entities:
    """승인 제품을 성분(복합제는 성분 묶음) 하나로 모은다."""

    def __init__(self, products, aliases, generic=(), manual=None):
        manual = manual or {}
        self.aliases, self.items, self.brand, self.combo, self.head = aliases, {}, {}, {}, defaultdict(list)
        self.same = {n: g[0] for g in manual.get('same', []) for n in g[1:]}
        self.twin = manual.get('brand_same', {})
        self.drop, self.new = set(manual.get('drop', [])), set(manual.get('new', []))
        products = products + [dict(p, novel=True, co='') for p in manual.get('extra', [])]
        self.raw = {base(i) for p in products for i in p['ing'] if i}
        for p in sorted(products, key=lambda p: (p['src'] != 'FDA', not p['novel'], p['date'])):
            p['brand'] = tidy_brand(p['brand'], p.get('cder'))
            b = norm(p['brand'])
            known = self.brand.get(b) or self.brand.get(norm(self.twin.get(p['brand'].lower(), '')))
            # 같은 상표면 성분 표기가 달라도 같은 약 (백신은 기관마다 성분 이름이 다르다)
            if any('vaccine' in i or 'virus' in i for i in p['ing']) and not p.get('cder'):
                p['ing'] = [p['brand'].lower()]
            key = known[0] if known and p['src'] == 'EMA' else self.key(p['ing'])
            if not key:
                continue
            e = self.items.setdefault(key, {'name': key, 'ing': sorted({self.one(i) for i in p['ing'] if i}), 'products': [], 'novel': False})
            e['novel'] = e['novel'] or p['novel']
            e['products'].append(p)
            if len(b) > 2 and (b not in self.brand or p['novel'] and p['date'] < self.brand[b][1]):
                self.brand[b] = (key, p['date'], p['brand'])
        for b, v in list(self.brand.items()):  # 흡입기·펜 이름을 뗀 상표도 같은 약으로 (Trelegy = Trelegy Ellipta)
            short = re.sub(r'(?:ellipta|diskus|respimat|handihaler|turbuhaler|hfa|kwikpen|flextouch|pak|xr|er)$', '', b)
            if len(short) >= 5:
                self.brand.setdefault(short, v)
        for key, e in self.items.items():
            e['generic'] = frozenset(e['ing']) in generic
            self.combo[frozenset(e['ing'])] = key
            if len(e['ing']) == 1:
                w = e['ing'][0].split()[0]
                if len(w) >= 6 and w not in VAGUE:
                    self.head[w].append(key)
        self.within = {}  # 복합제로만 승인된 성분 → 먼저 승인된 복합제
        for key, e in sorted(self.items.items(), key=lambda kv: min(p['date'] for p in kv[1]['products'])):
            for i in e['ing']:
                if len(e['ing']) > 1 and i not in self.items and len(i) > 6:
                    self.within.setdefault(i, key)
        self.ingredient = {norm(i): i for e in self.items.values() for i in e['ing'] if len(norm(i)) >= 7}

    def one(self, name):
        """성분 하나의 대표 이름."""
        for n in (name, base(name), self.aliases.canon(name), base(self.aliases.canon(name))):
            if n in self.same and (n not in self.raw or self.same[n] in self.raw):
                return self.same[n]
            if n in self.raw:
                return n
        return base(self.aliases.canon(base(self.aliases.canon(name))))

    def key(self, ingredients):
        return ' + '.join(sorted({self.one(i) for i in ingredients if i}))

    def of_member(self, keys):
        """매출표의 상표(들) → 약 묶음 하나. 여러 약을 묶어 적은 이름은 첫 약으로 본다."""
        hits = [self.brand[k][0] for k in keys if k in self.brand]
        if hits:
            return hits[0], len(set(hits)) > 1
        names = [self.ingredient[k] for k in keys if k in self.ingredient]
        whole = self.combo.get(frozenset(names))
        return whole or next((self.combo[frozenset([n])] for n in names if frozenset([n]) in self.combo), None), False

    def find(self, name):
        """이름 하나 → 승인된 약의 열쇠, '' (이미 있는 약의 조합·제형이지만 어느 것인지 모름), None (승인 목록에 없는 새 이름)."""
        name = self.same.get(name, name)
        if name in self.items:
            return name
        n = self.one(name)
        if n in self.items:
            return n
        for b in (norm(name), norm(n)):
            if b in self.brand:
                return self.brand[b][0]
        if n in self.new or name in self.new:
            return None
        if n in self.within:
            return self.within[n]
        # 등록 자료에서 같은 약으로 묶인 다른 이름 중에 상표나 승인 성분이 있으면 그 약
        near = {self.brand[norm(m)][0] for m in self.aliases.members.get(name, ()) if norm(m) in self.brand} or {m for m in self.aliases.members.get(name, ()) if m in self.items}
        if len(near) == 1:
            return next(iter(near))
        words = re.findall(r'[a-z][a-z0-9-]+', n)
        if PAYLOAD.search(n):
            return None
        hits = {}
        for w in words:
            w = base(w)
            near = self.head.get(w) or ([self.brand[w][0]] if len(w) >= 6 and w in self.brand and w not in VAGUE else [])
            if near:
                exact = [k for k in near if k == w]
                hits[w] = exact[0] if exact else near[0] if len(near) == 1 else ''
        if len(hits) == 1:
            w, key = next(iter(hits.items()))
            rest = [x for x in words if base(x) != w and x not in SHAPE and not SALT.search(' ' + x)]
            return key if not rest else ''
        if hits:
            return ''
        return '' if any(self.combo.get(frozenset([base(w)])) for w in words if len(w) >= 6 and w not in VAGUE) else None

    def of_trial(self, test):
        """시험약 목록 → 약 이름들. 승인된 복합제의 성분이 모두 들어 있으면 그 복합제로 본다."""
        out, fresh = [], []
        for d in test:
            d = self.same.get(d, d)
            if d in self.drop or self.one(d) in self.drop:
                continue
            hit = self.find(d)
            if not hit:
                pieces = [x for x in (clean(y) for y in re.split(r'\s*[+/,;，&]\s*|\s+(?:and|with|plus|or|in)\s+', d)) if len(x) > 2]
                if len(pieces) > 1:
                    found = [self.find(x) for x in pieces]
                    fresh += [self.one(x) for x, f in zip(pieces, found) if f is None and x not in self.drop]
                    out += [f for f in found if f]
                    continue
            if hit:
                out.append(hit)
            elif hit is None:
                fresh.append(self.one(d))
        if len(out) > 1:
            whole = self.combo.get(frozenset(i for k in out for i in self.items[k]['ing']))
            if whole:
                out = [whole]
        return list(dict.fromkeys(out + fresh))


def approval(entity, src):
    """[첫 승인일, 상표, 판매 중 여부]"""
    items = [p for p in entity['products'] if p['src'] == src]
    novel = [p for p in items if p['novel']] or items
    if not items:
        return None
    first = min(novel, key=lambda p: p['date'])
    return [first['date'], first['brand'], int(any(p['on'] for p in items) or src == 'FDA' and entity.get('generic', False))]


def outcome_of(fda, ema, counts):
    if fda or ema:
        return 'sold' if (fda and fda[2]) or (ema and ema[2]) else 'pulled'
    if counts['W']:
        return 'met'
    if counts['L'] or counts['P']:
        return 'missed'
    return 'unknown'


def medicare(get, urls):
    """{정규화한 상표: {연도: 달러}} — 파트 D(약국)와 B(병원 주사)를 더한 값. 리베이트를 빼기 전 금액."""
    total, label = defaultdict(lambda: defaultdict(float)), {}
    for url in urls:
        for r in csv.DictReader(io.StringIO(get(url).decode('utf-8-sig', 'replace'))):
            if r.get('Mftr_Name', 'Overall') != 'Overall':
                continue
            brand = r['Brnd_Name'].strip(' *')
            for k, v in r.items():
                if k and k.startswith('Tot_Spndng_') and v:
                    total[norm(re.sub(r'\b(?:pen|flextouch|kwikpen|sureclick|pushtronex|solostar|hfa|flexpen|penfill|respimat|ellipta|autoinjector|pfs|\(cf\))\b', '', brand, flags=re.I))][int(k[-4:])] += float(v)
    return total


def medicare_urls(get):
    doc = json.loads(get('https://data.cms.gov/data.json'))
    out = []
    for part in ('D', 'B'):
        for d in doc['dataset']:
            if d['title'].startswith(f'Medicare Part {part} Spending by Drug'):
                out.append(next(x['downloadURL'] for x in d['distribution'] if (x.get('downloadURL') or '').endswith('.csv')))
                break
    return [urllib.parse.quote(u, safe=':/%') for u in out]
