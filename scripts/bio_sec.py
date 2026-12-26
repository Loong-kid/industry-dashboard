# -*- coding: utf-8 -*-
"""SEC 공시(10-K·20-F·10-Q)의 XBRL 원문에서 매출 항목만 뽑는다.

한 공시 = 한 묶음 [[꼬리표, 시작일, 종료일, {축: 값}, 통화, 금액], ...]. 한 번 읽은 공시는 다시 받지 않는다.
연차보고서에는 3년치가 실려 있어서 한 해 걸러 하나씩만 읽는다. 10-Q 는 가장 최근 것 하나만.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date

X, D = '{http://www.xbrl.org/2003/instance}', '{http://xbrl.org/2006/xbrldi}'
TAG = re.compile(r'revenue|sales', re.I)
SKIP = re.compile(r'percent|cost|expense|tax(?!$)|deferred|receivable|adjust|discount|rebate|provision|reserve|allowance|maturit|securit|proceeds|marketing|asset|liabilit|plan|growth|change|remaining|obligation|royalt(?:y|ies)expense', re.I)
KEEP = re.compile(r'ExcludingAssessedTax$|IncludingAssessedTax$', re.I)
_lock, _last = threading.Lock(), [0.0]


def get(url, tries=4):
    for attempt in range(tries):
        with _lock:  # SEC 는 초당 10회까지. 여유 있게 6회.
            wait = _last[0] + 0.17 - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'data-fetcher/1.0'}), timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise
            if attempt == tries - 1:
                raise
        except Exception:
            if attempt == tries - 1:
                raise
        time.sleep(4 * (attempt + 1))


def filings(cik, since='2010-06-01'):
    """[(양식, 기준일, 공시번호)] 최신 먼저. 정정 공시는 빼고 원본만."""
    doc = json.loads(get(f'https://data.sec.gov/submissions/CIK{cik:010d}.json'))
    blocks = [doc['filings']['recent']]
    for f in doc['filings'].get('files', []):
        if f['filingTo'] >= since:
            blocks.append(json.loads(get('https://data.sec.gov/submissions/' + f['name'])))
    rows = {(b['form'][i], b['reportDate'][i], b['accessionNumber'][i]) for b in blocks for i in range(len(b['form']))
            if b['form'][i] in ('10-K', '20-F', '10-Q') and b['filingDate'][i] >= since}
    return doc['name'], sorted(rows, key=lambda r: r[1], reverse=True)


def pick(rows):
    annual = [r for r in rows if r[0] != '10-Q']
    chosen = annual[::2] + (annual[-1:] if len(annual) % 2 == 0 else [])
    latest = [r for r in rows if r[0] == '10-Q'][:1]
    if latest and (not annual or latest[0][1] > annual[0][1]):
        chosen = latest + chosen
    return chosen


def instance(cik, accession):
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"
    items = [i['name'] for i in json.loads(get(base + 'index.json'))['directory']['item']]
    xml = [n for n in items if n.endswith('.xml') and not re.search(r'_(?:cal|def|lab|pre|ref)\.xml$|^R\d+\.xml|FilingSummary|defnref', n)]
    best = [n for n in xml if n.endswith('_htm.xml')] or [n for n in xml if re.search(r'-?\d{8}', n)]
    return get(base + best[0]) if best else None


def facts(blob):
    root, ctx, unit, out = ET.fromstring(blob), {}, {}, []
    for c in root.iter(X + 'context'):
        p = c.find(X + 'period')
        s, e = p.find(X + 'startDate'), p.find(X + 'endDate')
        if s is None or e is None:
            continue
        ctx[c.get('id')] = (s.text.strip()[:10], e.text.strip()[:10], {m.get('dimension').split(':')[-1]: (m.text or '').strip().split(':')[-1] for m in c.iter(D + 'explicitMember')})
    for u in root.iter(X + 'unit'):
        unit[u.get('id')] = '/'.join((m.text or '').split(':')[-1] for m in u.iter(X + 'measure'))
    for f in root:
        tag = f.tag.split('}')[-1]
        if f.get('contextRef') not in ctx or not f.text or not TAG.search(tag) or (SKIP.search(tag) and not KEEP.search(tag)):
            continue
        start, end, dims = ctx[f.get('contextRef')]
        if len(unit.get(f.get('unitRef'), '')) != 3 or (not dims and tag not in ('Revenues', 'Revenue')):
            continue
        try:
            value = float(f.text)
        except ValueError:
            continue
        if value > 0 and 80 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 380:
            out.append([tag, start, end, dims, unit[f.get('unitRef')], value])
    return out
