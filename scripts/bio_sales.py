# -*- coding: utf-8 -*-
"""회사 공시의 매출 항목(bio_sec.facts)을 상표별 연 매출로 정리한다.

결과: data/bio/sales_sec.json — 회사마다 읽은 공시 번호와 {상표 열쇠: {연도: [금액, 미국 금액]}} (공시 통화 그대로).
환산과 약 묶기는 fetch_bio.py 가 한다. 새 공시가 없으면 아무것도 받지 않는다.
"""
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import bio_sec
from bio_past import norm

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data' / 'bio' / 'sales_sec.json'
MANUAL = ROOT / 'manual' / 'bio'
GEO = re.compile(r'Geograph|MarketsOfCustomers|Countr|Region', re.I)
BAD_AXIS = re.compile(r'Counterparty|MajorCustomers|Collaborat|RelatedPart|BusinessAcquisition|Restat|Scenario|Adjustment|Concentration|LegalEntity|DisposalGroup|Subsequent|Range|License|Award|IncomeStatementLocation|TypeOfArrangement|Litigation|VariableInterest', re.I)
FILLER = re.compile(r'hivproducts?|hcvproducts?|antiviralproducts?|celltherapyproducts?|otherproducts?|direct|international|intravenous|injection|domain|group|collection|vaccine|aesthetic|therapeutic|product|sales|revenue|total|net|family|franchise|and|alliance|brand|worldwide|global|member|segment|trademark|us|usa|inc|the|of|in|from|for|royalty')
NOT_BRAND = {'fluenz', 'other', 'product', 'products', 'oncology', 'immunology', 'total', 'vaccines', 'royalty', 'license', 'service', 'services', 'pharmaceuticals', 'pharmaceutical', 'insulin', 'specialty', 'neuroscience', 'general', 'advanced', 'member', 'corporate', 'legacy', 'surgery', 'vision', 'consumer', 'rest', 'focus', 'balance', 'premier', 'prime', 'international', 'collaboration', 'contract', 'manufacturing', 'respiratory', 'livestock', 'transition', 'alliance', 'virology', 'hematology', 'diabetes', 'established', 'emerging'}


class Members:
    """XBRL 구성원 이름 → 상표 열쇠. 여러 상표를 이어 쓴 이름은 전부 돌려준다."""

    def __init__(self, brands, manual, ingredients=()):
        self.ingredients = {i for i in ingredients if i not in brands and i not in NOT_BRAND and not re.search(r'insulin|vaccine|albumin|globulin|estrogen|interferon|antibod|factor', i)}
        self.brands = {b for b in brands if len(b) >= 4 and b not in NOT_BRAND} | self.ingredients
        self.manual = {norm(k): v for k, v in manual.items()}
        self.long = defaultdict(list)
        for b in self.brands:
            if len(b) >= 5:
                self.long[b[:4]].append(b)
        for v in self.long.values():
            v.sort(key=len, reverse=True)

    def find(self, member):
        s = re.sub(r'member$', '', norm(member))
        if s in self.manual:
            v = self.manual[s]
            return [] if not v else [norm(x) for x in (v if isinstance(v, list) else [v])]
        if s in self.brands:
            return [s]
        out, rest, i = [], '', 0
        while i < len(s):
            hit = next((b for b in self.long.get(s[i:i + 4], []) if s.startswith(b, i)), None)
            if hit:
                out.append(hit)
                i += len(hit)
            else:
                rest += s[i]
                i += 1
        if not out:
            return []
        rest = re.sub(r'\d', '', FILLER.sub('', rest))
        out = [x for x in out if x not in self.ingredients] or out  # 상표 옆에 성분명을 같이 적은 경우
        return list(dict.fromkeys(out)) if len(rest) <= 3 else []


def year_of(end):
    return (date.fromisoformat(end) - timedelta(days=183)).year


def condense(rows, members, misses=None):
    """공시 하나 → {상표들(|로 이음): {(시작, 끝): {'t': 전체, 'us': 미국, 'cur': 통화}}}"""
    found = defaultdict(lambda: defaultdict(lambda: {'plain': [], 'us': [], 'ex': []}))
    currency, reach = {}, defaultdict(set)
    for tag, start, end, dims, cur, value in rows:
        if any(BAD_AXIS.search(a) for a in dims):
            continue
        geo, brands = '', []
        for axis, member in dims.items():
            if GEO.search(axis):
                geo = member
                continue
            hit = members.find(member)
            if hit:
                brands = hit
            elif misses is not None and re.search(r'Product|Service', axis):
                misses[member] = max(misses.get(member, 0), value)
        if not brands:
            continue
        key = '|'.join(brands)
        slot = found[key][(start, end)]
        currency[(key, start, end, cur)] = True
        slot.setdefault('cur', cur)
        reach[tag].add(key)
        if cur != slot['cur']:
            continue
        if not geo:
            slot['plain'].append((tag, value))
        elif re.fullmatch(r'US|UnitedStates(?:OfAmerica)?(?:Member)?', geo):
            slot['us'].append((tag, value))
        elif re.fullmatch(r'(?:NonUs|International|RestOfTheWorld|RestOfWorld|OutsideUnitedStates|OutsideTheUnitedStates|ExUs|OutsideOfUS|NonUSCountries|OtherCountries)(?:Member)?', geo, re.I):
            slot['ex'].append((tag, value))

    def pick(pairs, default=None):
        """본문 속 '매출 감소액' 같은 숫자를 피하려고, 여러 약에 두루 쓰인 매출 항목의 값을 고른다."""
        if not pairs:
            return default
        best = max(len(reach[t]) for t, _ in pairs)
        return max(v for t, v in pairs if len(reach[t]) == best)

    out = {}
    for key, periods in found.items():
        for period, s in periods.items():
            us = pick(s['us'])
            total = pick(s['plain'])
            if total is None:
                if us is None:
                    continue
                total = us + pick(s['ex'], 0)
            out.setdefault(key, {})[period] = {'t': total, 'us': us, 'cur': s['cur']}
    return out


