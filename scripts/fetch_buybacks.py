"""KIND direct-acquisition declarations: official cumulative executions, not orders.

No API key. Query declarations and link exact issuer / period / share count to
the latest public decision document. A missing or ambiguous link stays null.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://kind.krx.co.kr'
SOURCE = BASE + '/corpgeneral/treasurystk.do?method=loadInitPage'
CACHE = ROOT / '.cache/buybacks'
OUT = ROOT / 'data/buybacks/tracker.json'
KST = dt.timezone(dt.timedelta(hours=9))


def compact(value):
    return re.sub(r'\s+', '', value or '')


def number(value):
    v = compact(value).replace(',', '')
    if v in ('-', ''):
        return None
    if not re.fullmatch(r'\d+(?:\.\d+)?', v):
        raise ValueError('Invalid numeric cell')
    return float(v) if '.' in v else int(v)


def get(session, path, params=None, post=False):
    for attempt in range(3):
        try:
            time.sleep(1)
            r = session.post(BASE + path, data=params, timeout=40) if post else session.get(BASE + path, params=params, timeout=40)
            r.raise_for_status()
            r.encoding = 'utf-8'
            if '페이지 오류' in r.text:
                raise ValueError('KIND returned an error page')
            return r.text
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 429:
                raise RuntimeError('KIND rate limit: retry on the next scheduled run') from None
            if attempt == 2: raise RuntimeError('KIND HTTP error') from None
            time.sleep(3 * 2 ** attempt)
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise RuntimeError('KIND request failed: ' + path) from None
            time.sleep(3 * 2 ** attempt)


def session():
    s = requests.Session()
    s.headers.update({'User-Agent': 'Mozilla/5.0', 'Referer': SOURCE})
    return s


def page_count(html):
    text = BeautifulSoup(html, 'html.parser').get_text(' ', strip=True)
    m = re.search(r'전체\s*([\d,]+)\s*건\s*:\s*\d+\s*/\s*(\d+)', text)
    if not m:
        raise ValueError('Missing KIND pagination / unexpected response')
    return int(m[1].replace(',', '')), int(m[2])


def parse_declarations(html):
    b = BeautifulSoup(html, 'html.parser')
    result = []
    for tr in b.select('tbody tr'):
        t = tr.find_all('td', recursive=False)
        if len(t) == 1 and '없습니다' in t[0].text:
            continue
        if len(t) != 8:
            raise ValueError('Unexpected declaration column count')
        cells = [x.get_text(' ', strip=True) for x in t]
        if compact(cells[2]) != '직접/취득':
            raise ValueError('Non-direct acquisition in filtered response')
        issuer = re.search(r"companysummary_open\('([^']+)'", str(t[1]))
        dates = re.findall(r'\d{4}-\d{2}-\d{2}', cells[3])
        if not issuer or len(dates) != 2 or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', cells[0]):
            raise ValueError('Invalid declaration identity')
        img = t[1].find('img')
        row = dict(issuer_id=issuer[1], corp_name=t[1].find('a').get_text(strip=True),
                   market={'유가증권': '코스피'}.get(img.get('alt'), img.get('alt')),
                   declared_date=cells[0], start_date=dates[0], end_date=dates[1],
                   planned_shares=number(cells[4]), executed_shares=number(cells[5]),
                   source_share_progress_pct=number(cells[6].replace('%', '')),
                   executed_amount_krw=number(cells[7]), method='direct')
        if row['planned_shares'] is None or row['planned_shares'] <= 0:
            raise ValueError('Missing planned shares')
        # KIND uses the same issuer ID for common and preferred share issues.
        row['id'] = ':'.join([issuer[1], row['corp_name'], cells[0], *dates])
        result.append(row)
    return result


def declarations(s, begin, end):
    result = []
    page = 1
    while True:
        p = dict(method='searchDeclOfTreasuryStkAcqDisp', pageIndex=page, currentPageSize=100,
                 orderMode='0', orderStat='D', marketType='all', trstkGubun='N', acqDispGubun='1',
                 fromDate=begin, toDate=end, searchGubun='decl')
        html = get(s, '/corpgeneral/treasurystk.do', p, post=True)
        CACHE.mkdir(parents=True, exist_ok=True)
        (CACHE / f'declarations-{page}.html').write_text(html, encoding='utf-8')
        total, pages = page_count(html)
        result.extend(parse_declarations(html))
        if page >= pages:
            break
        page += 1
        time.sleep(.2)
    if len(result) != total or len({r['id'] for r in result}) != len(result):
        raise ValueError('Incomplete or ambiguous declaration pagination')
    return result


def decision_list(s, begin, end, report='자기주식취득결정'):
    initial = get(s, '/disclosure/details.do', {'method': 'searchDetailsMain'})
    form = BeautifulSoup(initial, 'html.parser').find('form', id='searchForm')
    p = {i['name']: i.get('value', '') for i in form.find_all('input', type='hidden')}
    p.update(method='searchDetailsSub', forward='details_sub', currentPageSize=100, pageIndex=1,
             fromDate=begin, toDate=end, reportNm=report, marketType='', lastReport='T',
             orderMode='1', orderStat='D', business='', settlementMonth='', securities='',
             submitOblgNm='', enterprise='', kosdaqSegment='')
    rows = []
    while True:
        html = get(s, '/disclosure/details.do', p, post=True)
        total, pages = page_count(html)
        for tr in BeautifulSoup(html, 'html.parser').select('tbody tr'):
            t = tr.find_all('td', recursive=False)
            if len(t) != 6:
                if total == 0: continue
                raise ValueError('Unexpected filing column count')
            issuer = re.search(r"companysummary_open\('([^']+)'", str(t[2]))
            receipt = re.search(r"openDisclsViewer\('(\d{14})'", str(t[3]))
            if not issuer or not receipt: raise ValueError('Missing filing identity')
            rows.append(dict(issuer_id=issuer[1], receipt=receipt[1], title=t[3].get_text(' ', strip=True),
                             disclosed=t[1].get_text(' ', strip=True)[:10]))
        if p['pageIndex'] >= pages: break
        p['pageIndex'] += 1
        time.sleep(.2)
    if len(rows) != total: raise ValueError('Incomplete filing pagination')
    return rows


def date_in(text):
    m = re.search(r'(\d{4})(?:년|[./-])(\d{1,2})(?:월|[./-])(\d{1,2})', compact(text))
    return dt.date(*map(int, m.groups())).isoformat() if m else None


def parse_plan(html):
    b = BeautifulSoup(html, 'html.parser')
    text = compact(b.get_text(' ', strip=True))
    # Correction comparison tables precede the complete revised filing. Read
    # the final numbered decision section, never a correction-before cell.
    starts = list(re.finditer(r'1[.]취득예정주식\(주\)(?=보통주식)', text))
    if not starts: raise ValueError('Decision section not found')
    text = text[starts[-1].start():]
    def section(a, z):
        m = re.search(a + r'(.*?)' + z, text)
        if not m: raise ValueError('Required decision section missing')
        return m[1]
    def pair(segment):
        m = re.fullmatch(r'보통주식([\d,\-]+)기타주식([\d,\-]+)', segment)
        if not m: raise ValueError('Unknown share-class layout')
        values = [number(x) or 0 for x in m.groups()]
        return sum(values)
    shares = pair(section(r'1[.]취득예정주식\(주\)', r'2[.]취득예정금액\(원\)'))
    amount = pair(section(r'2[.]취득예정금액\(원\)', r'3[.]취득예상기간'))
    period = section(r'3[.]취득예상기간', r'4[.]')
    start, end = date_in(period.split('종료일')[0]), date_in(period.split('종료일')[-1])
    if not start or not end: raise ValueError('Decision period not parsed')
    return dict(planned_shares=shares, planned_amount_krw=amount or None,
                start_date=start, end_date=end,
                purpose=section(r'5[.]취득목적', r'6[.]취득방법'),
                acquisition_method=section(r'6[.]취득방법', r'7[.]'))


def kind_document(receipt):
    with session() as s:
        viewer = get(s, '/common/disclsviewer.do', dict(method='search', acptno=receipt))
        main = BeautifulSoup(viewer, 'html.parser').find('select', id='mainDoc')
        selected = main.find('option', selected=True) if main else None
        if not selected or not re.fullmatch(r'\d{14}\|[YN]', selected.get('value', '')):
            raise ValueError('Latest decision document not found')
        doc = selected['value'].split('|')[0]
        cache = CACHE / (doc + '.html')
        url_file = CACHE / (doc + '.url')
        if url_file.exists():
            url = url_file.read_text(encoding='utf-8')
        else:
            path = get(s, '/common/disclsviewer.do', dict(method='searchContents', docNo=doc))
            m = re.search(r"parent.setPath\('[^']*','(https://kind\.krx\.co\.kr/external/[^']+)'", path)
            if not m: raise ValueError('Official document URL not found')
            url = m[1]
            url_file.write_text(url, encoding='utf-8')
        html = cache.read_text(encoding='utf-8') if cache.exists() else get(s, url.removeprefix(BASE))
        cache.write_text(html, encoding='utf-8')
        return doc, url, html


def fetch_plan(listing):
    metadata = CACHE / (listing['receipt'] + '.json')
    if metadata.exists():
        cached = json.loads(metadata.read_text(encoding='utf-8'))
        if cached.get('parser_version') == 3:
            return cached
        # Reparse the immutable original after a parser upgrade without issuing
        # another request for every historical document.
        body = CACHE / (cached['document_id'] + '.html')
        if body.exists():
            cached.update(parse_plan(body.read_text(encoding='utf-8')), parser_version=3)
            metadata.write_text(json.dumps(cached, ensure_ascii=False), encoding='utf-8')
            return cached
    doc, url, html = kind_document(listing['receipt'])
    result = dict(**listing, **parse_plan(html), document_id=doc, document_url=url,
                    url=BASE + '/common/disclsviewer.do?' + urlencode(dict(method='search', acptno=listing['receipt'])),
                    content_sha256=hashlib.sha256(html.encode()).hexdigest(), parser_version=3)
    metadata.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    return result


def attach_plan(row, plans):
    candidates = [p for p in plans if p['issuer_id'] == row['issuer_id']
                  and p['start_date'] == row['start_date'] and p['end_date'] == row['end_date']
                  and p['planned_shares'] == row['planned_shares']]
    # Multiple announcements may resolve to the same latest official body.
    by_doc = {p['document_id']: p for p in candidates}
    if len(by_doc) != 1:
        return dict(row, planned_amount_krw=None, plan_status='unmatched' if not by_doc else 'ambiguous')
    p = next(iter(by_doc.values()))
    return dict(row, planned_amount_krw=p['planned_amount_krw'], plan_status='matched',
                purpose=p['purpose'], acquisition_method=p['acquisition_method'],
                decision_url=p['url'], document_url=p['document_url'], receipt=p['receipt'],
                document_sha256=p['content_sha256'])


def progress(row, basis='amount'):
    a, b = (row.get('executed_amount_krw'), row.get('planned_amount_krw')) if basis == 'amount' else (row.get('executed_shares'), row.get('planned_shares'))
    return a / b * 100 if a is not None and b and b > 0 else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--from', dest='begin', default='')
    args = parser.parse_args()
    now = dt.datetime.now(KST)
    end = now.date().isoformat()
    begin = args.begin or (now.date() - dt.timedelta(days=190)).isoformat()
    dt.date.fromisoformat(begin)
    with session() as s:
        get(s, '/corpgeneral/treasurystk.do', {'method': 'loadInitPage'})
        rows = declarations(s, begin, end)
        listings = decision_list(s, begin, end)
    issuers = {r['issuer_id'] for r in rows}
    listings = [x for x in listings if x['issuer_id'] in issuers and '자회사의' not in x['title']]
    plans, errors = [], []
    for i, listing in enumerate(listings):
        try: plans.append(fetch_plan(listing))
        except Exception as exc:
            if 'rate limit' in str(exc): raise
            errors.append(dict(receipt=listing['receipt'], reason=type(exc).__name__))
        if i % 25 == 0: print(f'Checked decision {i + 1}/{len(listings)}', flush=True)
    rows = [attach_plan(r, plans) for r in rows]
    for r in rows:
        r['amount_progress_pct'] = progress(r)
        r['share_progress_pct'] = progress(r, 'shares')
    if not rows: raise RuntimeError('Empty source: retaining previous published data')
    matched = sum(r['plan_status'] == 'matched' for r in rows)
    if matched < len(rows) * .7: raise RuntimeError('Decision matching coverage below 70%; retaining previous data')
    doc = dict(schema_version=1, updated=now.isoformat(timespec='seconds'), fetched=now.date().isoformat(),
               source=dict(name='한국거래소 KIND · 자사주취득/처분 신고내역', url=SOURCE),
               coverage=dict(from_date=begin, through_date=end, declarations=len(rows),
                             decision_matched=matched, decision_unmatched=len(rows)-matched,
                             decision_parse_errors=errors, scope='코스피·코스닥·코넥스 직접취득 신고',
                             execution_date_note='KIND 신고내역의 조회 시점 누계. 개별 누계의 최종 체결일은 제공되지 않습니다.'), rows=rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(OUT)
    print(f'KIND direct buybacks: {len(rows)} declarations, {matched} decision amounts matched, {len(errors)} parse errors; snapshot {end}')


if __name__ == '__main__':
    main()
