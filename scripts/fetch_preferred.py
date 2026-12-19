"""Korean preferred shares vs their common shares (자본시장활성화 TF > 우선주).

Every listed preferred share (KOSPI + KOSDAQ) is paired with its common share: a preferred code ends in a
non-zero character and its common share has the same first five characters followed by 0 (005935 -> 005930).
Daily closes come from Naver Pay Securities' daily chart (split-adjusted, up to 3,000 sessions, i.e. since late 2014).

Outputs
  data/capital_market/preferred.json            one row per pair: latest prices, gap and gap statistics
  data/capital_market/preferred/<code>.json     daily history [date, common close, preferred close], one row per line

Gap (괴리율) = (common - preferred) / common x 100. A positive gap means the preferred trades below the common.
Daily runs fetch the last 40 sessions and append; a pair is refetched in full when the overlap disagrees
(a split or other adjustment rewrote history) or when its file is missing.

    python scripts/fetch_preferred.py
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import statistics
import xml.etree.ElementTree as ET


from fetch_capital_market import EXPECTED_ERRORS, KST, allowed_date, fetch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/capital_market/preferred.json'
SERIES = ROOT / 'data/capital_market/preferred'
LIST = 'https://m.stock.naver.com/api/stocks/marketValue/{market}'
CHART = 'https://fchart.stock.naver.com/sise.nhn'
FULL, RECENT = 3000, 40
MARKETS = ('KOSPI', 'KOSDAQ')


def listed(market):
    """All listed stocks of a market from Naver's market-cap ranking (ETF/ETN excluded by stockEndType)."""
    stocks, page = {}, 1
    while True:
        data = fetch(LIST.format(market=market), page=page, pageSize=100).json()
        for s in data['stocks']:
            if s.get('stockEndType') == 'stock':
                cap = str(s.get('marketValue') or '').replace(',', '')
                stocks[s['itemCode']] = {'name': s['stockName'], 'market': market,
                                         'cap_eok': int(cap) if cap.isdigit() else None}
        if page * 100 >= int(data['totalCount']):
            return stocks
        page += 1


def pairs_from(stocks):
    pairs = []
    for code, meta in stocks.items():
        if code[-1] == '0':
            continue
        common = code[:5] + '0'
        if common in stocks and stocks[common]['market'] == meta['market']:
            pairs.append({'code': code, 'name': meta['name'], 'market': meta['market'], 'pref_cap_eok': meta['cap_eok'],
                          'common_code': common, 'common_name': stocks[common]['name'],
                          'common_cap_eok': stocks[common]['cap_eok']})
    if len(pairs) < 50:
        raise ValueError(f'Only {len(pairs)} preferred pairs found; the listing feed looks truncated')
    return sorted(pairs, key=lambda p: p['code'])


def closes(code, count, limit):
    root = ET.fromstring(fetch(CHART, symbol=code, timeframe='day', count=count, requestType=0).text)
    chart = root.find('chartdata')
    if chart is None or chart.get('symbol') != code or chart.get('timeframe') != 'day':
        raise ValueError(f'{code}: unexpected chart identity')
    out = {}
    for item in chart.findall('item'):
        day, _, _, _, close, _ = item.attrib['data'].split('|')
        day = f'{day[:4]}-{day[4:6]}-{day[6:]}'
        close = float(close)
        if day <= limit and close > 0:
            out[day] = int(close) if close.is_integer() else close
    if not out:
        raise ValueError(f'{code}: no closes')
    return out


def joined(common, pref):
    return [[d, common[d], pref[d]] for d in sorted(set(common) & set(pref))]


