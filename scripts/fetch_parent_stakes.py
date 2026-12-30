"""Which listed company owns how much of which listed company (자본시장활성화 TF > 모회사·자회사 시총).

Two OpenDART tables describe the same stake, and they check each other:
  "최대주주 현황" (hyslrSttus) of the subsidiary: its largest shareholder and affiliates, in every periodic report.
      It decides a stake whenever it names the parent, and it separates a listed company from a private namesake.
  "타법인 출자현황" (otrCprInvstmntSttus) of the parent: everything it holds, in business and half-year reports only.
      It adds stakes outside the largest-shareholder group, if the share count agrees with the stake.

Outputs
  data/_dart/listed_legal_names.json   stock code -> DART corp code and every name seen (listed name, legal name)
  data/_dart/parent_investees.json     raw Korean-named investees (>= 1%) per company, with report date and number
  data/_dart/subsidiary_holders.json   raw largest-shareholder rows that carry a listed company's name (no individuals)
  data/capital_market/parent_stakes.json   both matched to listed stocks: parent -> listed holdings

Matching is separate from collecting, so a subsidiary that lists later is matched from the stored raw rows.

    DART_API_KEY=... python scripts/fetch_parent_stakes.py          # only companies with a new report
    DART_API_KEY=... python scripts/fetch_parent_stakes.py --full   # every listed company
    (the first run picks up where an interrupted one stopped)
    python scripts/fetch_parent_stakes.py --match                   # no DART calls, rematch stored rows
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import zipfile

import requests

from fetch_capital_market import KST
from fetch_preferred import LIST, MARKETS, fetch

ROOT = Path(__file__).resolve().parents[1]
NAMES = ROOT / 'data/_dart/listed_legal_names.json'
RAW = ROOT / 'data/_dart/parent_investees.json'
HOLDERS = ROOT / 'data/_dart/subsidiary_holders.json'
OUT = ROOT / 'data/capital_market/parent_stakes.json'
API = 'https://opendart.fss.or.kr/api/'
MIN_PCT = 1.0
PACE = 0.3  # seconds between OpenDART calls (about 200 a minute); bursts get the address blocked for a while
BLOCKED_AFTER = 8  # failed calls in a row that mean the address is blocked: stop asking and keep what was read
LOOKBACK = 10  # days re-read on every incremental run; report tables reach the API a little after filing
MAX_READS = 1200  # companies per table and run (filing deadlines); the look-back brings the rest in on the next days

LETTERS = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ', (
    '에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 제트').split()))
# Listed names whose legal spelling is a word, not spelled-out letters.
WORDS = {'POSCO': '포스코', 'NAVER': '네이버', 'KISCO': '키스코'}


def market_list(*, include_unpriced=False):
    """code -> name, market, close, common-stock market cap (won), listed shares, last trade time, market status."""
    stocks = {}
    for market in MARKETS:
        page = 1
        while True:
            data = fetch(LIST.format(market=market), page=page, pageSize=100).json()
            for s in data['stocks']:
                cap, close = int(s.get('marketValueRaw') or 0), float(s.get('closePriceRaw') or 0)
                if s.get('stockEndType') == 'stock' and (include_unpriced or (cap > 0 and close > 0)):
                    stocks[s['itemCode']] = {'name': s['stockName'], 'market': market, 'close': close, 'cap': cap,
                                             'shares': round(cap / close) if cap and close else None, 'traded_at': s.get('localTradedAt') or '',
                                             'status': s.get('marketStatus')}
            if page * 100 >= int(data['totalCount']):
                break
            page += 1
    if len(stocks) < 2000:
        raise ValueError(f'Only {len(stocks)} listed stocks; the listing feed looks truncated')
    return stocks


turn = threading.Lock()
streak = 0  # consecutive failed calls


def dart(path, **params):
    """GET an OpenDART endpoint. Errors never carry the URL, because the URL holds the key."""
    global streak
    key = os.environ.get('DART_API_KEY')
    if not key:
        raise SystemExit('DART_API_KEY is not set')
    problem = 'blocked'
    for attempt in range(4):
        if streak >= BLOCKED_AFTER:
            break
        with turn:
            time.sleep(PACE)
        try:
            response = requests.get(API + path, params={'crtfc_key': key, **params}, timeout=(10, 60))
            if response.status_code == 200:
                streak = 0
                return response
            problem = f'HTTP {response.status_code}'
        except requests.RequestException as error:
            problem = type(error).__name__
        streak += 1
        time.sleep(4 * 2 ** attempt)
    raise RuntimeError(f'OpenDART {path} failed: {problem}')


def dart_json(path, **params):
    data = dart(path, **params).json()
    if data.get('status') not in ('000', '013'):  # 013 = no data
        raise RuntimeError(f"OpenDART {path}: status {data.get('status')}")
    return data


def normalize(name):
    """Comparable company name: no corporate form, notes or punctuation, Latin letters spelled in Hangul."""
    text = name.upper().replace('㈜', '').replace('＆', '&')
    text = re.sub(r'\(\s*주\s*\)|주식회사|\(\s*株\s*\)|\(유\)|유한회사', '', text)
    text = re.sub(r'\([^)]*\)|\[[^]]*\]', '', text)  # (*), (주1), former names
    text = re.sub(r'(보통주|주식|\*+|주\d+\)?)\s*$', '', text.strip())
    for word, spoken in WORDS.items():
        text = text.replace(word, spoken)
    text = text.replace('&', '앤')
    text = ''.join(LETTERS.get(c, c) for c in text)
    return re.sub(r'[^0-9가-힣]', '', text)


def is_preferred(name):
    """Marked as preferred in words. A bare suffix (하이트진로(주)우) needs no rule: it matches no common stock's name."""
    return bool(re.search(r'우선|\(\s*우\s*\)|종류주', name))


