import copy
import json
import unittest

from build_game_market_annual import MANUAL, OUT, ROOT, validate


class AnnualGameMarketTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(MANUAL.read_text(encoding='utf8'))

    def test_reviewed_sources_and_published_periods(self):
        validate(self.doc)
        self.assertEqual(json.loads(OUT.read_text(encoding='utf8')), self.doc)
        self.assertEqual([r['year'] for r in self.doc['rows']], list(range(2021, 2027)))
        actual, forecast = self.doc['rows'][-2:]
        self.assertEqual((actual['status'], actual['total']), ('estimate', 201.6))
        self.assertEqual((forecast['status'], forecast['total']), ('forecast', 213.9))
        self.assertEqual(forecast['reported_yoy'], 6.1)
        self.assertNotAlmostEqual(actual['reported_yoy'], (201.6 / self.doc['rows'][-3]['total'] - 1) * 100, places=1)
        self.assertEqual(self.doc['sources']['newzoo_202510']['published'], '2025-10')
        old = json.loads((ROOT / 'manual/games/market.json').read_text(encoding='utf8'))
        for existing, annual in zip(old['history']['points'], self.doc['rows']):
            for key, value in existing.items():
                self.assertEqual(annual[key], value)
        self.assertEqual(next(r['total'] for r in self.doc['archive'] if r['year'] == 2025), 188.8)

    def test_invalid_dates_amounts_status_and_source_are_rejected(self):
        for key, value in [('total', float('nan')), ('mobile', -1), ('total', True),
                           ('source_id', 'missing'), ('status', 'actual'), ('year', 2026)]:
            doc = copy.deepcopy(self.doc); doc['rows'][0][key] = value
            with self.assertRaises((ValueError, KeyError)):
                validate(doc)
        doc = copy.deepcopy(self.doc); doc['sources']['newzoo_2026']['updated'] = '2099-01-01'
        with self.assertRaises(ValueError):
            validate(doc)
        doc = copy.deepcopy(self.doc); doc['rows'][-1]['status'] = 'estimate'
        with self.assertRaises(ValueError):
            validate(doc)
        doc = copy.deepcopy(self.doc); doc['rows'][-1]['mobile'] += 1
        with self.assertRaises(ValueError):
            validate(doc)


if __name__ == '__main__':
    unittest.main()
