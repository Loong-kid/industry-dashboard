"""Refresh listed shipping company prices, valuations and reported results."""
import calendar
import datetime as dt

from company_period_views import add_period_views
from fetch_semicon_valuation import ROOT, TYPES, collect, load, save
from semicon_valuation_sources import finite, yahoo_fundamentals

REGISTRY = ROOT / 'manual/shipping-companies/companies.json'
OUT = ROOT / 'data/shipping'
CACHE = ROOT / '.cache/shipping-companies'
METRICS = {'revenue': ('TotalRevenue', '매출'), 'profit': ('OperatingIncome', '영업손익')}
PERIODS = {'quarterly': '3M', 'annual': '12M'}
FINANCIAL_TYPES = TYPES + ',' + ','.join(period + tag for period in PERIODS for tag, _ in METRICS.values())
METHODOLOGY = (
    '상장 주식의 분할 반영 종가를 사용하며 배당 재투자는 포함하지 않습니다. '
    'PER은 실적 TTM 희석 EPS, PBR은 공시 기반 기말 BPS로 계산합니다. '
    '실적과 거래 통화가 다르면 해당 가격일 이전의 환율을 반영합니다. '
    'EPS·BPS가 0 이하이거나 이력이 부족하면 배수를 표시하지 않습니다. '
    '밴드는 2022년 이후 양의 유효 배수 중앙값의 0.5·0.75·1·1.25·1.5배입니다. '
    '회계기간 기준의 참고치이며 당시 공시 일정을 재현하는 백테스트가 아닙니다.'
)


def statements(payload, symbol, asof, currency):
    rows = {}
    expected = {period + tag: months for period, months in PERIODS.items() for tag, _ in METRICS.values()}
    for series in payload['timeseries'].get('result') or []:
        tag = series['meta']['type'][0]
        if tag not in expected:
            continue
        if series['meta']['symbol'][0].upper() != symbol.upper():
            raise ValueError('Financial issuer identity mismatch')
        values = rows.setdefault(tag, {})
        for point in series.get(tag, []):
            end = dt.date.fromisoformat(point['asOfDate']).isoformat()
            amount = point.get('reportedValue', {}).get('raw')
            if ('2022-01-01' <= end <= asof and point.get('periodType') == expected[tag]
                    and point.get('currencyCode') == currency and finite(amount)):
                values[end] = amount
    return {tag: sorted(points.items()) for tag, points in rows.items()}


def period_axis(points, step):
    """Leave unobserved fiscal periods as gaps between reported dates."""
    mapping = {int(date[:4]) * 12 + int(date[5:7]) - 1: (date, value) for date, value in points.items()}
    result = []
    for month in range(min(mapping), max(mapping) + 1, step):
        year, index = divmod(month, 12)
        if month in mapping:
            result.append(list(mapping[month]))
        else:
            result.append([f'{year}-{index + 1:02d}-{calendar.monthrange(year, index + 1)[1]:02d}', None])
    return result


def issuer_metric(spec, financials, metric, fetched, old):
    tag, title = METRICS[metric]
    currency = spec['reporting_currency']
    unit, divisor = ('억 원', 100_000_000) if currency == 'KRW' else (f'백만 {currency}', 1_000_000)
    series = {}
    for period, step in [('quarterly', 3), ('annual', 12)]:
        prior = old.get('series', {}) if period == 'quarterly' else old.get('series_views', {}).get('annual', {}).get('series', {})
        points = {d: v for d, v in prior.get(title, []) if v is not None}
        points.update({date: round(value / divisor, 6) for date, value in financials.get(period + tag, [])})
        if not points:
            raise ValueError(f"{spec['symbol']} has no {period} {tag}")
        series[period] = {title: period_axis(points, step)}

    source_url = f"https://finance.yahoo.com/quote/{spec['symbol']}/financials/"
    chart_title = title + ' (표준화)' if metric == 'profit' else title
    doc = {
        'id': f"company_{spec['id']}_{metric}", 'name': f"{spec['name']} · {chart_title}",
        'unit': unit, 'frequency': 'quarterly', 'frequency_label': '분기 · 전사 실적',
        'updated': series['quarterly'][title][-1][0], 'fetched': fetched,
        'stale_days': 7, 'company_kpi': True, 'span_gaps': False, 'zero_baseline': True,
        'source': 'Yahoo Finance · 표준화 재무 항목', 'source_url': source_url,
        'methodology_url': spec['source_url'],
        'description': f"{spec['note']} {title}은 전사 실적이며 공시 통화 {currency} 기준입니다.",
        'series': series['quarterly'],
        'basis_details': [
            {'label': '수치 기준', 'value': f'Yahoo Finance의 {tag} 표준화 항목입니다. 자산 처분손익 등 일부 항목의 분류가 기업 원문과 다를 수 있습니다.'},
            {'label': '공표 범위', 'value': '공급처에서 확인한 분기와 연간 실적을 사용합니다. 관측 사이의 누락 기간은 빈칸을 표시합니다.'},
        ],
    }
    annual = series['annual'][title]
    return add_period_views(doc, {
        'series': series['annual'], 'updated': annual[-1][0],
        'period_labels': {date: 'FY' + date[:4] for date, _ in annual},
    })


def run():
    registry = load(REGISTRY, [])
    currencies = {spec['symbol']: spec['reporting_currency'] for spec in registry}

    def fundamentals(payload, symbol, asof, splits, review):
        result = yahoo_fundamentals(payload, symbol, asof, splits, review)
        data = statements(payload, symbol, asof, currencies[symbol])
        if not all(data.get(period + tag) for period in PERIODS for tag, _ in METRICS.values()):
            raise ValueError('Incomplete reported revenue or operating-income series')
        result['statements'] = data
        return result

    summaries = collect(
        registry_path=REGISTRY, out=OUT / 'valuation', cache=CACHE, fundamentals_parser=fundamentals,
        fundamental_types=FINANCIAL_TYPES, kind='shipping_valuation', methodology=METHODOLOGY,
        collect_time='08:30·18:40', index_id='shipping_valuation_index', index_filename='shipping_valuation_index.json',
    )
    for spec in summaries:
        snapshot = load(OUT / 'valuation' / f"{spec['id']}.json", {})
        financials = snapshot.get('fundamentals', {}).get('statements', {})
        for metric in METRICS:
            path = OUT / f"company_{spec['id']}_{metric}.json"
            old = load(path, {})
            fetched = spec.get('financial_fetched') or old.get('fetched')
            if not fetched:
                raise ValueError(f"{spec['symbol']} has no verified financial snapshot")
            save(path, issuer_metric(spec, financials, metric, fetched, old))
    return summaries


if __name__ == '__main__':
    run()
