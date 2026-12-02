"""Verify the shipbuilding PBR-only placement and band calculations."""
import unittest

from fetch_shipbuilding_pbr import COMPANIES, build_band
from fetch_shipbuilding_prices import META, OUT, ROOT, load


class ShipbuildingPbrTests(unittest.TestCase):
    def test_each_band_uses_book_value_for_that_trading_day(self):
        spec = dict(name='Sample', symbol='0000.T', currency='JPY', market='jp', source_url='https://example.com')
        prices = {'series': {'종가': [['2024-01-02', 120], ['2024-04-01', 150], ['2024-07-01', 200]]}}
        book = [
            ['2023-12-31', 60, 'JPY', 'annual'],
            ['2024-03-31', 75, 'JPY', 'quarter'],
            ['2024-06-30', -20, 'JPY', 'quarter'],
        ]
        doc = build_band('sample', spec, prices, book, '2024-07-02')
        self.assertEqual(doc['band_multiples'], [1, 1.5, 2, 2.5, 3])
        self.assertEqual(doc['series']['2.00배'], [['2024-01-02', 120], ['2024-04-01', 150], ['2024-07-01', None]])
        self.assertIsNone(doc['latest_pbr'])

    def test_publication_has_one_pbr_band_for_each_requested_listing(self):
        catalog = load(ROOT / 'data/catalog.json', {})
        shipping = next(ind for ind in catalog['industries'] if ind['id'] == 'shipbuilding')
        sections = [
            (s['tab'], indicator) for s in shipping['sections']
            for indicator in s['indicators'] if indicator.startswith(('pbr_band_', 'per_band_'))
        ]
        registry = load(META, {})['companies']
        self.assertEqual(sections, [
            (registry[key]['tabs'][0], f'pbr_band_{key}') for key in COMPANIES
        ])
        for key in COMPANIES:
            with self.subTest(company=key):
                spec = registry[key]
                doc = load(OUT / f'pbr_band_{key}.json', {})
                self.assertEqual(doc['ticker'], spec['symbol'])
                self.assertEqual(doc['unit'], spec['currency'])
                self.assertEqual(doc['series']['종가'][-1][0], doc['updated'])
                self.assertGreaterEqual(len(doc['bps_history']), 4)
                self.assertEqual(len(doc['band_multiples']), 5)
                self.assertEqual(len(doc['series']), 6)
                self.assertGreater(len(doc['series']['종가']), 180 if key=='china_cssc' else 250)
                self.assertEqual(doc['default_series'], list(doc['series']))
                day, close = doc['series']['종가'][-1]
                if doc['latest_pbr'] is not None:
                    period, raw_book, reported_currency, _ = next(r for r in reversed(doc['bps_history']) if r[0] <= day)
                    book = doc['latest_bps']
                    if reported_currency == doc['unit']:
                        self.assertAlmostEqual(book, raw_book, places=6)
                    if spec.get('pbr_since'):
                        self.assertGreaterEqual(doc['bps_history'][0][0], spec['pbr_since'])
                    self.assertEqual(doc['latest_bps_date'], period)
                    self.assertAlmostEqual(doc['latest_pbr'], close / book, places=3)
                    for multiple in doc['band_multiples']:
                        self.assertEqual(doc['series'][f'{multiple:.2f}배'][-1], [day, round(book * multiple, 4)])

    def test_foreign_price_uses_book_value_in_trade_currency(self):
        spec = dict(name='Sample', symbol='0000.HK', currency='HKD', market='hk', source_url='https://example.com')
        prices = {'series': {'종가': [['2024-01-02', 150], ['2024-01-15', 150]]}}
        book = [['2023-12-31', 60, 'CNY', 'annual']]
        fx = {'CNYHKD': [['2024-01-01', 1.25], ['2024-01-03', 1.5]]}
        doc = build_band('sample', spec, prices, book, '2024-01-16', fx)
        self.assertEqual(doc['band_multiples'], [1, 1.5, 2, 2.5, 3])
        self.assertEqual(doc['series']['2.00배'], [['2024-01-02', 150], ['2024-01-15', None]])


if __name__ == '__main__':
    unittest.main()
