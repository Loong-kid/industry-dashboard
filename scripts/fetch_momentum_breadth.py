"""Publish daily US market breadth alongside the industry rankings."""

import csv
import datetime as dt
import io
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from zoneinfo import ZoneInfo

import requests

from fetch_momentum import OUT, read, write
from semicon_valuation_sources import price_rows

PATH = OUT / 'breadth_us.json'
NY = ZoneInfo('America/New_York')
IVV = 'https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf'
NASDAQ = 'https://www.nasdaqtrader.com/dynamic/dailyfiles'
START = '2025-11-01'
MIN_COVERAGE = 0.98
SOURCE_ERRORS = (requests.RequestException, ValueError, KeyError, IndexError, ArithmeticError)


def download(url, **params):
    response = requests.get(url, params=params, timeout=20, headers={'User-Agent': 'Mozilla/5.0'})
    response.raise_for_status()
    return response


def parse_ivv(text):
    lines = text.lstrip('\ufeff').splitlines()
    heading = next((i for i, line in enumerate(lines) if line.startswith('Ticker,')), None)
    if heading is None or lines[0] != 'iShares Core S&P 500 ETF':
        raise ValueError('Invalid IVV holdings download')
    holdings_date = dt.datetime.strptime(next(csv.reader([lines[1]]))[1], '%b %d, %Y').date().isoformat()
    symbols = sorted({
        row['Ticker'].strip().replace(' ', '-').replace('.', '-')
        for row in csv.DictReader(lines[heading:]) if row['Type'] == 'EQUITY'
    })
    if not 490 <= len(symbols) <= 510:
        raise ValueError(f'Unexpected IVV equity count: {len(symbols)}')
    return holdings_date, symbols


def parse_nasdaq(text, year, end):
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not {'Date', 'Composite', 'Advances', 'Declines', 'Unchanged'} <= set(reader.fieldnames or []):
        raise ValueError(f'Invalid Nasdaq Trader archive for {year}')
    history = {}
    for row in reader:
        if not row['Date']:
            continue
        day = dt.datetime.strptime(row['Date'].split()[0], '%m/%d/%Y').date()
        if day.year != year or day.isoformat() > end:
            continue
        index = float(row['Composite'])
        counts = [row[key] for key in ('Advances', 'Declines', 'Unchanged')]
        if not 0 < index < float('inf'):
            raise ValueError(f'Invalid Nasdaq Composite index for {day}')
        if day.isoformat() in history:
            raise ValueError(f'Duplicate Nasdaq Trader observation for {day}')
        if any(value is None or not value.strip() for value in counts):
            history[day.isoformat()] = [index, None, None, None, None]
            continue
        counts = list(map(Decimal, counts))
        if any(n != int(n) or n < 0 for n in counts) or sum(counts) == 0:
            raise ValueError(f'Invalid Nasdaq Trader observation for {day}')
        history[day.isoformat()] = [index, *map(int, counts), int(sum(counts))]
    if not history:
        raise ValueError(f'Empty Nasdaq Trader archive for {year}')
    return history


def yahoo(symbol, first, now, quote_type):
    def stamp(date):
        return int(dt.datetime.fromisoformat(date).replace(tzinfo=NY).timestamp())

    local = now.astimezone(NY)
    response = download(
        f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}',
        period1=stamp(first), period2=stamp((local.date() + dt.timedelta(days=1)).isoformat()),
        interval='1d', events='splits',
    )
    rows, _, meta = price_rows(response.json(), symbol, 'USD', local.date().isoformat(), int(now.timestamp()), first)
    if meta.get('instrumentType') != quote_type or meta.get('exchangeTimezoneName') != NY.key:
        raise ValueError(f'Unexpected security type or exchange timezone for {symbol}')
    return dict(rows)


def count_moves(prices, previous_day, day, member_count):
    up = down = flat = 0
    for closes in prices:
        previous, current = closes.get(previous_day), closes.get(day)
        if previous is None or current is None:
            continue
        up += current > previous
        down += current < previous
        flat += current == previous
    if (up + down + flat) / member_count >= MIN_COVERAGE:
        return [up, down, flat, member_count]
    return None


