"""Read native-currency consolidated financial statements in SEC issuer filings."""
import calendar
import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
import requests

from fetch_quantum import fetch
from quantum_sources import METRICS, period

MONTH = re.compile(r'\b(march|june|september|december)\s*(?:30|31)\b',re.I)
LABEL_NOTE = re.compile(r'\s*\(notes?\s+[^)]+\)\s*$', re.I)
AMOUNTS = re.compile(r'\(?\s*(?:\d[\d,]*(?:\.\d+)?|[—–-])\s*\)?')
FORMS = {'6-K', '6-K/A', '20-F', '20-F/A', '40-F', '40-F/A'}
LAES = 'sealsq'
QNC = 'quantum_emotion'


def clean(value):
    return ' '.join(value.replace('\u200b', '').split()).lower()


def amount(value):
    s = re.sub(r'[ ,()]', '', value)
    return 0 if s in {'—', '–', '-'} else float(s) * (-1 if value.lstrip().startswith('(') else 1)


def labels(table):
    rows = []
    for tr in table.find_all('tr'):
        cells = [clean(c.get_text(' ', strip=True)) for c in tr.find_all(['td','th'], recursive=False)]
        if cells:
            rows.append((LABEL_NOTE.sub('', cells[0]), ' '.join(cells[1:]), ' '.join(cells)))
    return rows


def metrics(key, rows, n):
    def get(*names):
        for label, cells, _ in rows:
            if label in names:
                tokens = AMOUNTS.findall(cells)
                if n <= len(tokens) <= n + 1:
                    if len(tokens) > n:
                        tokens = tokens[:n] if key == LAES else tokens[-n:]
                    return [amount(v.strip()) for v in tokens], label
        raise ValueError('Missing income-statement row '+names[0])

    revenue, revenue_label = get('net sales' if key == LAES else 'revenues' if key == QNC else 'revenue')
    net, net_label = get('net loss','net income','net loss and comprehensive loss','net gain (loss) and comprehensive gain (loss)',
                         'net loss and comprehensive loss for the period','net loss and comprehensive loss for the year')
    if key == QNC and net_label.startswith('net loss'):
        net = [-abs(v) for v in net]
    if key == QNC:
        expenses = [get(*options)[0] for options in [('research and development',),('general and administrative',),
            ('marketing','marketing and selling'),('share-based payments',),('amortization and depreciation',)]]
        profit = [sale - sum(costs) for sale, costs in zip(revenue,zip(*expenses))]
        profit_label = '매출 − 영업비용·감가상각'
    elif key == LAES:
        profit, profit_label = get('operating loss','operating income')
    else:
        profit, profit_label = get('loss before other income (expense)','income before other income (expense)')
    return zip(revenue,profit,net), (revenue_label,profit_label,net_label)


def statement(raw, key, meta, url, filed, asof, *, annual=False):
    best = []
    for table in BeautifulSoup(raw,'html.parser').find_all('table'):
        excerpt = clean(table.get_text(' ',strip=True))
        if key == LAES and ('net sales' not in excerpt or not any(x in excerpt for x in ('operating loss','operating income'))):
            continue
        if key == QNC and ('revenues' not in excerpt or 'amortization and depreciation' not in excerpt):
            continue
        if key == 'btq' and 'before other income (expense)' not in excerpt:
            continue
        rows = labels(table)
        header_rows = []
        for label, _, text in rows:
            if label in ('net sales','revenue','revenues'):
                break
            header_rows.append(text)
        header = ' '.join(header_rows)
        years = [int(y) for y in re.findall(r'\b20[0-3]\d\b', header)]
        months = {m[1].lower() for m in MONTH.finditer(header)}
        if not years or len(years) > 4 or len(months) > 1:
            continue
        month = {'march':3,'june':6,'september':9,'december':12}.get(next(iter(months), None),12 if annual else None)
        if month is None or max(years) > int(filed[:4]) or min(years) < int(filed[:4])-4:
            continue
        if month == 12:
            durations = [12]*len(years)
        elif month == 3 or key == LAES and month == 6 and len(years) == 2:
            durations = [month]*len(years)
        elif month in (6,9) and len(years) == 4 and years[:2] == years[2:]:
            durations = [3,3,month,month]
        else:
            continue
        try:
            values, source_labels = metrics(key,rows,len(years))
        except ValueError:
            continue
        ratio = 1000 if key == LAES and re.search(r"usd['’]\s*000",header) else 1
        if key == LAES and ratio == 1:
            continue
        results = []
        for year, duration, amounts in zip(years,durations,values):
            start = f'{year}-{month-duration+1:02d}-01'
            end = f'{year}-{month:02d}-{calendar.monthrange(year,month)[1]}'
            if end > min(filed,asof) or amounts[0] < 0:
                continue
            fields = {metric:dict(value=val*ratio/1e6, url=url, filed=filed, start=start, end=end,
                                  location='연결 손익계산서 · '+source_label)
                      for metric,val,source_label in zip(METRICS,amounts,source_labels)}
            results.append(dict(year=year, month=month, duration=duration, fields=fields))
        if len(results) > len(best):
            best = results
    return best


