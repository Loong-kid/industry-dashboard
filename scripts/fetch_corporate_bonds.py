"""Collect official corporate market benchmarks and SEC public USD bond pricing terms."""

import argparse
import csv
import io
import json
import math
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
import xlrd
from bs4 import BeautifulSoup

from sec_earnings import HEADERS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/macro'
CACHE = ROOT / '.cache/corporate-bonds'
SINCE = '2020-01-01'
ISSUERS = {
    'AAPL': ('Apple', 320193), 'MSFT': ('Microsoft', 789019),
    'GOOGL': ('Alphabet', 1652044), 'AMZN': ('Amazon', 1018724),
    'META': ('Meta Platforms', 1326801), 'NVDA': ('NVIDIA', 1045810),
    'AVGO': ('Broadcom', 1730168), 'ORCL': ('Oracle', 1341439),
    'WMT': ('Walmart', 104169), 'XOM': ('Exxon Mobil', 34088),
    'UNH': ('UnitedHealth', 731766), 'COST': ('Costco', 909832),
}
ECOS = {'kr_gov_3': '010200000', 'kr_aa_3': '010300000', 'kr_bbb_3': '010320000'}
TREASURY = 'https://home.treasury.gov/system/files/226/hqm_qh_pars.xls'
FED = 'https://www.federalreserve.gov/econres/notes/feds-notes/ebp_csv.csv'
SUBMISSIONS = 'https://data.sec.gov/submissions/'


def get(session, url, *, binary=False, cache=None):
    if cache and cache.exists():
        content = cache.read_bytes()
    else:
        for attempt in range(3):
            try:
                if 'sec.gov/' in url:
                    time.sleep(.18)
                r = session.get(url, timeout=(10, 30))
                r.raise_for_status()
                content = r.content
                break
            except requests.RequestException:
                if attempt == 2:
                    raise RuntimeError('HTTP request failed for ' + url.split('/')[2]) from None
                time.sleep(2 ** attempt)
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(content)
    return content if binary else content.decode('utf-8-sig', 'replace')


