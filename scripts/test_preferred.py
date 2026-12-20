import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fetch_preferred as fp

CHART = """<?xml version="1.0" encoding="EUC-KR"?><protocol><chartdata symbol="{code}" name="x" count="3" timeframe="day" precision="0" origintime="20140101">
<item data="20261216|0|0|0|100|0" /><item data="20261217|101|103|99|102|10" /><item data="20261218|102|104|100|104|12" /></chartdata></protocol>"""


class Response:
    def __init__(self, text):
        self.text = text


class PreferredTests(unittest.TestCase):
    def test_pairs_by_code_rule_and_same_market(self):
        stocks = {'005930': {'name': '삼성전자', 'market': 'KOSPI', 'cap_eok': 1}, '005935': {'name': '삼성전자우', 'market': 'KOSPI', 'cap_eok': 2},
                  '00499K': {'name': '롯데지주우', 'market': 'KOSPI', 'cap_eok': 3}, '004990': {'name': '롯데지주', 'market': 'KOSPI', 'cap_eok': 4},
                  '123455': {'name': '시장다름우', 'market': 'KOSDAQ', 'cap_eok': 5}, '123450': {'name': '시장다름', 'market': 'KOSPI', 'cap_eok': 6},
                  '777775': {'name': '본주없음우', 'market': 'KOSPI', 'cap_eok': 7}}
        with patch.object(fp, 'pairs_from', wraps=fp.pairs_from):
            with self.assertRaises(ValueError):  # fewer than 50 pairs means the listing was truncated
                fp.pairs_from(stocks)
        many = dict(stocks)
        for i in range(60):
            many[f'9{i:04d}0'] = {'name': f'C{i}', 'market': 'KOSPI', 'cap_eok': 1}
            many[f'9{i:04d}5'] = {'name': f'C{i}우', 'market': 'KOSPI', 'cap_eok': 1}
        pairs = {p['code']: p for p in fp.pairs_from(many)}
        self.assertEqual(pairs['005935']['common_code'], '005930')
        self.assertEqual(pairs['00499K']['common_code'], '004990')
        self.assertNotIn('123455', pairs)
        self.assertNotIn('777775', pairs)

    def test_closes_parse_identity_and_cutoff(self):
        with patch.object(fp, 'fetch', return_value=Response(CHART.format(code='005935'))):
            self.assertEqual(fp.closes('005935', 3, '2026-12-17'), {'2026-12-16': 100, '2026-12-17': 102})
            with self.assertRaises(ValueError):
                fp.closes('005930', 3, '2026-12-18')

    def test_gap_and_stats(self):
        rows = [['2026-01-02', 100, 80], ['2026-06-01', 100, 70], ['2026-12-18', 100, 75]]
        s = fp.stats(rows)
        self.assertEqual(s['gap'], 25.0)
        self.assertEqual((s['gap_1y_min'], s['gap_1y_max'], s['gap_1y_avg']), (20.0, 30.0, 25.0))
        self.assertEqual(s['gap_3y_pctile'], 67)
        self.assertEqual(fp.gap(['d', 100, 120]), -20.0)  # preferred above common

    def test_incremental_merge_and_full_refetch_on_adjustment(self):
        pair = {'code': '005935', 'name': '삼성전자우', 'common_code': '005930', 'common_name': '삼성전자'}
        with tempfile.TemporaryDirectory() as tmp, patch.object(fp, 'SERIES', Path(tmp)):
            fp.save_series({**pair, 'columns': ['date', 'common', 'preferred'],
                            'rows': [['2026-12-16', 100, 80], ['2026-12-17', 102, 81]]})
            calls = []

            def fake(code, count, limit):
                calls.append(count)
                base = {'2026-12-17': 102, '2026-12-18': 104} if code == '005930' else {'2026-12-17': 81, '2026-12-18': 82}
                return base
            with patch.object(fp, 'closes', side_effect=fake):
                doc = fp.update_pair(pair, '2026-12-18')
            self.assertEqual(calls, [fp.RECENT, fp.RECENT])
            self.assertEqual([r[0] for r in doc['rows']], ['2026-12-16', '2026-12-17', '2026-12-18'])
            self.assertEqual(json.loads((Path(tmp) / '005935.json').read_text(encoding='utf-8'))['rows'][-1], ['2026-12-18', 104, 82])

            calls.clear()

            def adjusted(code, count, limit):  # history rewritten (e.g. a split): overlap disagrees -> full refetch
                calls.append(count)
                return {'2026-12-17': 51, '2026-12-18': 52} if code == '005930' else {'2026-12-17': 40, '2026-12-18': 41}
            with patch.object(fp, 'closes', side_effect=adjusted):
                doc = fp.update_pair(pair, '2026-12-18')
            self.assertEqual(calls, [fp.RECENT, fp.RECENT, fp.FULL, fp.FULL])
            self.assertEqual(doc['rows'], [['2026-12-17', 51, 40], ['2026-12-18', 52, 41]])

    def test_published_snapshot_matches_series_files(self):
        doc = json.loads(fp.OUT.read_text(encoding='utf-8'))
        codes = [r['code'] for r in doc['rows']]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertGreaterEqual(len(codes), 50)
        self.assertIn('005935', codes)
        for row in doc['rows']:
            self.assertEqual(row['common_code'], row['code'][:5] + '0')
            series = json.loads((fp.SERIES / f"{row['code']}.json").read_text(encoding='utf-8'))
            self.assertEqual(series['common_code'], row['common_code'])
            last = series['rows'][-1]
            self.assertEqual([last[0], last[1], last[2]], [row['date'], row['common_close'], row['pref_close']])
            self.assertEqual(row['gap'], fp.gap(last))
            dates = [r[0] for r in series['rows']]
            self.assertEqual(dates, sorted(set(dates)))

    def test_catalog_and_app_wiring(self):
        catalog = json.loads((fp.ROOT / 'data/catalog.json').read_text(encoding='utf-8'))
        industry = next(i for i in catalog['industries'] if i['id'] == 'capital_market')
        section = next(s for s in industry['sections'] if s['tab'] == 'preferred')
        self.assertEqual((section['table_kind'], section['indicators']), ('preferred_gap', ['preferred']))
        app = (fp.ROOT / 'assets/app.js').read_text(encoding='utf-8')
        self.assertIn('"preferred_gap"', app)
        self.assertIn('import("./preferred.js")', app)
        renderer = (fp.ROOT / 'assets/preferred.js').read_text(encoding='utf-8')
        for key in ('common_cap_eok', 'pref_cap_eok', 'total_cap_eok', 'pref_share'):
            self.assertIn(key, renderer)  # 현재 시가총액 본주·우선주 비교
        # 검색으로 선택 칸이 바뀌면 차트도 그 종목으로 바뀌어야 한다(2026-12-21 두산퓨얼셀 검색 버그).
        self.assertIn('if (picker.value && picker.value !== selected) choose(picker.value);', renderer)
        index = (fp.ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertLess(index.index('assets/preferred.css'), index.index('assets/theme-mercury.css'))
        workflow = (fp.ROOT / '.github/workflows/update-capital-market.yml').read_text(encoding='utf-8')
        self.assertIn('scripts/fetch_preferred.py', workflow)
        self.assertIn('data/capital_market/preferred', workflow)


if __name__ == '__main__':
    unittest.main()