def merge(record, filing, form, rep, members, misses=None):
    """record['b'] 에 연 매출을, 10-Q 면 record['ytd'] 에 올해 누적과 지난해 같은 기간을 넣는다."""
    got = condense(filing, members, misses)
    if form == '10-Q':
        ytd = {}
        for key, periods in got.items():
            here = [p for p in periods if p[1] == rep]
            if not here:
                continue
            p = min(here)  # 가장 일찍 시작한 것 = 연초부터 누적
            span = (date.fromisoformat(p[1]) - date.fromisoformat(p[0])).days
            back = [q for q in periods if abs((date.fromisoformat(p[1]) - date.fromisoformat(q[1])).days - 365) < 12 and abs((date.fromisoformat(q[1]) - date.fromisoformat(q[0])).days - span) < 12]
            ytd[key] = [periods[p]['t'], periods[back[0]]['t'] if back else None, span]
            record['cur'] = periods[p]['cur']
        record['ytd'] = {'end': rep, 'v': ytd}
        return
    for key, periods in got.items():
        for (start, end), v in periods.items():
            if (date.fromisoformat(end) - date.fromisoformat(start)).days < 345:
                continue
            y = str(year_of(end))
            record['cur'] = v['cur']
            old = record['b'].setdefault(key, {}).get(y)
            if old is None or old[2] <= rep:  # 나중 공시가 고쳐 쓴 값을 따른다
                record['b'][key][y] = [v['t'], v['us'], rep]


def whole_company(cik, tag, until=9999):
    """약이 하나뿐인 회사: 회사 전체 제품 매출을 연도별로."""
    facts = json.loads(bio_sec.get(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json'))['facts']
    out = {}
    for ns in facts.values():
        for x in ns.get(tag, {}).get('units', {}).get('USD', []):
            if x['form'] in ('10-K', '20-F') and x.get('start') and 345 <= (date.fromisoformat(x['end']) - date.fromisoformat(x['start'])).days <= 380:
                y = year_of(x['end'])
                if y <= until and x['val'] > 0:
                    out[str(y)] = [x['val'], None, x['filed']]
    return out


def update(entities, cache=None, log=print):
    """새 공시만 읽어 sales_sec.json 을 고친다. 반환: {회사 이름: record}"""
    doc = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {'filers': {}}
    filers = json.loads((MANUAL / 'sec_filers.json').read_text(encoding='utf-8'))['filers']
    rules = json.loads((MANUAL / 'sales_members.json').read_text(encoding='utf-8'))
    members = Members(entities.brand, rules['members'], entities.ingredient)
    own = {n: Members(entities.brand, {**rules['members'], **m}, entities.ingredient) for n, m in rules.get('by_company', {}).items()}
    misses, failed = {}, []
    for cik, name, *past in filers:
        rec = doc['filers'].get(str(cik))
        if past and rec:
            continue
        try:
            if cache and (cache / f'{cik}.json').exists():
                rows = [tuple(r) for r in json.loads((cache / f'{cik}.json').read_text())['rows']]
            else:
                _, rows = bio_sec.filings(cik)
            rec = rec or {'n': name, 'seen': [], 'b': {}}
            rec['n'] = name
            before = len(rec['seen'])
            for form, rep, acc in reversed(bio_sec.pick(rows)):
                if acc in rec['seen'] or rec['seen'] and form != '10-Q' and rep <= rec.get('upto', ''):
                    continue
                path = cache and cache / f'{cik}_{acc}.json'
                if path and path.exists():
                    facts = json.loads(path.read_text())['f']
                else:
                    blob = bio_sec.instance(cik, acc)
                    facts = bio_sec.facts(blob) if blob else []
                mine = {}
                merge(rec, facts, form, rep, own.get(name, members), mine)
                for k, v in mine.items():
                    misses[(name, k)] = max(misses.get((name, k), 0), v)
                rec['seen'] = (rec['seen'] + [acc])[-24:]
                if form != '10-Q':
                    rec['upto'] = max(rec.get('upto', ''), rep)
            if name in rules.get('whole', {}) and len(rec['seen']) != before:
                brand, tag, *until = rules['whole'][name]
                rec['b'] = {norm(brand): whole_company(cik, tag, *until)}
                rec['cur'] = 'USD'
                rec.pop('ytd', None)
            for bad in rules.get('drop', {}).get(name, []):
                rec['b'].pop(bad, None)
                rec.get('ytd', {}).get('v', {}).pop(bad, None)
            for key, years in rules.get('drop_years', {}).get(name, {}).items():
                for y in years:
                    rec['b'].get(key, {}).pop(str(y), None)
            doc['filers'][str(cik)] = rec
        except Exception as e:  # 한 회사가 막혀도 나머지와 기존 값은 남긴다
            failed.append(f'{name}: {type(e).__name__} {e}')
    if len(failed) > len(filers) / 2:
        log('SEC 접속 실패가 많다: ' + '; '.join(failed[:3]))
    lines = ',\n'.join(f'{json.dumps(k)}:{json.dumps(v, ensure_ascii=False, separators=(",", ":"))}' for k, v in doc['filers'].items())
    OUT.write_text('{"source":"SEC EDGAR XBRL","filers":{\n' + lines + '\n}}\n', encoding='utf-8', newline='\n')
    return doc['filers'], misses, failed
