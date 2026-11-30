"""Daily equity closes for the quantum-security company cards."""
import datetime as dt
import time

from drone_sources import prices
from fetch_drone import price_document
import requests


def collect_price(key, meta, asof, previous):
    symbol, currency = meta['symbol'], meta['price_currency']
    start = dt.date.fromisoformat(meta.get('price_start', str(int(asof[:4])-5)+asof[4:7]+'-01'))
    until = dt.date.fromisoformat(asof) + dt.timedelta(days=2)
    params = dict(period1=int(dt.datetime.combine(start, dt.time.min, dt.timezone.utc).timestamp()),
                  period2=int(dt.datetime.combine(until, dt.time.min, dt.timezone.utc).timestamp()),
                  interval='1d', includeAdjustedClose='true')
    headers = {'User-Agent': 'Mozilla/5.0'}
    last_error = None
    for host in ('query1.finance.yahoo.com', 'query2.finance.yahoo.com'):
        try:
            response = requests.get(f'https://{host}/v8/finance/chart/{symbol}', params=params, headers=headers, timeout=20)
            response.raise_for_status()
            payload = response.json()
            instrument = payload['chart']['result'][0]['meta']
            if instrument.get('instrumentType') != 'EQUITY':
                raise ValueError('Expected an equity quote')
            rows = prices(payload, symbol, asof, time.time(), currency=currency)
            rows = [r for r in rows if r[0] >= start.isoformat()]
            if not rows or previous and rows[-1][0] < previous.get('updated',''):
                raise ValueError('Incomplete price history')
            doc = price_document(f'price_quantum_{key}', meta['name'], symbol, rows, asof, True, meta['ir_url'], '')
            doc['description'] = doc['description'].strip()
            doc['unit'] = currency+'/주'
            doc['name'] = meta['name']+' · 주가'
            return doc
        except (requests.RequestException, ValueError, KeyError, TypeError, IndexError) as error:
            last_error = error
    if previous:
        status = dict(ok=False, checked=asof, message='주가 조회 실패 · 마지막 이력 유지')
        return dict(previous, collection_status=status)
    raise ValueError(f'{symbol}: {last_error}')
