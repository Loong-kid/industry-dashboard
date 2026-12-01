"""Daily NYMEX contract histories from the same provider as the continuous cards."""
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

NY = ZoneInfo('America/New_York')
MONTH_CODES = 'FGHJKMNQUVXZ'
# Calendar years beyond the current one, plus extra months in the listing cycle.
LISTING = {'CL': (10, 2), 'BZ': (7, 3)}
HISTORY_YEARS = 2
YAHOO = 'https://finance.yahoo.com/quote/'


def candidates(product, day):
    years, extra = LISTING[product]
    first = day.year * 12 + day.month - 2  # Include the previous month for recently expired contracts.
    last = (day.year + years + 1) * 12 + extra
    for index in range(first, last):
        year, month = divmod(index, 12)
        yield f'{product}{MONTH_CODES[month]}{year % 100:02d}.NYM', f'{year:04d}-{month + 1:02d}'


def yahoo_chart(ticker, params):
    last_error = None
    for host in ('query1.finance.yahoo.com', 'query2.finance.yahoo.com'):
        try:
            url = f'https://{host}/v8/finance/chart/{requests.utils.quote(ticker, safe="")}'
            response = requests.get(url, params=params, headers={'User-Agent': 'Mozilla/5.0'}, timeout=12)
            if response.status_code == 404:
                error = response.json().get('chart', {}).get('error') or {}
                if error.get('code') == 'Not Found':
                    return None
            response.raise_for_status()
            data = response.json()['chart']['result'][0]
            meta = data['meta']
            if (meta.get('symbol'), meta.get('currency'), meta.get('instrumentType'),
                meta.get('dataGranularity'), meta.get('exchangeName'), meta.get('exchangeTimezoneName')) != (
                ticker, 'USD', 'FUTURE', '1d', 'NYM', NY.key):
                raise ValueError(f'Unexpected Yahoo contract identity for {ticker}')
            return data
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as error:
            last_error = error
    raise ValueError(f'No Yahoo Finance response for {ticker}') from last_error


def matching_contract(contracts, day, price):
    matches = [row for row in contracts if abs(row['closing_prices'].get(day, float('inf')) - price) < 0.005]
    return matches[0] if len(matches) == 1 else None


def refresh_contracts(prior, continuous, now, read_rows):
    """Keep fixed deliveries separate, retaining past observations when Yahoo delists a symbol."""
    local = now.astimezone(NY).date()
    discovery_month = local.strftime('%Y-%m')
    previous_contracts = {c['ticker']: c for c in prior.get('contracts', [])}
    unavailable = set(prior.get('unavailable', [])) if prior.get('discovery_month') == discovery_month else set()

    plan = [(ticker, delivery) for product in LISTING for ticker, delivery in candidates(product, local)]
    # Contracts outside the current listing scan are retained as historical contracts.
    result = previous_contracts.copy()
    candidates_set = {ticker for ticker, _ in plan}
    unavailable.intersection_update(candidates_set)

    def update(item):
        ticker, delivery = item
        previous = previous_contracts.get(ticker, {}).get('closing_prices', {})
        # Always check nearby months again. Far months without a Yahoo symbol are probed monthly.
        next_year = f'{local.year + 1:04d}-{local.month:02d}'
        if ticker in unavailable and delivery >= next_year:
            return ticker, delivery, None, False
        try:
            data = yahoo_chart(ticker, {'range': '1mo' if previous else f'{HISTORY_YEARS}y', 'interval': '1d'})
            points = read_rows({'chart': {'result': [data]}}, ticker, now, allow_empty=True) if data and data.get('timestamp') else []
            return ticker, delivery, {**previous, **dict(points)}, False
        except (ValueError, KeyError, IndexError, TypeError):
            return ticker, delivery, None, True

    errors = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for ticker, delivery, prices, error in pool.map(update, plan):
            if error:
                errors += 1
            elif prices:
                result[ticker] = {'ticker': ticker, 'delivery': delivery, 'closing_prices': dict(sorted(prices.items()))}
                unavailable.discard(ticker)
            elif prices == {}:
                unavailable.add(ticker)
    if not result:
        raise ValueError('No verified WTI or Brent futures contract observations')

    groups = {}
    for product, doc in continuous.items():
        day, price = next(iter(doc['series'].values()))[-1]
        rows = [row for row in result.values() if row['ticker'].startswith(product)]
        if not rows:
            raise ValueError(f'No verified contract observations for {product}')
        current = [row for row in rows if day in row['closing_prices']]
        front = matching_contract(current, day, price)
        groups[product] = {'observation': day, 'matched': front['ticker'] if front else None,
                           'priced_contracts': len(current)}
    name = 'WTI·브렌트 선물 월물'
    return {'name': name, 'updated': max(group['observation'] for group in groups.values()),
            'fetched': now.date().isoformat(), 'discovery_month': discovery_month,
            'unavailable': sorted(unavailable), 'groups': groups, 'errors': errors,
            'contracts': sorted(result.values(), key=lambda row: (row['ticker'][:2], row['delivery']))}


def save_contracts(path: Path, doc):
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
