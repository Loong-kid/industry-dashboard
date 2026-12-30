"""자본시장활성화 TF · 자사주비율. DART share classes + KIND executions and effective cancellations."""
from collections import defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
import time

from bs4 import BeautifulSoup
import requests
import xlrd

import fetch_buybacks as kind
from fetch_parent_stakes import market_list

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/capital_market/treasury_ratio.json'
DART = 'https://opendart.fss.or.kr/disclosureinfo/biz/'
REPORTS = ('11011', '11012', '11013', '11014')


def count(value):
    if isinstance(value, (int, float)) and value >= 0 and int(value) == value:
        return int(value)
    text = kind.compact(str(value)).replace(',', '')
    return int(text) if text.isdigit() else None


def share_rows(sheet):
    """Ⅳ issued, Ⅴ treasury, Ⅵ outstanding. A dash alone does not establish zero."""
    if sheet.nrows < 3 or sheet.ncols != 16 or '자기주식수' not in kind.compact(sheet.cell_value(2, 14)):
        raise ValueError('Unexpected OpenDART share export')
    for i in range(3, sheet.nrows):
        row = sheet.row_values(i)
        code, day, label = row[1], row[4], kind.compact(row[5])
        issued, held, floating = map(count, row[13:16])
        if not issued or not re.fullmatch('[0-9A-Z]{6}', code) or label in ('비고', '합계'):
            continue
        if held is None and row[14] == '-' and floating == issued:
            held = 0
        if held is None or issued - held != floating:
            continue
        common = '보통' in label or re.fullmatch('의결권이?있는주식수?', label)
        if not common and not re.search('우선|종류주|의결권없는', label):
            continue
        yield code, date.fromisoformat(day).isoformat(), bool(common), label, issued, held


def reports(today):
    # Non-December fiscal years may use any of the four report types for a given quarter.
    with requests.Session() as session:
        session.headers.update({'Referer': DART + 'main.do', 'User-Agent': 'Mozilla/5.0'})
        for year in [today.year - 1, today.year]:
            if year == today.year and today.month == 1:
                continue
            for report in REPORTS:
                if year < today.year and today.month >= 7 and report != '11011':
                    continue
                time.sleep(1)
                res = session.post(DART + 'ExcelDownload.do', timeout=90, data=dict(
                    textCrpCik='', selectYear=year, reportCode=report, gubun='LA', corpType=['P', 'A']))
                res.raise_for_status()
                sheet = xlrd.open_workbook(file_contents=res.content).sheet_by_index(0)
                yield from share_rows(sheet)


def latest(stocks, observations, day):
    """Match preferred issues separately. Never allocate a pooled amount across preferred lines."""
    by_issuer = defaultdict(list)
    for code in stocks:
        if code[-1] != '0':
            by_issuer[code[:5] + '0'].append(code)
    candidates = defaultdict(lambda: defaultdict(set))
    for code, asof, common, label, issued, held in observations:
        if asof > day or code not in stocks:
            continue
        if not common:
            prefs = by_issuer[code]
            named = [p for p in prefs if kind.compact(stocks[p]['name']) in label]
            same = [p for p in prefs if stocks[p]['shares'] == issued]
            if len(prefs) > 1 and not held and sum(stocks[p]['shares'] or 0 for p in prefs) == issued:
                # A zero pool is unambiguous when all listed share counts reconcile.
                for p in prefs:
                    if stocks[p]['shares']:
                        candidates[p][asof].add((stocks[p]['shares'], 0))
                continue
            if len(named) == 1:
                code = named[0]
            elif len(same) == 1:
                code = same[0]
            elif len(prefs) == 1 and held and issued - held == stocks[prefs[0]]['shares']:
                # Provisional only. Require a matching preferred-share cancellation below.
                code = prefs[0]
            else:
                continue
        candidates[code][asof].add((issued, held))
    out = {}
    for code, periods in candidates.items():
        asof = max(periods)
        values = periods[asof]
        if len(values) == 1:
            issued, held = next(iter(values))
            out[code] = dict(asof=asof, issued=issued, held=held)
    return out


