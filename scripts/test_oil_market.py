import datetime as dt
import json
import unittest

from fetch_oil_market import NY, OUT, ROOT, futures_rows, price_spread, weekly_change


class OilMarketTests(unittest.TestCase):
    def test_futures_keep_negative_closes_and_exclude_unfinished_session(self):
        prior_day = dt.datetime(2020, 4, 20, 9, tzinfo=NY)
        session = dt.datetime(2020, 4, 21, 17, tzinfo=NY)
        meta = dict(symbol='CL=F', currency='USD', instrumentType='FUTURE',
                    dataGranularity='1d', exchangeName='NYM', exchangeTimezoneName='America/New_York',
                    currentTradingPeriod={'regular': {'end': session.timestamp()}})
        payload = {'chart': {'result': [{
            'meta': meta,
            'timestamp': [prior_day.timestamp(), session.replace(hour=9).timestamp()],
            'indicators': {'quote': [{'close': [-37.63, 10.01]}]},
        }]}}
        before_close = session - dt.timedelta(seconds=1)
        self.assertEqual(futures_rows(payload, 'CL=F', before_close), [['2020-04-20', -37.63]])
        self.assertEqual(futures_rows(payload, 'CL=F', session)[-1], ['2020-04-21', 10.01])
        meta['exchangeName'] = 'ICE'
        with self.assertRaises(ValueError):
            futures_rows(payload, 'CL=F', session)

    def test_calculations_skip_gaps(self):
        self.assertEqual(price_spread(
            [['2026-11-23', 88], ['2026-11-24', 91.8]],
            [['2026-11-24', 82.24], ['2026-11-25', 83]]), [['2026-11-24', 9.56]])
        self.assertEqual(weekly_change(
            [['2026-11-06', 400], ['2026-11-13', 399.125], ['2026-11-27', 401]]),
            [['2026-11-13', -0.875]])

    def test_published_charts_follow_catalog_and_source_units(self):
        catalog = json.loads((ROOT / 'data/catalog.json').read_text(encoding='utf-8'))
        oil = next(industry for industry in catalog['industries'] if industry['id'] == 'oil')
        market_sections = [section for section in oil['sections'] if section.get('data_industry') == 'oil-market']
        keys = {item if isinstance(item, str) else item['id']
                for section in market_sections for item in section['indicators']}
        status = json.loads((OUT / 'status.json').read_text(encoding='utf-8'))
        self.assertEqual(len(keys), 15)
        self.assertEqual(set(status['sources']), keys)
        docs = {}
        for key in keys:
            doc = json.loads((OUT / f'{key}.json').read_text(encoding='utf-8'))
            docs[key] = doc
            self.assertEqual(doc['id'], key)
            self.assertTrue(doc['source_url'].startswith('https://'))
            self.assertTrue(doc['default_series'])
            for series in doc['series'].values():
                dates = [point[0] for point in series]
                self.assertEqual(dates, sorted(set(dates)))
                self.assertGreater(len(dates), 52)
        self.assertEqual(docs['commercial_change']['chart_type'], 'bar')
        self.assertEqual(docs['commercial_crude']['unit'], '백만 배럴')
        self.assertEqual(docs['crude_production']['unit'], '백만 배럴/일')
        self.assertEqual(docs['refinery_utilization']['unit'], '%')
        self.assertEqual(dict(docs['wti_futures']['series']['CL=F'])['2020-04-20'], -37.63)


if __name__ == '__main__':
    unittest.main()
