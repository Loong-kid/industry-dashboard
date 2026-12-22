"""Listed subsidiaries' market cap vs their listed parent's (자본시장활성화 TF > 모회사·자회사 시총).

For every KOSPI/KOSDAQ company that directly holds 20% or more of another listed company:
  simple    = sum of those subsidiaries' market caps / parent market cap
  weighted  = sum of (stake x subsidiary market cap) / parent market cap
Caps are common stock only (Naver Pay Securities); stakes come from parent_stakes.json (fetch_parent_stakes.py).
Only direct stakes count: a grandchild's value already sits inside the subsidiary's own market cap.

Outputs
  data/capital_market/parent_ratio.json          one row per parent, latest ratios and history statistics
  data/capital_market/parent_ratio/<code>.json   [date, simple, weighted], one row per line

History: five years of week-end points are backfilled once per parent from split-adjusted closes x today's share
counts x today's stakes, which is an approximation. From "live_from" on, each daily run appends the real figures of
that day and never rewrites earlier ones.

    python scripts/fetch_parent_ratio.py
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import statistics

from fetch_capital_market import EXPECTED_ERRORS, KST, STOCK, WATCHLIST, allowed_date, naver_facts
from fetch_parent_stakes import OUT as STAKES
from fetch_parent_stakes import market_list
from fetch_preferred import closes, fetch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/capital_market/parent_ratio.json'
SERIES = ROOT / 'data/capital_market/parent_ratio'
SUBSIDIARY_PCT = 20.0
BACKFILL_DAYS = 365 * 5
BACKFILL_SESSIONS = 1300
EOK = 1e8


def trading_day(stocks, now):
    """Date of the closes in the listing feed, or an error while the market is open."""
    if any(s['status'] == 'OPEN' for s in stocks.values()):
        raise ValueError('The market is open; ratios are recorded after the close')
    day = max(s['traded_at'][:10] for s in stocks.values())
    if day > allowed_date(now).isoformat():
        raise ValueError(f'{day}: closes are not final yet')
    if (now.astimezone(KST).date() - date.fromisoformat(day)).days > 12:
        raise ValueError(f'{day}: the listing feed is stale')
    return day


def ratios(parent_cap, holdings, caps):
    """(simple, weighted) over holdings whose cap is known; None when there are none."""
    known = [(h['pct'], caps[h['code']]) for h in holdings if caps.get(h['code'])]
    if not known or not parent_cap:
        return None
    return (round(sum(cap for _, cap in known) / parent_cap, 3),
            round(sum(pct / 100 * cap for pct, cap in known) / parent_cap, 3))


def week_ends(rows):
    """Last row of each ISO week."""
    last = {}
    for row in rows:
        last[date.fromisoformat(row[0]).isocalendar()[:2]] = row
    return [last[k] for k in sorted(last)]


def backfill(parent, subs, stocks, prices, until):
    """Week-end ratios before `until` from adjusted closes and today's share counts."""
    own = prices(parent)
    children = {h['code']: prices(h['code']) for h in subs}
    start = (date.fromisoformat(until) - timedelta(days=BACKFILL_DAYS)).isoformat()
    rows = []
    for day in sorted(own):
        if not start <= day < until:
            continue
        caps = {code: series[day] * stocks[code]['shares'] for code, series in children.items() if day in series}
        value = ratios(own[day] * stocks[parent]['shares'], subs, caps)
        if value:
            rows.append([day, *value])
    return week_ends(rows)


def stats(rows):
    weekly = week_ends(rows)
    last_day, latest = date.fromisoformat(rows[-1][0]), rows[-1][2]

    def window(days):
        cut = (last_day - timedelta(days=days)).isoformat()
        return [r[2] for r in weekly if r[0] > cut]

    y1, y3 = window(365), window(365 * 3)
    return {'weighted_1y_avg': round(statistics.fmean(y1), 3), 'weighted_1y_min': min(y1), 'weighted_1y_max': max(y1),
            # Share of the last 3 years' week-ends at or below today's ratio (100 = highest in 3 years).
            'weighted_3y_pctile': round(100 * sum(v <= latest for v in y3) / len(y3)),
            'first_date': rows[0][0], 'points': len(rows)}


def load_series(code):
    path = SERIES / f'{code}.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def save_series(doc):
    SERIES.mkdir(parents=True, exist_ok=True)
    head = json.dumps({k: v for k, v in doc.items() if k != 'rows'}, ensure_ascii=False)
    path = SERIES / f"{doc['code']}.json"
    tmp = path.with_suffix('.tmp')
    tmp.write_text(head[:-1] + ',\n"rows": [\n' + ',\n'.join(json.dumps(r) for r in doc['rows']) + '\n]}\n', encoding='utf-8')
    os.replace(tmp, path)


