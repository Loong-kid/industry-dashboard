"""Build retrospective US/KR regime histories from public series and election dates."""

import csv
import io
import json
import math
import re
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
START = date(2000, 1, 1)
FRED = 'https://fred.stlouisfed.org/graph/fredgraph.csv'
BOK = 'https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&menuNo=200656'
KOSIS_BOARD = 'https://kosis.kr/visual/economyBoard/'
KOSIS = KOSIS_BOARD + 'economyJipyo.do?lang=ko&listId=130&unitySrvcId=642'
KR_CHRONOLOGY = 'https://kosis.kr/visual/bcc/index/index.do?lang=&page=economyBoard'
US_CHRONOLOGY = 'https://www.nber.org/research/data/us-business-cycle-expansions-and-contractions'
NEC = 'https://museum.nec.go.kr/museum2018/bbs/2/2/1/20170912155756377100_list.do?article_category=2'
FEC = 'https://www.fec.gov/help-candidates-and-committees/filing-reports/election-cycle-aggregation/'
OUT = ROOT / 'data/cycles/history.json'


def fetch(session, url, **kwargs):
    data = kwargs.pop('data', None)
    for attempt in range(3):
        try:
            r = session.request('POST' if data else 'GET', url, data=data, timeout=(8, 20), **kwargs)
            r.raise_for_status()
            return r
        except requests.RequestException as exc:
            if attempt == 2:
                raise RuntimeError(f'Could not retrieve {url}: {exc}') from None
            time.sleep(attempt + 1)


def fred(session, *codes):
    text = fetch(session, FRED + '?id=' + ','.join(codes)).text
    reader = csv.DictReader(io.StringIO(text))
    if not set(codes) <= set(reader.fieldnames or []):
        raise ValueError('FRED CSV header changed')
    return list(reader)


def number(value):
    try:
        result = float(value)
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) else None


def read_us_rates(session):
    rows = fred(session, 'DFEDTAR', 'DFEDTARU', 'DFEDTARL')
    output = []
    for row in rows:
        day = date.fromisoformat(row['observation_date'])
        target, low, high = (number(row[key]) for key in ('DFEDTAR', 'DFEDTARL', 'DFEDTARU'))
        if low is not None and high is not None:
            target = (low + high) / 2
        if target is not None and (not output or output[-1][1] != target):
            output.append((day, target))
    return output


def parse_kr_rates(html):
    output = []
    for row in BeautifulSoup(html, 'html.parser').select('tr'):
        cells = [cell.get_text(' ', strip=True) for cell in row.find_all('td', recursive=False)]
        if len(cells) != 3 or not re.fullmatch(r'\d{4}', cells[0]):
            continue
        match = re.fullmatch(r'(\d+)\s*월\s*(\d+)\s*일', cells[1])
        rate = number(cells[2])
        if match and rate is not None:
            output.append((date(int(cells[0]), int(match[1]), int(match[2])), rate))
    return sorted(output)