def build_rows(statements, meta):
    index = {}
    for item in statements:
        key = item['year'],item['month'],item['duration']
        filed = item['fields']['revenue']['filed']
        if key not in index or filed >= index[key]['fields']['revenue']['filed']:
            index[key] = item
    output = []
    for (year,month,duration), item in sorted(index.items()):
        if duration == 9 or duration == 6 and meta.get('frequency_note') is None:
            continue
        fields = item['fields']
        ref = fields['revenue']
        row = period(ref['start'],ref['end'],meta['currency'])
        for metric,f in fields.items():
            row[metric] = f['value']
            row['refs'][metric] = f
        output.append(row)
        if duration != 12:
            continue
        semiannual = bool(meta.get('frequency_note'))
        prior_month = 6 if semiannual else 9
        previous = index.get((year,prior_month,prior_month))
        if not previous or (year,12,12-prior_month) in index:
            continue
        remainder = period(f'{year}-{prior_month+1:02d}-01',ref['end'],meta['currency'])
        for metric,f in fields.items():
            prior = previous['fields'][metric]
            value = f['value']-prior['value']
            if metric == 'revenue' and value < 0:
                continue
            remainder[metric] = value
            remainder['refs'][metric] = dict(f,calculation='same fiscal-year YTD minus prior YTD',components=[f,prior])
        if remainder['refs']:
            output.append(remainder)
    return sorted(output,key=lambda r:(r['date'],r['kind']))


def refresh(session, key, meta, previous, asof):
    """Inspect new SEC exhibits and preserve successfully parsed statements."""
    older = previous.get('statements', [])
    if not older:
        return older, [], ['검토된 SEC 재무제표 이력 없음']
    floor = previous.get('scan_from') or max(s['fields']['revenue']['filed'] for s in older)
    done = set(previous.get('accessions', []))
    additions, warnings = [], []
    try:
        source = f'https://data.sec.gov/submissions/CIK{meta["cik"]:010d}.json'
        record = json.loads(fetch(session,source))
        if int(record['cik']) != meta['cik']:
            raise ValueError('SEC issuer mismatch')
        data = record['filings']['recent']
        for i, form in enumerate(data['form']):
            filed, accession = data['filingDate'][i], data['accessionNumber'][i]
            if form not in FORMS or not floor < filed <= asof or accession in done:
                continue
            url = f'https://www.sec.gov/Archives/edgar/data/{meta["cik"]}/{accession.replace("-","")}/{data["primaryDocument"][i]}'
            try:
                raw = fetch(session,url)
                annual = form.startswith(('20-F','40-F'))
                found = statement(raw,key,meta,url,filed,asof,annual=annual)
                needs_review = annual
                if not found:
                    doc = BeautifulSoup(raw,'html.parser')
                    links = {}
                    for anchor in doc.select('a[href]'):
                        target = urljoin(url,anchor['href'])
                        name = clean(anchor.get_text(' ',strip=True))
                        if (target.startswith(url.rsplit('/',1)[0]+'/') and
                            urlsplit(target).path.endswith(('.htm','.html')) and '99' in urlsplit(target).path.rsplit('/',1)[1]):
                            links[target] = links.get(target,False) or 'financial statement' in name
                    needs_review = needs_review or any(links.values())
                    for link in sorted(links,key=lambda x:not links[x]):
                        found = statement(fetch(session,link),key,meta,link,filed,asof,annual=annual or 'annual' in clean(doc.title.get_text() if doc.title else ''))
                        if found:
                            break
                if needs_review and not found:
                    warnings.append(f'{filed} SEC 재무제표 항목 검토 필요')
                else:
                    additions.extend(found)
                    done.add(accession)
            except (requests.RequestException,ValueError,KeyError,OSError) as error:
                warnings.append(f'{filed} SEC 확인 실패 ({type(error).__name__})')
    except (requests.RequestException,ValueError,KeyError,OSError) as error:
        warnings.append(f'SEC 목록 확인 실패 ({type(error).__name__})')
    return older+additions, sorted(done), warnings