def number(text):
    text = re.sub(r'[,\s%주]', '', str(text or ''))
    return float(text) if re.fullmatch(r'-?\d+(\.\d+)?', text) else None


def investees(rows):
    """Korean-named investee rows with a stake of at least MIN_PCT (or an unreadable stake but a share count)."""
    kept = []
    for row in rows:
        name = re.sub(r'\s+', ' ', row.get('inv_prm') or '').strip()
        if not re.search('[가-힣]', name) and not re.search(r'㈜|\(주\)', name) and not re.fullmatch(r'[A-Z&]{2,8}', name):
            continue
        if normalize(name) in ('', '합계', '소계', '계', '총계'):
            continue
        pct, shares = number(row.get('trmend_blce_qota_rt')), number(row.get('trmend_blce_qy'))
        if (pct is None and not shares) or (pct is not None and pct < MIN_PCT and pct > 0.6):
            continue
        if pct == 0 and not shares:
            continue
        kept.append({'name': name, 'pct': pct, 'shares': int(shares) if shares else None,
                     'purpose': re.sub(r'\s+', '', row.get('invstmnt_purps') or '')})
    return kept


def report_of(corp, today):
    """Latest business or half-year report with a filled table."""
    y = today.year
    best = None
    for year, code in ((y, '11012'), (y - 1, '11011'), (y - 1, '11012')):
        rows = dart_json('otrCprInvstmntSttus.json', corp_code=corp, bsns_year=year, reprt_code=code).get('list', [])
        filled = [r for r in rows if (r.get('inv_prm') or '-').strip() not in ('-', '합계', '합 계', '계')]
        if rows and best is None:
            best = (rows, code)
        if filled:
            return {'asof': filled[0]['stlm_dt'], 'rcept_no': filled[0]['rcept_no'], 'report': code,
                    'investees': investees(filled)}
    if best:  # filed the table, holds nothing
        return {'asof': best[0][0]['stlm_dt'], 'rcept_no': best[0][0]['rcept_no'], 'report': best[1], 'investees': []}
    return {'asof': None, 'rcept_no': '', 'report': None, 'investees': []}  # read again once it files a report


def holders_of(corp, today, listed):
    """Largest-shareholder rows of the latest periodic report that carry a listed company's name."""
    y = today.year
    ends = [(date(y, 9, 30), y, '11014'), (date(y, 6, 30), y, '11012'), (date(y, 3, 31), y, '11013'),
            (date(y - 1, 12, 31), y - 1, '11011'), (date(y - 1, 9, 30), y - 1, '11014')]
    for end, year, code in ends:
        if end >= today:
            continue
        rows = dart_json('hyslrSttus.json', corp_code=corp, bsns_year=year, reprt_code=code).get('list', [])
        rows = [r for r in rows if normalize(r.get('nm') or '') not in ('', '계', '합계', '소계', '총계')]
        if rows:
            return {'asof': rows[0]['stlm_dt'], 'rcept_no': rows[0]['rcept_no'], 'holders': holders(rows, listed)}
    return {'asof': None, 'rcept_no': '', 'holders': []}


def holders(rows, listed):
    kept = []
    for row in rows:
        name = re.sub(r'\s+', ' ', row.get('nm') or '').strip()
        kind, relation = row.get('stock_knd') or '', row.get('relate') or ''
        if normalize(name) not in listed or re.search('우선|종류|없는|상환|전환', kind) or re.search('임원|친인척|친족|배우자|자녀', relation):
            continue
        # a dash is a sold-out stake
        kept.append({'name': name, 'pct': number(row.get('trmend_posesn_stock_qota_rt')) or 0.0,
                     'shares': int(number(row.get('trmend_posesn_stock_co')) or 0)})
    return kept