def month_shift(day, count):
    month = day.year * 12 + day.month - 1 + count
    return date(month // 12, month % 12 + 1, 1)


def rates_history(rows, end):
    if len(rows) < 20 or rows[0][0] > START - timedelta(days=90):
        raise ValueError('Policy rate history incomplete')
    rows = [(day, value) for day, value in rows if day <= end]
    days, values = zip(*rows)
    events = {START} | {marker for day in days for marker in (day, day + timedelta(days=90)) if START <= marker <= end}
    output = []
    for day in sorted(events):
        i = bisect_right(days, day) - 1
        prev = bisect_right(days, day - timedelta(days=90)) - 1
        delta = round((values[i] - values[prev]) * 100, 2)
        phase = 'hike' if delta > 0 else 'cut' if delta < 0 else 'mixed' if i != prev else 'hold'
        output.append([day.isoformat(), values[i], delta, phase, days[i].isoformat()])
    return output


def credit_monthly(rows):
    """Average only observed daily prints inside each calendar month."""
    months = {}
    for dt, value in rows:
        if number(value) is not None:
            months.setdefault(date.fromisoformat(dt).replace(day=1), []).append(value)
    return {month: round(sum(values) / len(values), 2) for month, values in months.items()}


def credit_history(points, secondary, latest_month):
    result = []
    for month, value in sorted(points.items()):
        if not START <= month <= latest_month:
            continue
        past = [points.get(month_shift(month, -i)) for i in range(1, 61)]
        rank = None if any(x is None for x in past) else round(100 * (sum(x < value for x in past) + .5 * sum(x == value for x in past)) / 60, 1)
        prev = points.get(month_shift(month, -3))
        change = round(value - prev, 2) if prev is not None else None
        phase = None
        if rank is not None and change is not None:
            side = 'wide' if rank >= 50 else 'tight'
            phase = 'flat' if abs(change) < 5 else side + ('_widen' if change > 0 else '_narrow')
        result.append([month.isoformat(), value, change, phase, rank, secondary.get(month)])
    return result


def business_history(points, reference):
    output = []
    for month, value in sorted(points.items()):
        if month < START:
            continue
        prev = points.get(month_shift(month, -3))
        delta = round(value - prev, 3) if prev is not None else None
        phase = None
        if delta is not None:
            if delta == 0:
                phase = 'sideways'
            elif value >= reference:
                phase = 'expansion' if delta > 0 else 'slowdown'
            else:
                phase = 'recovery' if delta > 0 else 'contraction'
        output.append([month.isoformat(), value, delta, phase])
    return output


def kr_business(session):
    fetch(session, KOSIS)
    r = fetch(session, KOSIS_BOARD + 'selectDetailDataList.do?lang=ko', data={
        'unitySrvcIdArr': '642', 'stdIdctIdArr': '523', 'clsfGroupCdArr': 'A000000001',
        'clsfCdArr': '00', 'cyclSe': 'M', 'regionArr': '00', 'spclBefore': '', 'spclIncrease': '',
    }, headers={'Referer': KOSIS, 'X-Requested-With': 'XMLHttpRequest'})
    output = {}
    for row in r.json()['data']:
        if row['regionCd'] != '00' or row['stdIdctId'] != '523' or row['cyclSe'] != 'M':
            raise ValueError('Unexpected KOSIS series identity')
        val = number(row['vl'])
        if val is not None:
            month = datetime.strptime(row['wrtPnttm'], '%Y%m').date()
            output[month] = val
    return output


def read_recessions(us_html, kr_html):
    def parse_eng(text):
        match = re.fullmatch(r'([A-Za-z]+ \d{4})\s*\(\d{4}Q\d\)', text)
        return datetime.strptime(match[1], '%B %Y').date() if match else None

    us = []
    for row in BeautifulSoup(us_html, 'html.parser').select('table tr'):
        cols = [cell.get_text(' ', strip=True) for cell in row.find_all('td', recursive=False)]
        if len(cols) >= 2:
            peak, trough = (parse_eng(value) for value in cols[:2])
            if peak and trough and trough >= START:
                us.append((peak, trough))
    rows = {}
    for row in BeautifulSoup(kr_html, 'html.parser').select('table tr'):
        cells = row.find_all(['th', 'td'], recursive=False)
        if not cells:
            continue
        label = cells[0].get_text(' ', strip=True)
        if label in ('정점', '저점'):
            text = row.get_text(' ', strip=True)
            rows[label] = [date(int(year), int(month), 1) for year, month in re.findall(r'(\d{4})\s*/\s*(\d{1,2})', text)]
    if len(rows.get('정점', [])) != len(rows.get('저점', [])):
        raise ValueError('KOSIS chronology pairing failed')
    kr = [(peak, trough) for peak, trough in zip(rows['정점'], rows['저점']) if trough >= START]
    if len(us) < 3 or len(kr) < 5:
        raise ValueError('Recession chronology incomplete')
    return {k: [[peak.isoformat(), trough.isoformat()] for peak, trough in pairs] for k, pairs in [('us', us), ('kr', kr)]}


def federal_election(year):
    first = date(year, 11, 1)
    return first + timedelta(days=(7 - first.weekday()) % 7 + 1)


def read_kr_elections(html):
    elections = []
    for box in BeautifulSoup(html, 'html.parser').select('.txt'):
        title, stamp = box.select_one('.tit'), box.select_one('.date')
        if not title or not stamp or not re.fullmatch(r'제\d+대 대통령선거', title.get_text(strip=True)):
            continue
        day = datetime.strptime(stamp.get_text(strip=True), '%Y.%m.%d').date()
        if day.year >= 1997:
            elections.append([day.isoformat(), title.get_text(strip=True)])
    if len(elections) < 7:
        raise ValueError('Election history incomplete')
    return sorted(elections)


def main():
    now = datetime.now(timezone(timedelta(hours=9)))
    today = now.date()
    completed_month = month_shift(today, -1)
    credit_data = json.loads((ROOT / 'data/macro/corporate_market.json').read_text(encoding='utf-8'))['series']
    with requests.Session() as session:
        rates_us = read_us_rates(session)
        rates_kr = parse_kr_rates(fetch(session, BOK).content)
        business_us = {date.fromisoformat(row['observation_date']): value for row in fred(session, 'CFNAIMA3')
                       if (value := number(row['CFNAIMA3'])) is not None}
        business_kr = kr_business(session)
        recessions = read_recessions(fetch(session, US_CHRONOLOGY).content, fetch(session, KR_CHRONOLOGY).content)
        elections_kr = read_kr_elections(fetch(session, NEC).content)
    if len(business_kr) < 500 or len(business_us) < 500:
        raise ValueError('Business activity history incomplete')
    elections_us = [[federal_election(year).isoformat(), '미국 대선' if year % 4 == 0 else '미국 중간선거']
                    for year in range(1996, today.year + 1, 2) if federal_election(year) <= today]
    primary_kr = credit_monthly(credit_data['kr_aa_spread'])
    if len(primary_kr) < 250:
        raise ValueError('Corporate bond history is missing')
    result = {
        'start': START.isoformat(), 'checked': today.isoformat(), 'fetched_at': now.isoformat(timespec='seconds'),
        'us': {'elections': elections_us, 'rates': rates_history(rates_us, today),
               'credit': credit_history(credit_monthly(credit_data['us_gz']), {}, completed_month),
               'business': business_history(business_us, 0), 'recessions': recessions['us']},
        'kr': {'elections': elections_kr, 'rates': rates_history(rates_kr, today),
               'credit': credit_history(primary_kr, credit_monthly(credit_data['kr_bbb_spread']), completed_month),
               'business': business_history(business_kr, 100), 'recessions': recessions['kr']},
        'sources': {'us_elections': FEC, 'kr_elections': NEC, 'us_rates': 'https://www.federalreserve.gov/monetarypolicy/openmarket.htm',
                    'kr_rates': BOK, 'us_credit': 'https://www.federalreserve.gov/econres/notes/feds-notes/updating-the-recession-risk-and-the-excess-bond-premium-20161006.html',
                    'kr_credit': 'https://ecos.bok.or.kr/', 'us_business': 'https://fred.stlouisfed.org/series/CFNAIMA3',
                    'kr_business': KOSIS, 'us_chronology': US_CHRONOLOGY, 'kr_chronology': KR_CHRONOLOGY},
    }
    for country in ('us', 'kr'):
        print(country, {key: (len(rows), rows[-1][0]) for key, rows in result[country].items()})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    tmp.replace(OUT)


if __name__ == '__main__':
    main()
