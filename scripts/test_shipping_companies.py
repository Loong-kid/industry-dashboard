"""Check shipping company coverage, units and source periods."""
import unittest

from fetch_shipping_companies import METRICS, OUT, REGISTRY, ROOT, load, period_axis, statements
from shipping_nav import at_date, validate_marks
from copy import deepcopy


class ShippingCompaniesTest(unittest.TestCase):
    def test_nav_manifest_and_published_summary(self):
        registry = load(REGISTRY, [])
        manifest = load(ROOT / 'manual/shipping-companies/nav.json', {})
        index = load(OUT / 'valuation/shipping_valuation_index.json', {})
        self.assertEqual(index['valuation_mode'], 'shipping_nav')
        self.assertEqual(set(manifest), {c['id'] for c in registry})
        self.assertEqual(sum(bool(c['observations']) for c in manifest.values()), 7)
        for spec, summary in zip(registry, index['companies']):
            doc = load(OUT / 'valuation' / (spec['id'] + '.json'), {})
            marks = validate_marks(manifest[spec['id']]['observations'], spec, doc['checked'])
            self.assertEqual(marks, doc['nav']['observations'])
            self.assertEqual(summary['nav_latest'], doc['nav_latest'])
            date, price = doc['prices'][-1]
            mark, reason = at_date(marks, date, doc.get('splits', []))
            self.assertEqual(doc['nav_latest']['reason'], reason)
            if mark:
                self.assertAlmostEqual(doc['nav_latest']['pnav'], price / mark['adjusted_value'], places=5)
            else:
                self.assertIsNone(doc['nav_latest']['pnav'])
        self.assertFalse(manifest['bwlpg']['observations'], 'Product Services NAV is not whole-company NAV')

    def test_nav_availability_expiry_split_and_invalid_source(self):
        spec = dict(id='a', currency='USD')
        raw = dict(date='2026-01-01', published='2026-01-05', value=20, currency='USD',
                   scope='common_equity_market_nav', basis='charter adjusted', source='IR', source_url='https://example.com')
        marks = validate_marks([raw], spec, '2026-01-05')
        self.assertIsNone(at_date(marks, '2026-01-05')[0])
        self.assertEqual(at_date(marks, '2026-01-06', [('2026-02-01', 2)])[0]['adjusted_value'], 10)
        self.assertIsNotNone(at_date(marks, '2026-06-30')[0])
        self.assertEqual(at_date(marks, '2026-07-01')[1], 'NAV 평가일 180일 경과')
        for key, value in [('currency', 'KRW'), ('scope', 'book_equity'), ('published', '2027-01-01'),
                           ('date', '2026-01-06'), ('value', float('nan')), ('value', True)]:
            row = deepcopy(raw); row[key] = value
            with self.assertRaises(ValueError):
                validate_marks([row], spec, '2026-12-02')
        for value in [0, -10]:
            row = deepcopy(raw); row['value'] = value
            self.assertEqual(at_date(validate_marks([row], spec, '2026-12-02'), '2026-01-06')[1], 'NAV 0 이하')

    def test_market_indicators_and_company_routes(self):
        catalog = load(ROOT / 'data/catalog.json', {})
        shipping = next(ind for ind in catalog['industries'] if ind['id'] == 'shipping')
        self.assertEqual([tab['id'] for tab in shipping['tabs']], ['market', 'tanker', 'container', 'dry-bulk', 'gas'])
        sections = shipping['sections']
        indicators = [id for part in sections if part['tab'] == 'market' for id in part['indicators']]
        self.assertEqual(indicators, [
            'kcci', 'scfi', 'ccfi', 'hrci', 'harpex', 'kdci', 'bdi', 'bulker_earnings',
            'bdti', 'bcti', 'tanker_earnings', 'gas_earnings', 'ti_vlcc_tce', 'ti_vlcc_routes',
            'ti_vlcc_count', 'ti_vlcc_fixtures', 'etf_bwet', 'etf_bdry', 'clarksea',
        ])
        registry = load(REGISTRY, [])
        for tab in shipping['tabs'][1:]:
            id = tab['id']
            summary, details = [part for part in sections if part['tab'] == id]
            expected = [spec['id'] for spec in registry if id in spec['tabs']]
            self.assertEqual(summary['valuation_companies'], expected)
            self.assertEqual([company['valuation_company'] for company in details['companies']], expected)
            for company in details['companies']:
                self.assertEqual(company['indicators'], [f"company_{company['id']}_{metric}" for metric in METRICS])

    def test_published_stock_prices_and_reported_financials(self):
        registry = load(REGISTRY, [])
        indexes = load(OUT / 'valuation/shipping_valuation_index.json', {})['companies']
        self.assertEqual([row['id'] for row in indexes], [spec['id'] for spec in registry])
        self.assertEqual(next(row['symbol'] for row in indexes if row['id'] == 'frontline'), 'FRO')
        for spec, row in zip(registry, indexes):
            id = spec['id']
            with self.subTest(company=id):
                quote = load(OUT / 'valuation' / f'{id}.json', {})
                self.assertEqual(quote['symbol'], spec['symbol'])
                self.assertEqual(quote['currency'], spec['currency'])
                prices = quote['prices']
                self.assertGreaterEqual(len(prices), 20)
                self.assertEqual(prices[-1], [row['price_date'], row['price']])
                self.assertGreaterEqual(prices[0][0], spec['price_since'])
                self.assertTrue(all(a[0] < b[0] for a, b in zip(prices, prices[1:])))
                for metric, (_, title) in METRICS.items():
                    doc = load(OUT / f'company_{id}_{metric}.json', {})
                    currency = spec['reporting_currency']
                    self.assertEqual(doc['unit'], '억 원' if currency == 'KRW' else f'백만 {currency}')
                    self.assertEqual(doc['methodology_url'], spec['source_url'])
                    for points in (doc['series'][title], doc['series_views']['annual']['series'][title]):
                        self.assertGreaterEqual(sum(v is not None for _, v in points), 2)
                        self.assertTrue(all(a[0] < b[0] for a, b in zip(points, points[1:])))
                        self.assertLessEqual(points[-1][0], doc['fetched'])

    def test_rejects_wrong_currency_future_and_nonmatching_fiscal_period(self):
        tag = 'quarterlyTotalRevenue'
        points = [
            {'asOfDate': date, 'currencyCode': currency, 'periodType': period, 'reportedValue': {'raw': amount}}
            for date, currency, period, amount in [
                ('2026-03-31', 'USD', '3M', 12), ('2026-06-30', 'EUR', '3M', 18),
                ('2026-09-30', 'USD', '12M', 22), ('2026-12-31', 'USD', '3M', 24),
            ]
        ]
        payload = {'timeseries': {'result': [{'meta': {'symbol': ['FRO'], 'type': [tag]}, tag: points}]}}
        self.assertEqual(statements(payload, 'FRO', '2026-12-02', 'USD'), {tag: [('2026-03-31', 12)]})
        with self.assertRaises(ValueError):
            statements(payload, 'DHT', '2026-12-02', 'USD')
        self.assertEqual(period_axis({'2026-03-31': 12, '2026-09-30': 9}, 3),
                         [['2026-03-31', 12], ['2026-06-30', None], ['2026-09-30', 9]])


if __name__ == '__main__':
    unittest.main()