def parse_change(html, code):
    """Only 변경상장(주식소각). Confirm the common issue, reduction and post-listing total."""
    soup = BeautifulSoup(html, 'html.parser')
    text = kind.compact(soup.get_text(' ', strip=True))
    if '주식소각' not in text or 'A' + code not in text:
        return None
    # KOSPI free text includes multiple share classes, each with its own change.
    share_class = '보통주'
    if not code.endswith('0'):
        tag = re.search(r'(\d*우선주|종류주식\d+)(?:\(신형\))?표준코드[^▶]*?단축코드:A' + code, text)
        if not tag and text.count('단축코드:') == 1:
            tag = re.search(r'기명식(\d*우선주)', text)
        if not tag:
            return None
        share_class = tag[1]
    m = re.search(share_class + r'(?:\(신형\))?[:：]?([\d,]+)주[→➔]([\d,]+)주[▶-]?변경주식수[:：]?-([\d,]+)주', text)
    if m:
        before, after, cancelled = map(count, m.groups())
        listed = kind.date_in(text.partition('변경상장일')[-1])
        retired = kind.date_in(text.partition('소각일')[-1])
    elif share_class != '보통주':
        return None
    else:
        # KOSDAQ tables have separate sections for changes and the new totals.
        rows = [[kind.compact(c.get_text()) for c in tr.find_all(['td', 'th'])] for tr in soup.select('tr')]
        changes = [r for r in rows if len(r) == 3 and r[:2] == ['보통주', 'A' + code] and r[2].startswith('-')]
        totals = [r for r in rows if len(r) == 3 and r[0] == '보통주' and count(r[1])]
        reasons = [r for r in rows if r[:2] == ['보통주', '주식소각']]
        if not changes or len(changes) != len(totals) or not reasons:
            return None
        quantities = [count(r[2][1:]) for r in changes]
        totals = [count(r[1]) for r in totals]
        if not all(quantities) or any(totals[i-1] - quantities[i] != totals[i] for i in range(1, len(totals))):
            return None
        cancelled, after = sum(quantities), totals[-1]
        before = cancelled + after
        listed = next((kind.date_in(r[-1]) for r in rows if r and r[0].endswith('.상장일')), None)
        stamps = {r[-1] for r in reasons}
        stamp = re.search(r"(\d{2})[.](\d{2})[.](\d{2})", reasons[0][-1]) if len(stamps) == 1 else None
        retired = '20' + '-'.join(stamp.groups()) if stamp else None
    if not listed or not after or not cancelled or before != after + cancelled:
        return None
    return dict(listed=listed, retired=retired, after=after, shares=cancelled)


def reconcile(report, listed, day, changes, buys):
    """Rebuild from the filing every time. Only apply a continuous, fully reconciled chain."""
    held, issued, asof = report['held'], report['issued'], report['asof']
    current = issued
    applied = []
    for event in sorted(changes, key=lambda x: (x['listed'], -x['after'])):
        if not asof < event['listed'] <= day or (event['retired'] and event['retired'] <= asof):
            continue
        if event['after'] + event['shares'] == current:
            current = event['after']
            applied.append(event['receipt'])
    if current != listed:
        return {'check': True}
    cancelled = issued - current
    bought = sum(b['shares'] for b in buys)
    remaining = held + bought - cancelled
    if not 0 <= remaining <= current:
        return {'check': True}
    return dict(applied=applied, bought=bought, cancelled=cancelled) if bought or cancelled else {}


def direct_buys(code, name, asof, declarations, previous=(), cutoff=''):
    # A cumulative observation spanning the filing cutoff would count earlier fills twice.
    # Keep completed fills that aged out of the rolling KIND window until a new filing absorbs them.
    matches = {b['id']: b for b in previous if b['declared'] < cutoff and b['start'] > asof}
    for r in declarations:
        if (r['issuer_id'] + '0' == code and kind.compact(r['corp_name']) == kind.compact(name)
                and r['method'] == 'direct' and r['start_date'] > asof and r.get('executed_shares')):
            matches[r['id']] = dict(id=r['id'], declared=r.get('declared_date', r['start_date']),
                                    start=r['start_date'], shares=r['executed_shares'], receipt=r.get('receipt'))
    return list(matches.values())


def notices(start, end):
    with kind.session() as session:
        for name in ['변경상장', '자기주식처분결과']:
            for notice in kind.decision_list(session, start, end, name):
                title = kind.compact(notice['title'])
                if '자회사의' in title or (name != '변경상장' and '우선주' in title):
                    continue
                if name == '변경상장' and '주식소각' not in title:
                    continue
                yield notice['issuer_id'] + '0', name, notice['disclosed'], notice['receipt']


