"""PBR price bands for listed shipbuilders."""
import datetime as dt
import math
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from statistics import median

import requests

from fetch_shipbuilding_prices import META, OUT, load, save
from fetch_semicon_valuation import fx_price_rows
from semicon_valuation_sources import converted, naver_fundamentals, yahoo_fundamentals

COMPANIES = ('hhi', 'samsung_heavy', 'hanwha_ocean', 'mhi', 'kawasaki', 'mitsui_es', 'namura',
             'china_cssc', 'yangzijiang', 'hengli', 'comec')
BAND_START = '2024-01-01'
BAND_FACTORS = (.5, .75, 1, 1.25, 1.5)
MAX_BPS_AGE = 460
BPS_TAGS = ','.join(
    period + field for period in ('annual', 'quarterly')
    for field in ('CommonStockEquity', 'OrdinarySharesNumber')
)
KST = dt.timezone(dt.timedelta(hours=9))


def download(url, **params):
    response = requests.get(url, params=params, headers={'User-Agent': 'Mozilla/5.0'}, timeout=(8, 20))
    response.raise_for_status()
    return response.json()


def financials(spec, now):
    symbol = spec['symbol']
    asof = now.astimezone(KST).date().isoformat()
    if spec['market'] == 'kr':
        code = symbol.split('.')[0]
        annual, quarterly = [download(f'https://m.stock.naver.com/api/stock/{code}/finance/{period}')
                             for period in ('annual', 'quarter')]
        fund = naver_fundamentals(annual, quarterly, code, asof)
        # Use post-recapitalization 2023 year-end BPS and subsequent filings.
        return [row for row in fund['bps'] if row[0] >= '2023-12-31']

    payload = download(f'https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{symbol}',
                       type=BPS_TAGS, period1=1640995200, period2=int(now.timestamp()))
    # Yahoo's ordinary shares history for these listings is already on the
    # split-adjusted basis used by its closes. Do not divide those BPS twice.
    return yahoo_fundamentals(payload, symbol, asof)['bps']


def exchange_rates(source, target, since, now):
    # Both legs have to use the same observation date.
    params = dict(interval='1d', period1=int(since.timestamp()), period2=int(now.timestamp()))
    legs = []
    for currency in (source, target):
        payload = download(f'https://query1.finance.yahoo.com/v8/finance/chart/{currency}=X', **params)
        legs.append(dict(fx_price_rows(payload, 'USD', currency, now.date().isoformat(), int(now.timestamp()))))
    base, quote = legs
    rates = [[date, quote[date] / base[date]] for date in sorted(base.keys() & quote.keys())]
    if not rates:
        raise ValueError('No common FX closes')
    return rates


def build_band(key, spec, price, bps_rows, checked, fx=None):
    fx = fx or {}
    dates = [dt.date.fromisoformat(row[0]) for row in bps_rows]
    known_bps = []
    ratios = []
    for date, close in price['series']['종가']:
        day = dt.date.fromisoformat(date)
        index = bisect_right(dates, day) - 1
        if index < 0:
            continue
        if (day - dates[index]).days <= MAX_BPS_AGE and bps_rows[index][1] > 0:
            bps = converted(bps_rows[index], date, spec['currency'], fx)
            if bps is not None and date >= BAND_START:
                ratios.append(close / bps)
        else:
            bps = None
        known_bps.append((date, close, bps, bps_rows[index][0]))

    if not ratios or not known_bps:
        raise ValueError('No matched positive book value and stock price')
    base = median(ratios)
    multiples = sorted({round(base * factor, 2) for factor in BAND_FACTORS} - {0})
    series = {'종가': [[date, close] for date, close, _, _ in known_bps]}
    for multiple in multiples:
        series[f'{multiple:.2f}배'] = [[date, round(bps * multiple, 4) if bps is not None else None]
                                       for date, _, bps, _ in known_bps]

    last_date, close, bps, basis_date = known_bps[-1]
    result = f'최근 PBR {close / bps:.2f}배 · BPS {bps:,.2f} {spec["currency"]} ({basis_date})' if bps else '최근 유효 BPS 미확보'
    source = 'NAVER/FnGuide 실제 BPS' if spec['market'] == 'kr' else 'Yahoo Finance · 보통주 귀속 자본과 기말 유통주식수'
    source_url = (f"https://finance.naver.com/item/main.naver?code={spec['symbol'].split('.')[0]}"
                  if spec['market'] == 'kr' else f"https://finance.yahoo.com/quote/{spec['symbol']}/balance-sheet/")
    fx_notes = [dict(label='환율', value='위안화 BPS를 거래 통화로 환산합니다. 해당 거래일까지 확보된 최근 일별 USD 교차환율을 사용합니다.')] if fx else []
    return dict(
        id='pbr_band_' + key, name=spec['name'] + ' · PBR 밴드', ticker=spec['symbol'],
        unit=spec['currency'], frequency='daily', frequency_label='일별 종가 · 결산 BPS',
        updated=last_date, fetched=checked, stale_days=4, wide_card=True, compact_ticks=True,
        compact_tooltip=True, span_gaps=False, series=series, default_series=list(series),
        source=source, source_url=source_url, methodology_url=spec['source_url'],
        bps_history=bps_rows, split_basis=price.get('splits', []), band_multiples=multiples, median_pbr=round(base, 4),
        latest_pbr=round(close / bps, 4) if bps else None, latest_bps_date=basis_date if bps else None,
        latest_bps=round(bps, 8) if bps else None,
        description=result + '. 전사 연결 기준입니다.',
        basis_details=[
            dict(label='산식', value='PBR은 종가 ÷ 양의 BPS입니다. 밴드 가격은 BPS × 표시 배수입니다.'),
            dict(label='배수 기준', value=f'{BAND_START} 이후 확보된 유효 일별 PBR 중앙값 {base:.2f}배의 0.5·0.75·1·1.25·1.5배입니다.'),
            dict(label='보고 BPS', value=source + '를 사용합니다. 일본은 공급자의 분할 반영 주식수와 분할 반영 종가를 사용합니다.'),
            *fx_notes,
            dict(label='이력·시점', value=f'{known_bps[0][0]}부터 확보했습니다. 결산 기준으로 계산해 실제 공시일보다 앞서 반영될 수 있습니다. BPS가 0 이하이거나 460일을 넘으면 밴드를 비웁니다.'),
        ],
        collection_status=dict(ok=True, checked=checked, message='BPS와 확정 종가 확인 완료'),
    )