def collect_sp500(series, index, now):
    history = {row[0]: row[1:] for row in series.get('history', [])}
    last = max(history, default='')
    calendar = sorted(index)
    if last and last not in index:
        raise ValueError(f'S&P 500 calendar has no close for the last published session {last}')
    pending = [(a, b) for a, b in zip(calendar, calendar[1:]) if b > last and b >= START]
    if not pending:
        return series
    holdings_date, symbols = parse_ivv(download(f'{IVV}/latest-holdings.csv', date=calendar[-1]).text)
    pending = [(a, b) for a, b in pending if b <= holdings_date]
    if not pending:
        raise ValueError(f'Waiting for IVV holdings after {last}')

    # Keep the scheduled momentum job able to publish the other markets when
    # the price provider slows down or rate-limits a large batch.
    deadline = time.monotonic() + 150

    def get_prices(symbol):
        if time.monotonic() >= deadline:
            return {}
        try:
            return yahoo(symbol, pending[0][0], now, 'EQUITY')
        except SOURCE_ERRORS as error:
            print(f'{symbol}: {error}', flush=True)
            return {}

    with ThreadPoolExecutor(max_workers=8) as pool:
        prices = list(pool.map(get_prices, symbols))

    # A failed session interrupts the sum until it can be collected.
    for previous_day, day in pending:
        counts = count_moves(prices, previous_day, day, len(symbols))
        if counts is None:
            if not history:
                continue  # initial listing histories may start on different dates
            print(f'S&P 500 {day}: paired price coverage below {MIN_COVERAGE:.0%}', flush=True)
            break
        history[day] = [index[day], *counts]
    if max(history, default='') == last:
        raise ValueError('No new S&P 500 session has adequate paired-price coverage')
    return {
        'history': [[date, *values] for date, values in sorted(history.items())],
        'holdings_date': holdings_date,
        'backfill_holdings_date': series.get('backfill_holdings_date', holdings_date),
    }


def collect_nasdaq(series, end):
    history = {row[0]: row[1:] for row in series.get('history', [])}
    start_year = int(max(history, default=end)[:4])
    # Keep old observations when the public year-to-date file rolls over.
    for year in range(start_year, int(end[:4]) + 1):
        try:
            try:
                text = download(f'{NASDAQ}/daily{year}.csv').text
            except requests.RequestException:
                text = download(f'{NASDAQ}/daily{year}.txt').text
            for day, values in parse_nasdaq(text, year, end).items():
                if values[1] is not None or day not in history:
                    history[day] = values
        except SOURCE_ERRORS as error:
            if year == int(end[:4]):
                raise
            print(f'Nasdaq Trader {year}: {error}', flush=True)
    return {'history': [[date, *values] for date, values in sorted(history.items())]}


def run():
    saved = read(PATH, {})
    now = dt.datetime.now(dt.timezone.utc)
    local = now.astimezone(NY)
    last = saved.get('sp500', {}).get('history', [])
    first = last[-1][0] if last else (dt.date.fromisoformat(START) - dt.timedelta(days=7)).isoformat()
    index = {}
    try:
        index = yahoo('^GSPC', first, now, 'INDEX')
    except SOURCE_ERRORS as error:
        print(f'S&P 500 index: {error}', flush=True)
    end = max(index, default=(local.date() - dt.timedelta(days=local.hour < 16)).isoformat())
    result = dict(saved)
    collectors = [('nasdaq', lambda series: collect_nasdaq(series, end))]
    if index:
        collectors.append(('sp500', lambda series: collect_sp500(series, index, now)))
    for key, collect in collectors:
        try:
            result[key] = collect(saved.get(key, {}))
        except SOURCE_ERRORS as error:
            print(f'{key}: {error}', flush=True)
        history = result.get(key, {}).get('history', [])
        print(f'{key}: {len(history)} sessions, latest {history[-1][0] if history else "unavailable"}', flush=True)
    if index and end >= result.get('market_date', ''):
        result['market_date'] = end
    dates = [
        row[0] for key in ('sp500', 'nasdaq')
        for row in result.get(key, {}).get('history', []) if row[2] is not None
    ]
    if not dates:
        raise RuntimeError('Neither market breadth series could be collected')
    result.update(name='미국 시장 등락주선', updated=max(dates))
    if result != saved:
        result['fetched'] = now.date().isoformat()
        write(PATH, result)


if __name__ == '__main__':
    run()