def holding_registry():
    return {code: group for group, items in json.loads(WATCHLIST.read_text(encoding='utf-8')).items() for code in items}


def listed_holdings(entry, stocks):
    return [{**{k: h[k] for k in ('code', 'pct', 'asof', 'rcept_no')}, 'name': stocks[h['code']]['name'],
             'cap_eok': round(stocks[h['code']]['cap'] / EOK)}
            for h in entry['holdings'] if h['code'] in stocks]


def book_value(code):
    try:
        facts = naver_facts(fetch(f'{STOCK}/{code}/integration').json(), code)
        return facts['bps'], facts['bps_month']
    except EXPECTED_ERRORS as error:
        print(f'{code} book value unavailable: {type(error).__name__}', flush=True)
        return None, None


def collect(now):
    stocks = market_list()
    day = trading_day(stocks, now)
    stakes = json.loads(STAKES.read_text(encoding='utf-8'))
    groups = holding_registry()
    old = {r['code']: r for r in (json.loads(OUT.read_text(encoding='utf-8'))['rows'] if OUT.exists() else [])}
    cache = {}

    def prices(code):
        if code not in cache:
            cache[code] = closes(code, BACKFILL_SESSIONS, day)
        return cache[code]

    def build(item):
        parent, entry = item
        me = stocks[parent]
        held = listed_holdings(entry, stocks)
        subs = sorted((h for h in held if h['pct'] >= SUBSIDIARY_PCT), key=lambda h: -h['cap_eok'])
        if not subs:
            return None
        caps = {h['code']: stocks[h['code']]['cap'] for h in held}
        simple, weighted = ratios(me['cap'], subs, caps)
        series = load_series(parent)
        if series is None:
            try:
                past = backfill(parent, subs, stocks, prices, day)
            except EXPECTED_ERRORS as error:
                print(f"{parent} {me['name']} history starts today: {error}", flush=True)
                past = []
            series = {'code': parent, 'name': me['name'], 'live_from': day,
                      'columns': ['date', 'simple', 'weighted'], 'rows': past}
        series['name'] = me['name']
        series['rows'] = [r for r in series['rows'] if r[0] < day] + [[day, simple, weighted]]
        save_series(series)
        bps, bps_month = book_value(parent)
        if bps is None and parent in old:
            bps, bps_month = old[parent].get('bps'), old[parent].get('bps_month')
        others = sorted((h for h in held if h['pct'] < SUBSIDIARY_PCT), key=lambda h: -h['pct'] * h['cap_eok'])
        return {'code': parent, 'name': me['name'], 'market': me['market'], 'holding': groups.get(parent),
                'close': me['close'], 'cap_eok': round(me['cap'] / EOK), 'bps': bps, 'bps_month': bps_month,
                'pbr': round(me['close'] / bps, 3) if bps and bps > 0 else None,
                'sub_cap_eok': sum(h['cap_eok'] for h in subs), 'simple': simple, 'weighted': weighted,
                'weighted_all': ratios(me['cap'], held, caps)[1], 'subs': subs, 'others': others,
                'stake_asof': max(h['asof'] for h in subs), 'live_from': series['live_from'],
                **stats(series['rows'])}

    items = [(code, entry) for code, entry in stakes['rows'].items() if code in stocks]
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = [r for r in pool.map(build, items) if r]
    if len(rows) < max(100, 0.8 * len(old)):
        raise ValueError(f'Only {len(rows)} parents (was {len(old)}); the last snapshot is kept')
    return {
        'id': OUT.stem, 'name': '모회사 · 상장 자회사 시총 비율', 'updated': day,
        'fetched': now.astimezone(KST).date().isoformat(), 'fetched_at': now.isoformat(), 'stale_days': 5,
        'source': '네이버페이 증권 (시가총액) · DART 최대주주 현황·타법인 출자현황 (지분율)', 'source_url': 'https://opendart.fss.or.kr/',
        'subsidiary_pct': SUBSIDIARY_PCT, 'listed_total': sum(c[-1] == '0' for c in stocks), 'stakes_scanned': stakes['scanned'],
        'rows': sorted(rows, key=lambda r: (-r['weighted'], r['code'])),
    }


if __name__ == '__main__':
    snapshot = collect(datetime.now(timezone.utc))
    OUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f"{snapshot['updated']}: {len(snapshot['rows'])} parents, "
          f"{sum(r['weighted'] >= 1 for r in snapshot['rows'])} with stakes worth more than their own market cap")