def collect_company(key, spec, now):
    path = OUT / f'pbr_band_{key}.json'
    previous = load(path, {})
    price = load(OUT / f'stock_price_{key}.json', {})
    checked = now.astimezone(KST).date().isoformat()
    try:
        if price['ticker'] != spec['symbol'] or price['unit'] != spec['currency']:
            raise ValueError('Price identity or currency mismatch')
        fresh = [row for row in financials(spec, now)
                 if row[0] >= spec.get('pbr_since', '') and math.isfinite(row[1])]
        if not fresh or (previous and fresh[-1][0] < previous['bps_history'][-1][0]):
            raise ValueError('No current reported BPS')
        # The vendor can restate per-share history after a split. Rebuild
        # from its current basis instead of joining pre-split stored BPS.
        if previous and previous['split_basis'] != price.get('splits', []):
            old_splits = {tuple(event) for event in previous['split_basis']}
            factor = math.prod(ratio for date, ratio in price.get('splits', []) if (date, ratio) not in old_splits)
            overlap = {row[0]: row[1] for row in previous['bps_history'] if row[1] > 0}
            checks = [overlap[row[0]] / row[1] for row in fresh if row[0] in overlap and row[1] > 0]
            if factor != 1 and (not checks or not .8 <= median(checks) / factor <= 1.2):
                raise ValueError('BPS split adjustment not yet confirmed')
            previous_rows = []
        else:
            previous_rows = previous.get('bps_history', [])
        rows = {row[0]: row for row in previous_rows}
        rows.update({row[0]: row for row in fresh})
        bps_rows = [rows[date] for date in sorted(rows)]
        since = dt.datetime.fromisoformat(bps_rows[0][0]).replace(tzinfo=dt.timezone.utc) - dt.timedelta(days=7)
        fx = {source + spec['currency']: exchange_rates(source, spec['currency'], since, now)
              for source in {row[2] for row in bps_rows} - {spec['currency']}}
        doc = build_band(key, spec, price, bps_rows, checked, fx)
        if not price.get('collection_status', {}).get('ok'):
            doc['collection_status'].update(ok=False, message='최근 종가 확인 필요 · 확인된 종가로 계산')
    except (requests.RequestException, ValueError, ArithmeticError, KeyError, IndexError) as error:
        if not previous:
            raise RuntimeError(f'{key}: no validated PBR data') from error
        doc = previous
        doc['collection_status'] = dict(ok=False, checked=checked, message='조회 확인 필요 · 마지막 성공 밴드 유지')
        print(f'{key}: {type(error).__name__} {error}', flush=True)
    save(path, doc)
    print(key, doc['updated'], doc['latest_pbr'], 'PBR', len(doc['bps_history']), 'reported BPS', flush=True)
    return doc


def collect():
    registry = load(META, {})['companies']
    now = dt.datetime.now(dt.timezone.utc)
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda key: collect_company(key, registry[key], now), COMPANIES))


if __name__ == '__main__':
    collect()
