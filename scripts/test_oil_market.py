import datetime as dt
import json
import unittest

from fetch_oil_market import NY, OUT, ROOT, crack_card_metadata, crack_spreads, dubai_rows, futures_rows, price_spread, weekly_change

from oil_future_contracts import candidates, matching_contract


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

    def test_dubai_prices_keep_observation_dates_and_skip_unreliable_history(self):
        payload = {'list': [
            {'date': '20261202', 'dubai': 90},
            {'date': '20261130', 'dubai': 88.1},
            {'date': '20261128', 'dubai': 0},
            {'date': '20261127', 'dubai': 89},
            {'date': '20130102', 'dubai': 106.9},
            {'date': '20121231', 'dubai': 107.5},
        ]}
        self.assertEqual(dubai_rows(payload, '2026-12-01'), [
            ['2013-01-02', 106.9], ['2026-11-27', 89], ['2026-11-30', 88.1],
        ])

    def test_calculations_skip_gaps(self):
        self.assertEqual(price_spread(
            [['2026-11-23', 88], ['2026-11-24', 91.8]],
            [['2026-11-24', 82.24], ['2026-11-25', 83]]), [['2026-11-24', 9.56]])
        self.assertEqual(weekly_change(
            [['2026-11-06', 400], ['2026-11-13', 399.125], ['2026-11-27', 401]]),
            [['2026-11-13', -0.875]])

    def test_cracks_use_only_shared_observations_and_divide_by_crude_barrels(self):
        wti = [['2026-11-23', 80], ['2026-11-24', 82.24]]
        gasoline = [['2026-11-24', 101.178]]
        diesel = [['2026-11-23', 126], ['2026-11-24', 152.712]]
        jet = [['2026-11-24', 142.674]]
        result = crack_spreads(wti, gasoline, diesel, jet)
        self.assertEqual(result['gulf_321_crack'], [['2026-11-24', 36.12]])
        self.assertEqual(result['gulf_diesel_crack'], [['2026-11-23', 46], ['2026-11-24', 70.47]])
        self.assertEqual(result['gulf_jet_crack'], [['2026-11-24', 60.43]])

    def test_month_symbol_roll_and_no_ambiguous_match(self):
        codes = dict(candidates('BZ', dt.date(2026, 12, 1)))
        self.assertEqual(codes['BZZ26.NYM'], '2026-12')
        self.assertEqual(codes['BZF27.NYM'], '2027-01')
        self.assertEqual(codes['BZG27.NYM'], '2027-02')
        rows = [{'closing_prices': {'2026-11-30': 95.66}}, {'closing_prices': {'2026-11-30': 90.44}}]
        self.assertIs(matching_contract(rows, '2026-11-30', 95.66), rows[0])
        self.assertIsNone(matching_contract(rows, '2026-12-01', 95.66))
        self.assertIsNone(matching_contract(rows + rows[:1], '2026-11-30', 95.66))

    def test_published_charts_follow_catalog_and_source_units(self):
        catalog = json.loads((ROOT / 'data/catalog.json').read_text(encoding='utf-8'))
        oil = next(industry for industry in catalog['industries'] if industry['id'] == 'oil')
        market_sections = [section for section in oil['sections'] if section.get('data_industry') == 'oil-market']
        keys = {item if isinstance(item, str) else item['id']
                for section in market_sections for item in section['indicators']}
        status = json.loads((OUT / 'status.json').read_text(encoding='utf-8'))
        self.assertEqual(len(keys), 25)
        self.assertEqual(set(status['sources']), keys)
        docs = {}
        for key in keys - {'futures_contracts'}:
            doc = json.loads((OUT / f'{key}.json').read_text(encoding='utf-8'))
            docs[key] = doc
            self.assertEqual(doc['id'], key)
            self.assertTrue(doc['source_url'].startswith('https://'))
            self.assertTrue(doc['default_series'])
            for series in doc['series'].values():
                dates = [point[0] for point in series]
                self.assertEqual(dates, sorted(set(dates)))
                self.assertGreater(len(dates), 52)
        dubai = docs['dubai_spot']
        self.assertEqual(dubai['unit'], 'USD/배럴')
        self.assertEqual(dubai['frequency'], 'daily')
        self.assertEqual(dubai['series']['두바이유 현물'][0][0], '2013-01-02')
        self.assertEqual(docs['commercial_change']['chart_type'], 'bar')
        self.assertEqual(docs['commercial_crude']['unit'], '백만 배럴')
        self.assertEqual(docs['crude_production']['unit'], '백만 배럴/일')
        self.assertEqual(docs['refinery_utilization']['unit'], '%')
        self.assertEqual(dict(docs['wti_futures']['series']['CL=F'])['2020-04-20'], -37.63)
        self.assertEqual(docs['gulf_gasoline']['unit'], 'USD/배럴')
        self.assertEqual(docs['gulf_321_crack']['unit'], 'USD/배럴')
        for key in ('gulf_321_crack', 'gulf_gasoline_crack', 'gulf_diesel_crack', 'gulf_jet_crack'):
            for field, expected in crack_card_metadata(key).items():
                self.assertEqual(docs[key][field], expected, (key, field))

        chain = json.loads((OUT / 'futures_contracts.json').read_text(encoding='utf-8'))
        self.assertEqual(set(chain['groups']), {'CL', 'BZ'})
        for product, group in chain['groups'].items():
            contracts = [c for c in chain['contracts'] if c['ticker'].startswith(product)]
            self.assertGreaterEqual(len(contracts), 12)
            observation = group['observation']
            priced = [c for c in contracts if observation in c['closing_prices']]
            self.assertEqual(len(priced), group['priced_contracts'])
            self.assertGreaterEqual(len(priced), 6)
            if group['matched']:
                match = next(c for c in priced if c['ticker'] == group['matched'])
                continuous = docs['wti_futures' if product == 'CL' else 'brent_futures']
                price = dict(next(iter(continuous['series'].values())))[observation]
                self.assertEqual(match['closing_prices'][observation], price)
            for contract in contracts:
                self.assertRegex(contract['ticker'], fr'^{product}[FGHJKMNQUVXZ]\d{{2}}\.NYM$')
                dates = list(contract['closing_prices'])
                self.assertEqual(dates, sorted(dates))


if __name__ == '__main__':
    unittest.main()