def load_series(code):
    path = SERIES / f'{code}.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def save_series(doc):
    SERIES.mkdir(parents=True, exist_ok=True)
    head = {k: v for k, v in doc.items() if k != 'rows'}
    body = ',\n'.join(json.dumps(r, ensure_ascii=False) for r in doc['rows'])
    text = json.dumps(head, ensure_ascii=False)[:-1] + ',\n"rows": [\n' + body + '\n]}\n'
    path = SERIES / f"{doc['code']}.json"
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def update_pair(pair, limit):
    old = load_series(pair['code'])
    rows = None
    if old and old.get('common_code') == pair['common_code'] and old.get('rows'):
        recent = joined(closes(pair['common_code'], RECENT, limit), closes(pair['code'], RECENT, limit))
        overlap = {r[0]: r for r in old['rows']}
        consistent = all(overlap[r[0]][1:] == r[1:] for r in recent if r[0] in overlap)
        if recent and consistent and any(r[0] in overlap for r in recent):
            merged = {r[0]: r for r in old['rows']}
            merged.update({r[0]: r for r in recent})
            rows = [merged[d] for d in sorted(merged)]
    if rows is None:  # first run, adjustment detected, or no overlap: take the whole history again
        rows = joined(closes(pair['common_code'], FULL, limit), closes(pair['code'], FULL, limit))
    if not rows:
        raise ValueError(f"{pair['code']}: no common trading days")
    doc = {'code': pair['code'], 'name': pair['name'], 'common_code': pair['common_code'],
           'common_name': pair['common_name'], 'columns': ['date', 'common', 'preferred'], 'rows': rows}
    save_series(doc)
    return doc


def gap(row):
    return round(100 * (row[1] - row[2]) / row[1], 2)


def stats(rows):
    last_day = date.fromisoformat(rows[-1][0])
    gaps = [(r[0], gap(r)) for r in rows]

    def window(days):
        cut = (last_day - timedelta(days=days)).isoformat()
        return [g for d, g in gaps if d > cut]

    y1, y3 = window(365), window(365 * 3)
    latest = gaps[-1][1]
    return {
        'date': rows[-1][0], 'common_close': rows[-1][1], 'pref_close': rows[-1][2], 'gap': latest,
        'gap_1y_avg': round(statistics.fmean(y1), 2), 'gap_1y_min': min(y1), 'gap_1y_max': max(y1),
        'gap_3y_avg': round(statistics.fmean(y3), 2),
        'gap_all_avg': round(statistics.fmean(g for _, g in gaps), 2),
        # Share of the last 3 years' sessions whose gap was at or below today's (100 = widest in 3 years).
        'gap_3y_pctile': round(100 * sum(g <= latest for g in y3) / len(y3)),
        'first_date': rows[0][0], 'sessions': len(rows),
    }


def collect(now):
    limit = allowed_date(now).isoformat()
    stocks = {}
    for market in MARKETS:
        stocks.update(listed(market))
    pairs = pairs_from(stocks)
    previous = {r['code']: r for r in (json.loads(OUT.read_text(encoding='utf-8'))['rows'] if OUT.exists() else [])}

    def build(pair):
        try:
            return {**pair, **stats(update_pair(pair, limit)['rows'])}
        except EXPECTED_ERRORS as error:
            print(f"{pair['code']} {pair['name']} kept the previous row: {error}", flush=True)
            return previous.get(pair['code'])

    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = [r for r in pool.map(build, pairs) if r]
    if len(rows) < 0.8 * len(pairs):
        raise ValueError('Fewer than 80% of preferred pairs were updated; the last snapshot is kept.')
    updated = max(r['date'] for r in rows)
    return {
        'id': OUT.stem, 'name': '우선주 · 본주 괴리율', 'updated': updated,
        'fetched': now.astimezone(KST).date().isoformat(), 'fetched_at': now.isoformat(), 'stale_days': 5,
        'source': '네이버페이 증권 (일별 수정주가)', 'source_url': 'https://m.stock.naver.com/',
        'gap_formula': '(본주 − 우선주) ÷ 본주 × 100',
        'note': ('코스피·코스닥에 상장된 우선주 전부를 본주와 짝지었습니다(우선주 코드 앞 다섯 자리 + 0 = 본주 코드). '
                 '가격은 네이버페이 증권 일별 수정주가 종가이고 최대 3,000거래일(2014년 하반기부터)까지 받습니다. '
                 '괴리율이 클수록 우선주가 본주보다 싸게 거래된다는 뜻이고, 음수는 우선주가 본주보다 비싸다는 뜻입니다(거래가 적은 우선주에서 자주 나타남).'),
        'rows': sorted(rows, key=lambda r: (-(r.get('common_cap_eok') or 0), r['code'])),
    }


if __name__ == '__main__':
    snapshot = collect(datetime.now(timezone.utc))
    OUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f"{snapshot['updated']}: {len(snapshot['rows'])} preferred pairs")