def load(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def save(path, head, rows):
    """One company per line keeps daily diffs small."""
    body = ',\n'.join(f'{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}' for k, v in sorted(rows.items()))
    text = json.dumps(head, ensure_ascii=False)[:-1] + (', ' if head else '') + '"rows": {\n' + body + '\n}}\n'
    tmp = path.with_suffix('.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def update_names(stocks, names):
    missing = [c for c in stocks if c[-1] == '0' and c not in names]
    if missing:
        archive = zipfile.ZipFile(io.BytesIO(dart('corpCode.xml').content))
        xml = archive.read(archive.namelist()[0]).decode('utf-8')
        corp = {m[3].strip(): (m[1], m[2]) for m in re.finditer(
            r'<corp_code>(\d+)</corp_code>\s*<corp_name>([^<]+)</corp_name>.*?<stock_code>([^<]*)</stock_code>', xml, re.S)
            if m[3].strip()}

        def legal(code):
            if code not in corp:
                return code, None
            try:
                data = dart_json('company.json', corp_code=corp[code][0])
            except RuntimeError as error:  # the company stays missing and is asked again on the next run
                print(f'{code} legal name: {error}', flush=True)
                return code, None
            found = [corp[code][1], data.get('corp_name'), data.get('stock_name')]
            return code, {'corp': corp[code][0], 'names': sorted({n.strip() for n in found if n and n.strip()})}

        with ThreadPoolExecutor(max_workers=4) as pool:
            for n, (code, entry) in enumerate(pool.map(legal, missing), 1):
                if entry:
                    names[code] = entry
                if n % 200 == 0:
                    save(NAMES, {}, names)
                    print(f'legal names {n}/{len(missing)}', flush=True)
    for code, meta in stocks.items():  # a rename adds a name; old names stay valid for older reports
        if code in names and meta['name'] not in names[code]['names']:
            names[code]['names'] = sorted([*names[code]['names'], meta['name']])
    return names


def companies_with_new_reports(since, today):
    """stock code -> newest receipt number, for reports with the investee table and for every periodic report."""
    yearly, periodic, page = {}, {}, 1
    while True:
        data = dart_json('list.json', bgn_de=since.strftime('%Y%m%d'), end_de=today.strftime('%Y%m%d'),
                         pblntf_ty='A', last_reprt_at='Y', page_no=page, page_count=100)
        for r in data.get('list', []):
            if r.get('corp_cls') not in ('Y', 'K'):
                continue
            for found, kinds in ((yearly, '사업보고서|반기보고서'), (periodic, '사업보고서|반기보고서|분기보고서')):
                if re.search(kinds, r['report_nm']):
                    found[r['stock_code']] = max(r['rcept_no'], found.get(r['stock_code'], ''))
        if page >= int(data.get('total_page') or 1):
            return yearly, periodic
        page += 1


def name_index(names, stocks):
    index = {}
    for code, entry in names.items():
        if code in stocks:
            for name in entry['names']:
                index.setdefault(normalize(name), set()).add(code)
    return {name: next(iter(codes)) for name, codes in index.items() if len(codes) == 1}


def without_repeats(items, listed_shares):
    """One holder's rows without the ones filed again (REITs list the same shares once per fiscal period)."""
    kept = []
    for item in items:
        same = next((k for k in kept if k['pct'] == item['pct'] or k['shares'] == item['shares']), None)
        if same is None:
            kept.append(item)
        elif abs(item['pct'] - 100 * item['shares'] / listed_shares) < abs(same['pct'] - 100 * same['shares'] / listed_shares):
            kept[kept.index(same)] = item
    return kept


def match(raw, owned, names, stocks):
    """parent -> listed holdings, and the investee rows that were not believed."""
    index = name_index(names, stocks)
    found, doubts = {}, []

    def add(parent, code, pct, shares, source, entry):
        rows = found.setdefault(parent, {})
        row = rows.setdefault(code, {'code': code, 'pct': 0.0, 'shares': 0, 'source': source,
                                     'asof': entry['asof'], 'rcept_no': entry['rcept_no']})
        row['pct'], row['shares'] = round(row['pct'] + pct, 2), row['shares'] + (shares or 0)

    for child, entry in owned.items():
        rows = {}
        for item in entry['holders'] if child in stocks else []:
            parent = index.get(normalize(item['name']))
            if parent and parent != child:
                rows.setdefault(parent, []).append(item)
        for parent, items in rows.items():
            for item in without_repeats(items, stocks[child]['shares']):
                add(parent, child, item['pct'], item['shares'], 'holder', entry)
    group = {}  # listed companies in each subsidiary's largest-shareholder table
    for rows in found.values():
        for code, row in rows.items():
            group.setdefault(code, []).append(row['pct'])
    named = {(parent, code) for parent, rows in found.items() for code in rows}

    for parent, entry in raw.items():
        for item in entry['investees'] if parent in stocks else []:
            code = index.get(normalize(item['name']))
            if not code or code == parent or is_preferred(item['name']) or (parent, code) in named:
                continue
            shares, pct = item['shares'], item['pct']
            implied = 100 * shares / stocks[code]['shares'] if shares else None
            if pct is not None and implied and pct <= 1 and abs(100 * pct / implied - 1) < 0.1:
                pct = 100 * pct  # stake written as a fraction
            if pct is None and implied and implied <= 100:
                pct = implied
            if not pct or not 0 < pct <= 100:
                doubts.append((parent, code, item, implied, 'range'))
            elif not implied or not any(0.8 < implied * unit / pct < 1.25 for unit in (1, 1000)):
                doubts.append((parent, code, item, implied, 'mismatch'))  # a private namesake, or shares split since
            elif pct >= 50 and owned.get(code, {}).get('asof'):
                doubts.append((parent, code, item, implied, 'not the largest shareholder'))
            elif pct >= 20 and any(abs(pct - other) < 0.5 for other in group.get(code, [])):
                doubts.append((parent, code, item, implied, 'moved to an affiliate'))
            else:
                add(parent, code, pct, shares, 'investee', entry)
    parents = {}
    for parent, rows in found.items():
        kept = sorted((h for h in rows.values() if MIN_PCT <= h['pct'] <= 100), key=lambda h: (-h['pct'], h['code']))
        if kept:
            parents[parent] = {'holdings': kept}
    return parents, doubts


def read_all(label, targets, read, store, path, scanned):
    """Read companies four at a time into store. A company that fails keeps its previous report."""
    def one(code):
        try:
            return code, read(code)
        except RuntimeError as error:
            print(f'{label} {code} kept the previous report: {error}', flush=True)
            return code, None

    print(f'{label}: {len(targets)} companies to read', flush=True)
    failed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for n, (code, entry) in enumerate(pool.map(one, targets), 1):
            if entry:
                store[code] = entry
            failed += entry is None
            if n % 200 == 0:
                save(path, {'scanned': scanned}, store)
                print(f'{label} {n}/{len(targets)}', flush=True)
    save(path, {'scanned': scanned}, store)
    if failed > max(5, 0.05 * len(targets)):
        raise SystemExit(f'{label}: {failed} of {len(targets)} companies failed; stored stakes are kept')


def main(argv):
    today = datetime.now(timezone.utc).astimezone(KST).date()
    stocks = market_list()
    names = load(NAMES, {'rows': {}})['rows']
    raw_file, owned_file = load(RAW, {'rows': {}}), load(HOLDERS, {'rows': {}})
    raw, owned = raw_file['rows'], owned_file['rows']
    scanned = owned_file.get('scanned')
    if '--match' not in argv:
        names = update_names(stocks, names)
        save(NAMES, {}, names)
        common = [c for c in stocks if c in names]
        listed = set(name_index(names, stocks))
        first = min(filter(None, (raw_file.get('scanned'), scanned)), default=None)
        yearly, periodic = companies_with_new_reports(date.fromisoformat(first) - timedelta(days=LOOKBACK), today) \
            if first else ({}, {})

        def targets(store, filed, complete):
            if '--full' in argv:
                return common
            due = [c for c in common if c not in store or filed.get(c, '') > store[c]['rcept_no']]
            return sorted(due, key=lambda c: filed.get(c, ''))[:MAX_READS if complete else None]

        read_all('investees', targets(raw, yearly, raw_file.get('scanned')),
                 lambda c: report_of(names[c]['corp'], today), raw, RAW, raw_file.get('scanned'))
        save(RAW, {'scanned': today.isoformat()}, raw)
        read_all('holders', targets(owned, periodic, scanned),
                 lambda c: holders_of(names[c]['corp'], today, listed), owned, HOLDERS, scanned)
        scanned = today.isoformat()
        save(HOLDERS, {'scanned': scanned}, owned)
    parents, doubts = match(raw, owned, names, stocks)
    for parent, code, item, implied, why in doubts:
        print(f"left out ({why}): {stocks[parent]['name']} -> {stocks[code]['name']} reported {item['pct']}% "
              f"shares {item['shares']} implied {implied and round(implied, 2)}%")
    save(OUT, {'scanned': scanned, 'source': 'OpenDART 최대주주 현황 · 타법인 출자현황 (정기보고서)'}, parents)
    print(f"{len(parents)} listed companies hold listed companies; "
          f"{sum(any(h['pct'] >= 20 for h in p['holdings']) for p in parents.values())} hold 20% or more")


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])