def write(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    tmp.replace(path)


def hqm_rates(content):
    sheet = xlrd.open_workbook(file_contents=content).sheet_by_index(0)
    if sheet.row_values(4)[2:6] != ['2 Years', '5 Years', '10 Years', '30 Years']:
        raise ValueError('Unexpected Treasury HQM columns')
    output = {f'us_hqm_{tenor}': [] for tenor in (2, 5, 10, 30)}
    for i in range(6, sheet.nrows):
        label, _, *values = sheet.row_values(i)[:6]
        if not label:
            continue
        month = datetime.strptime(label, '%b %Y').strftime('%Y-%m')
        for key, value in zip(output, values):
            if isinstance(value, (float, int)) and math.isfinite(value):
                output[key].append([month + '-01', value])
    if any(len(rows) < 400 for rows in output.values()):
        raise ValueError('Incomplete Treasury history')
    return output


def us_market(session):
    output = hqm_rates(get(session, TREASURY, binary=True))
    spread = []
    for row in csv.DictReader(io.StringIO(get(session, FED))):
        value = row.get('gz_spread', '')
        if value and math.isfinite(float(value)):
            spread.append([date.fromisoformat(row['date']).isoformat(), round(100 * float(value), 2)])
    if len(spread) < 400:
        raise ValueError('Incomplete Federal Reserve history')
    output['us_gz'] = spread
    return output


def kr_market(session, today, key):
    sample = key == 'sample'
    start = (today - timedelta(days=10)).strftime('%Y%m%d') if sample else '20000930'
    count = 10 if sample else 10000
    output = {}
    for series, item in ECOS.items():
        url = f'https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/1/{count}/817Y002/D/{start}/{today:%Y%m%d}/{item}'
        doc = json.loads(get(session, url)).get('StatisticSearch', {})
        rows = doc.get('row', [])
        if not rows or len(rows) != doc.get('list_total_count'):
            raise ValueError(f'Incomplete ECOS history for {series}')
        output[series] = sorted([datetime.strptime(row['TIME'], '%Y%m%d').date().isoformat(), float(row['DATA_VALUE'])]
                                for row in rows if row['DATA_VALUE'] not in ('', '-', None))
    gov = dict(output['kr_gov_3'])
    for grade in ('aa', 'bbb'):
        output[f'kr_{grade}_spread'] = [[d, round((value - gov[d]) * 100, 2)]
                                       for d, value in output[f'kr_{grade}_3'] if d in gov]
    return output


def compact(text):
    return ' '.join(text.split()).strip(' :')


def field(label):
    label = compact(label).lower().replace('–', '-').replace('’', "'")
    if re.match(r'^(cusip|isin)\b', label):
        return 'ids'
    if re.match(r'^(principal amount|aggregate principal|size\b|face amount|securities offered$|offering size$)', label):
        return 'size'
    if re.match(r'^(maturity(?: date)?|stated maturity(?: date)?)$', label):
        return 'maturity'
    if re.match(r'^(coupon(?: rate)?|interest rate|stated interest rate)(?:\s*\(.*\))?$', label):
        return 'coupon'
    if re.match(r'^(yield to maturity|re[- ]?offer(?:ing)? yield|yield at issue|yield)(?:\s*\(.*\))?$', label):
        return 'yield'
    if re.match(r'^(spread to (?:the )?(?:benchmark |reference |comparable )?(?:u\.s\. )?treasury|spread|premium)$', label):
        return 'spread'
    if re.match(r'^(benchmark|reference|comparable)\s+(u\.s\.\s+)?treasury(?:\s+(note|security|issue))?$', label):
        return 'benchmark'
    if re.match(r'^(benchmark|reference|comparable)\s+(u\.s\.\s+)?treasury.*yield$', label):
        return 'benchmark_yield'
    if re.match(r'^(trade|pricing) date$', label):
        return 'priced'
    return None


def to_date(text):
    text = re.sub(r'\s*,\s*', ', ', text)
    m = re.search(r'\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})', text)
    if m:
        try:
            return datetime.strptime(f'{m[1][:3]} {m[2]} {m[3]}', '%b %d %Y').date().isoformat()
        except ValueError:
            pass
    m = re.search(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b', text)
    if m:
        return date(int(m[3]), int(m[1]), int(m[2])).isoformat()
    return None


def pct(text):
    m = re.search(r'(-?\d+(?:\.\d+)?)\s*%', text)
    return float(m[1]) if m else None


def term_sheet_rows(soup):
    """A term sheet presents one tranche per table, or one per value column."""
    current = {}
    priced = []
    pending = None
    for tr in soup.select('tr'):
        cells = [td for td in tr.find_all(['td', 'th'], recursive=False)
                 if not td.find('table') and td.get_text(strip=True)]
        if not cells:
            continue
        label = compact(cells[0].get_text(' ', strip=True))
        if len(cells) == 1:
            if pending and re.match(r'^20\d\d (?:Floating Rate )?Notes:', label, re.I):
                current[pending].append(label)
            else:
                pending = None
            continue
        if label.lower().startswith('isin') and 'ids' in current:
            pending = None
            continue
        key = field(label)
        pending = key
        if not key:
            continue
        if key in current and 'ids' in current:
            yield current
            current = {'priced': priced}
        values = [compact(cell.get_text(' ', strip=True)) for cell in cells[1:]]
        if len(values) == 1 and key != 'priced':
            paragraphs = [compact(p.get_text(' ', strip=True)) for p in cells[1].find_all('p', recursive=False) if p.get_text(strip=True)]
            if len(paragraphs) > 1:
                values = paragraphs
        if key == 'priced':
            priced = values
        current[key] = values
    if current:
        yield current


def parse_filing(html, url, filed, ticker):
    soup = BeautifulSoup(html, 'html.parser')
    text = compact(soup.get_text(' ', strip=True))
    if not re.search(r'pricing\s+(?:term\s*sheet|supplement)|term\s*sheet', text, re.I):
        return []
    if re.search(r'linked to the (?:performance|common stock|least performing)|contingent income auto.callable', text, re.I):
        return []
    output = []
    for rows in term_sheet_rows(soup):
        identifiers = rows.get('ids', [])
        for i, ids in enumerate(identifiers):
            def value(key):
                values = rows.get(key, [])
                if key == 'priced':
                    return values[0] if values else ''
                if len(values) == len(identifiers):
                    return values[i]
                return ''

            isin = re.search(r'\bUS[A-Z0-9]{10}\b', ids, re.I)
            benchmark = value('benchmark')
            spread_text = value('spread')
            # A U.S. ISIN alone does not establish USD denomination. Require a
            # dollar principal plus a Treasury-based spread, and exclude FX.
            size = value('size')
            amount = re.search(r'(?:US\s*)?\$\s*([\d,]+)(?:\.00)?\s*(million|billion)?', size, re.I)
            if not amount or re.search(r'(?:C|A|NZ|HK|SG|CAD|AUD)\s*\$', size, re.I) or re.search(r'floating rate|\bSOFR\b', value('coupon'), re.I):
                continue
            anchored = benchmark or re.search(r'(?:\bT\+|treasury|\bUST\b)', spread_text, re.I)
            if not anchored:
                continue
            cusip = isin[0][2:-1].upper() if isin else re.search(r'\b[A-Z0-9]{5,6}\s*[A-Z0-9]{2,3}\d\b', ids, re.I)
            if not isinstance(cusip, str):
                cusip = re.sub(r'\s', '', cusip[0]).upper() if cusip else ''
            if len(cusip) != 9:
                continue
            maturity = to_date(value('maturity'))
            priced = to_date(value('priced'))
            if not priced or abs((date.fromisoformat(filed) - date.fromisoformat(priced)).days) > 7:
                priced = filed
                date_basis = 'filing'
            else:
                date_basis = 'pricing'
            spread = re.search(r'([+-]?\s*\d+(?:\.\d+)?)\s*(?:basis points?|bps?\b)', spread_text, re.I)
            if not spread:
                spread = re.fullmatch(r'(?:T\s*)?([+-]\s*\d+(?:\.\d+)?)', spread_text, re.I)
            coupon, ytm = pct(value('coupon')), pct(value('yield'))
            if not maturity or coupon is None or ytm is None or ytm <= 0 or not spread:
                continue
            spread_bp = float(spread[1].replace(' ', ''))
            tsy_yield = pct(value('benchmark_yield'))
            if tsy_yield is not None and abs((ytm - tsy_yield) * 100 - spread_bp) > 1:
                continue
            tenor = (date.fromisoformat(maturity) - date.fromisoformat(priced)).days / 365.25
            if not 0.1 <= tenor <= 100:
                continue
            multiplier = {'million': 10**6, 'billion': 10**9}.get((amount[2] or '').lower(), 1)
            output.append(dict(ticker=ticker, cusip=cusip, priced=priced, date_basis=date_basis,
                               maturity=maturity, tenor=round(tenor, 2), amount_usd=int(amount[1].replace(',', '')) * multiplier,
                               coupon=coupon, yield_pct=ytm, spread_bp=spread_bp,
                               treasury_yield=tsy_yield, treasury=benchmark or None, url=url))
    return output


def issuer_filings(session, cik, since):
    doc = json.loads(get(session, f'{SUBMISSIONS}CIK{cik:010d}.json'))['filings']
    filings = [doc['recent']]
    for archive in doc['files']:
        if archive['filingTo'] >= since:
            name = archive['name']
            filings.append(json.loads(get(session, SUBMISSIONS + name, cache=CACHE / name)))
    for batch in filings:
        for form, day, accession, page in zip(batch['form'], batch['filingDate'], batch['accessionNumber'], batch['primaryDocument']):
            if form == 'FWP' and day >= since and page.lower().endswith(('.htm', '.html')):
                accession = accession.replace('-', '')
                yield day, f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{page}', accession


def collect_issues(session, previous, checked):
    issue_map = {(r['ticker'], r['cusip'], r['priced']): r for r in previous.get('issues', [])}
    errors = []
    for ticker, (issuer, cik) in ISSUERS.items():
        issuer_rows = {}
        try:
            for day, url, accession in issuer_filings(session, cik, SINCE):
                html = get(session, url, cache=CACHE / f'{accession}.htm')
                for row in parse_filing(html, url, day, ticker):
                    key = (ticker, row['cusip'], row['priced'])
                    issuer_rows[key] = row
            if issuer_rows:
                issue_map = {key: row for key, row in issue_map.items() if key[0] != ticker}
                issue_map.update(issuer_rows)
        except (RuntimeError, ValueError, KeyError) as exc:
            errors.append(ticker)
            print(f'{ticker} collection failed: {type(exc).__name__}', flush=True)
        count = sum(k[0] == ticker for k in issue_map)
        print(f'{ticker} {issuer}: {count} priced tranches', flush=True)
    issues = sorted(issue_map.values(), key=lambda r: (r['priced'], r['ticker'], r['maturity']), reverse=True)
    if not issues:
        raise ValueError('SEC collection produced no usable pricing records')
    return dict(checked=checked, since=SINCE, issuers={t: n for t, (n, _) in ISSUERS.items()}, issues=issues, errors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample-korea', action='store_true', help='Use the ECOS demonstration key for a short initial snapshot')
    parser.add_argument('--part', choices=['market', 'issues', 'all'], default='all')
    args = parser.parse_args()
    now = datetime.now(timezone(timedelta(hours=9)))
    today = now.date()
    failed = []
    with requests.Session() as session:
        session.headers.update(HEADERS)
        if args.part != 'issues':
            path = OUT / 'corporate_market.json'
            old = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            series = old.get('series', {})
            key = 'sample' if args.sample_korea else os.getenv('ECOS_API_KEY', '').strip()
            for country, load in [('US', lambda: us_market(session)), ('KR', lambda: kr_market(session, today, key))]:
                try:
                    if country == 'KR' and not key:
                        raise ValueError('ECOS API key missing')
                    series.update(load())
                except (RuntimeError, ValueError, KeyError) as exc:
                    print(f'{country} market collection failed: {type(exc).__name__}', flush=True)
                    failed.append(country)
            if series:
                write(path, dict(checked=today.isoformat(), fetched_at=now.isoformat(timespec='seconds'), series=series, errors=failed.copy()))
                print('Market series:', {key: (len(rows), rows[-1]) for key, rows in series.items()}, flush=True)
        if args.part != 'market':
            path = OUT / 'corporate_issuance.json'
            old = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            doc = collect_issues(session, old, today.isoformat())
            doc['fetched_at'] = now.isoformat(timespec='seconds')
            write(path, doc)
            failed.extend(doc['errors'])
    if failed:
        raise SystemExit('Some sources failed; earlier confirmed records retained: ' + ', '.join(failed))


if __name__ == '__main__':
    main()