def collect_events(stocks, base, listings, cache, read):
    changes = defaultdict(list)
    disposals = {}
    unresolved = defaultdict(list)
    issues = defaultdict(list)
    for code in base:
        issues[code[:5]].append(code)
    for code, name, day, receipt in listings:
        if name == '자기주식처분결과':
            if code in base and day > base[code]['asof']:
                disposals[code] = max(disposals.get(code, ('', '')), (day, receipt))
            continue
        html = None
        for issue in issues[code[:5]]:
            report = base[issue]
            if day <= report['asof'] or stocks[issue]['shares'] == report['issued']:
                continue
            item = cache.get((issue, receipt))
            if not item:
                html = html or read(receipt)
                if 'A' + issue not in kind.compact(html):
                    continue
                item = parse_change(html, issue)
            if item:
                changes[issue].append(dict(item, receipt=receipt))
            else:
                unresolved[issue].append(receipt)
    return changes, disposals, unresolved


def build(stocks, base, events, tracker, today, previous=()):
    changes, disposals, unresolved = events
    rows = []
    filings = {}
    carried = {r['code']: r['buys'] for r in previous if r.get('buys')}
    for source in ('parent_investees', 'subsidiary_holders'):
        path = ROOT / 'data/_dart' / (source + '.json')
        for code, info in json.loads(path.read_bytes())['rows'].items():
            if info.get('rcept_no'):
                filings[code, info['asof']] = info['rcept_no']
    for code, meta in sorted(stocks.items()):
        row = dict(code=code, name=meta['name'], market=meta['market'])
        rows.append(row)
        report = base.get(code)
        if not report:
            continue
        update = reconcile(report, meta['shares'], today, changes[code], [])
        if code[-1] != '0' and update.get('check'):
            continue
        row.update(report)
        receipt = filings.get((code[:5] + '0', report['asof']))
        if receipt:
            row['report'] = receipt
        if changes[code]:
            row['changes'] = sorted(changes[code], key=lambda c: c['receipt'])
        if unresolved[code]:
            row['unresolved'] = sorted(unresolved[code])
        if code in disposals:
            row['disposal'] = disposals[code][1]
        buys = direct_buys(code, meta['name'], report['asof'], tracker['rows'],
                           carried.get(code, ()), tracker['coverage']['from_date'])
        if buys:
            row['buys'] = buys
        row.update(reconcile(report, meta['shares'], today, changes[code], buys) if buys else update)
    return dict(id='treasury_ratio', name='종목별 자사주 보유비율', updated=today, fetched=today,
                tracker_updated=tracker['updated'], fetched_at=datetime.now(kind.KST).isoformat(timespec='seconds'), rows=rows)


def validate(doc):
    rows = doc['rows']
    if len(rows) < 2400 or len(rows) != len({r['code'] for r in rows}):
        raise ValueError('Incomplete exchange coverage')
    cutoff = (date.fromisoformat(doc['updated']) - timedelta(days=300)).isoformat()
    if sum(r.get('asof', '') >= cutoff for r in rows) < len(rows) * .8:
        raise ValueError('Stale or truncated OpenDART data')
    for row in rows:
        if 'asof' not in row:
            continue
        n = row.get('cancelled', 0)
        if not (0 <= row['held'] <= row['issued'] and
                0 <= row['held'] + row.get('bought', 0) - n <= row['issued'] - n and row['issued'] > n):
            raise ValueError('Invalid share totals: ' + row['code'])


def main():
    today = datetime.now(kind.KST).date()
    day = today.isoformat()
    stocks = market_list(include_unpriced=True)
    base = latest(stocks, reports(today), day)
    old = json.loads(OUT.read_bytes())['rows'] if OUT.exists() else []
    cache = {(r['code'], c['receipt']): c for r in old for c in r.get('changes', [])}
    kind.CACHE.mkdir(parents=True, exist_ok=True)
    listings = notices((today - timedelta(days=300)).isoformat(), day)
    events = collect_events(stocks, base, listings, cache, lambda r: kind.kind_document(r)[2])
    tracker = json.loads(kind.OUT.read_bytes())
    doc = build(stocks, base, events, tracker, day, old)
    validate(doc)
    write(doc)
    print(f"{len(stocks)} stocks, {sum('asof' in r for r in doc['rows'])} reported, {sum(bool(r.get('cancelled')) for r in doc['rows'])} adjusted for cancellation")


def write(doc):
    tmp = OUT.with_suffix('.tmp')
    header = json.dumps({k: v for k, v in doc.items() if k != 'rows'}, ensure_ascii=False)
    tmp.write_text(header[:-1] + ',\n"rows": [\n' + ',\n'.join(
        json.dumps(r, ensure_ascii=False) for r in doc['rows']) + '\n]}\n', encoding='utf8')
    tmp.replace(OUT)


if __name__ == '__main__':
    main()
