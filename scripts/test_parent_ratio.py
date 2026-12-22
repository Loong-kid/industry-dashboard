import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import fetch_parent_ratio as pr
import fetch_parent_stakes as ps


def investee(name, pct, shares, purpose='경영참여'):
    return {'name': name, 'pct': pct, 'shares': shares, 'purpose': purpose}


class ParentRatioTest(unittest.TestCase):
    def test_legal_and_listed_names_compare_equal(self):
        for legal, listed in (('에이치엘만도 주식회사', 'HL만도'), ('에스케이하이닉스㈜ ', 'SK하이닉스'), ('(주)LX세미콘', 'LX세미콘'),
                              ('포스코퓨처엠(주1)', 'POSCO퓨처엠'), ('케이티앤지', 'KT&G'), ('에이치엘디앤아이한라 주식회사 보통주', 'HL디앤아이한라')):
            self.assertEqual(ps.normalize(legal), ps.normalize(listed))
        self.assertNotEqual(ps.normalize('삼성전자서비스'), ps.normalize('삼성전자'))

    def test_preferred_stakes_are_told_apart(self):
        for name in ('삼성전자 우선주', '삼성전자(우)', '㈜두산 2우선주'):
            self.assertTrue(ps.is_preferred(name), name)
        self.assertNotEqual(ps.normalize('하이트진로(주)우'), ps.normalize('하이트진로'))
        for name in ('하이트진로(주)', '(주)대우', '연우', '미래에셋대우'):
            self.assertFalse(ps.is_preferred(name), name)

    def test_investee_rows_drop_totals_and_tiny_or_blank_stakes(self):
        rows = [{'inv_prm': n, 'trmend_blce_qota_rt': p, 'trmend_blce_qy': q, 'invstmnt_purps': '경영\n참가'} for n, p, q in (
            ('한국철강(주)', '60.34', '21,993,925'), ('합계', '-', '29,564,283'), ('(주)무학', '0.84', '350,000'),
            ('Nippon Carbon', '30.0', '1'), ('㈜온마인드', '-', '-'), ('비율없음(주)', '-', '1,000'))]
        got = ps.investees(rows)
        self.assertEqual([r['name'] for r in got], ['한국철강(주)', '비율없음(주)'])
        self.assertEqual((got[0]['pct'], got[0]['shares'], got[0]['purpose']), (60.34, 21993925, '경영참가'))

    def match(self, investees=(), holders=()):
        """모회사 000010 holds; each subsidiary has 1,000 shares."""
        stocks = {c: {'name': n, 'shares': s, 'cap': 1, 'market': 'KOSPI'} for c, n, s in (
            ('000010', '모회사', 100), ('000020', 'HL자회사', 1000), ('000030', '둘째', 1000))}
        names = {'000010': {'names': ['모회사']}, '000020': {'names': ['HL자회사', '에이치엘자회사(주)']}, '000030': {'names': ['둘째']}}
        raw = {'000010': {'asof': '2026-06-30', 'rcept_no': '1', 'investees': list(investees)},
               '999990': {'asof': '2026-06-30', 'rcept_no': '2', 'investees': [investee('둘째', 50.0, 500)]}}
        owned = {'000020': {'asof': '2026-09-30', 'rcept_no': '3', 'holders': list(holders)}}
        parents, doubts = ps.match(raw, owned, names, stocks)
        self.assertLessEqual(set(parents), {'000010'})
        return [(h['code'], h['pct'], h['asof']) for h in parents.get('000010', {'holdings': []})['holdings']], doubts

    def test_matching_uses_listed_common_stock_only(self):
        got, doubts = self.match([
            investee('에이치엘자회사 주식회사', 30.0, 300), investee('에이치엘자회사(주) 우선주', 5.0, 10),
            investee('둘째', None, 250), investee('모회사', 3.0, 3), investee('비상장(주)', 100.0, 10)])
        self.assertEqual(got, [('000020', 30.0, '2026-06-30'), ('000030', 25.0, '2026-06-30')])
        self.assertEqual(doubts, [])

    def test_private_namesake_is_left_out(self):
        got, doubts = self.match([investee('둘째', 75.0, 8), investee('HL자회사', 40.0, None)])
        self.assertEqual(got, [])
        self.assertEqual(len(doubts), 2)

    def test_subsidiary_disclosure_decides(self):
        holder = {'name': '(주)모회사', 'pct': 41.0, 'shares': 5}
        got, doubts = self.match([investee('HL자회사', 38.0, 2)], [holder])  # shares split since: counts disagree
        self.assertEqual((got, doubts), ([('000020', 41.0, '2026-09-30')], []))
        sold, _ = self.match([investee('HL자회사', 38.0, 380)], [{**holder, 'pct': 0.0, 'shares': 0}])
        self.assertEqual(sold, [])

    def test_repeated_holder_rows_count_once(self):
        row = lambda pct, shares: {'name': '모회사', 'pct': pct, 'shares': shares}
        for rows, pct in (([row(18.7, 187)] * 4, 18.7), ([row(31.7, 291), row(29.1, 291)], 29.1),
                          ([row(38.1, 1905), row(38.1, 381)], 38.1), ([row(30.0, 300), row(0.6, 6)], 30.6)):
            self.assertEqual(self.match(holders=rows)[0][0][1], pct)

    def test_impossible_investee_rows_are_left_out(self):
        self.assertEqual(self.match([investee('HL자회사', 60.0, 600)])[0], [])  # its own table names no such owner
        self.assertEqual(self.match([investee('HL자회사', 0.0, 500)])[0], [])  # a zero stake with a share count in another unit

    def test_holder_rows_keep_listed_companies_common_stock(self):
        rows = [{'nm': n, 'stock_knd': k, 'relate': rel, 'trmend_posesn_stock_co': q, 'trmend_posesn_stock_qota_rt': p} for n, k, rel, q, p in (
            ('(주)모회사', '보통주', '본인', '1,000', '41.85'), ('(주)모회사', '우선주', '본인', '10', '3.0'),
            ('홍길동', '보통주', '임원', '5', '2.0'), ('모회사', '의결권 있는 주식', '계열회사', '-', '-'),
            ('모회사', '의결권 없는 주식', '계열회사', '5', '1.0'), ('비상장', '보통주', '계열회사', '5', '9.0'))]
        got = ps.holders(rows, {'모회사'})
        self.assertEqual([(r['pct'], r['shares']) for r in got], [(41.85, 1000), (0.0, 0)])

    def test_ratios(self):
        holdings = [{'code': 'a', 'pct': 30.0}, {'code': 'b', 'pct': 50.0}, {'code': 'c', 'pct': 90.0}]
        self.assertEqual(pr.ratios(100, holdings, {'a': 600, 'b': 40}), (6.4, 2.0))  # c has no price that day
        self.assertIsNone(pr.ratios(100, holdings, {}))

    def test_backfill_keeps_week_ends_and_starts_when_a_subsidiary_lists(self):
        stocks = {'p': {'shares': 10}, 's': {'shares': 20}}
        prices = {'p': {'2026-12-10': 10, '2026-12-14': 10, '2026-12-15': 20, '2026-12-18': 10, '2026-12-21': 10},
                  's': {'2026-12-14': 10, '2026-12-18': 20, '2026-12-21': 30}}
        rows = pr.backfill('p', [{'code': 's', 'pct': 50.0}], stocks, prices.__getitem__, '2026-12-21')
        self.assertEqual(rows, [['2026-12-18', 4.0, 2.0]])

    def test_open_market_and_unfinished_day_are_refused(self):
        now = datetime(2026, 12, 22, 5, tzinfo=timezone.utc)  # 14:00 KST
        with self.assertRaises(ValueError):
            pr.trading_day({'x': {'status': 'OPEN', 'traded_at': '2026-12-22T14:00:00'}}, now)
        with self.assertRaises(ValueError):
            pr.trading_day({'x': {'status': 'CLOSE', 'traded_at': '2026-12-22T14:00:00'}}, now)
        self.assertEqual(pr.trading_day({'x': {'status': 'CLOSE', 'traded_at': '2026-12-21T20:00:00'}}, now), '2026-12-21')

    def test_key_never_reaches_an_error_message(self):
        with patch.dict('os.environ', {'DART_API_KEY': 'secret-key'}), patch.object(ps.time, 'sleep'), \
                patch.object(ps, 'streak', 0), \
                patch.object(ps.requests, 'get', side_effect=ps.requests.ConnectionError('url?crtfc_key=secret-key')):
            with self.assertRaises(RuntimeError) as caught:
                ps.dart('list.json')
        self.assertNotIn('secret-key', str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)

    def test_published_snapshot_is_consistent(self):
        doc = json.loads(pr.OUT.read_text(encoding='utf-8'))
        stakes = json.loads(ps.OUT.read_text(encoding='utf-8'))['rows']
        rows = {r['code']: r for r in doc['rows']}
        self.assertEqual(len(rows), len(doc['rows']))
        self.assertGreaterEqual(len(rows), 100)
        known = (('060980', '204320'), ('000140', '000080'), ('001630', '185750'), ('383800', '108670'),
                          ('007700', '383220'), ('001940', '104700'))  # HL·하이트진로·종근당·LX·F&F·KISCO 홀딩스
        kept = sum(sub in [s['code'] for s in rows.get(code, {'subs': []})['subs']] for code, sub in known)
        self.assertGreaterEqual(kept, 4)  # one group restructuring must not stop the daily collection
        for row in doc['rows']:
            self.assertTrue(row['subs'])
            self.assertTrue(all(s['pct'] >= doc['subsidiary_pct'] for s in row['subs']))
            self.assertTrue(all(s['pct'] < doc['subsidiary_pct'] for s in row['others']))
            self.assertGreaterEqual(row['simple'], row['weighted'])
            self.assertGreaterEqual(row['weighted_all'], row['weighted'])
            self.assertAlmostEqual(row['simple'], sum(s['cap_eok'] for s in row['subs']) / row['cap_eok'], delta=0.02 * row['simple'] + 0.01)
            series = json.loads((pr.SERIES / f"{row['code']}.json").read_text(encoding='utf-8'))
            self.assertEqual(series['rows'][-1], [doc['updated'], row['simple'], row['weighted']])
            dates = [r[0] for r in series['rows']]
            self.assertEqual(dates, sorted(set(dates)))
        self.assertTrue(set(rows) <= set(stakes))

    def test_wiring(self):
        read = lambda path: (pr.ROOT / path).read_text(encoding='utf-8')
        industry = next(i for i in json.loads(read('data/catalog.json'))['industries'] if i['id'] == 'capital_market')
        section = next(s for s in industry['sections'] if s['tab'] == 'parent_ratio')
        self.assertEqual((section['table_kind'], section['indicators']), ('parent_ratio', ['parent_ratio']))
        app = read('assets/app.js')
        self.assertIn('import("./parent-ratio.js")', app)
        self.assertIn('loadDoc(dataIndustry, "parent_ratio")', app)  # 지주사 탭의 비율 열
        self.assertIn('if (picker.value && picker.value !== selected) choose(picker.value);', read('assets/parent-ratio.js'))
        index = read('index.html')
        self.assertLess(index.index('assets/parent-ratio.css'), index.index('assets/theme-mercury.css'))
        workflow = read('.github/workflows/update-capital-market.yml')
        for part in ('fetch_parent_stakes.py', 'fetch_parent_ratio.py', 'data/capital_market/parent_ratio', 'secrets.DART_API_KEY'):
            self.assertIn(part, workflow)


if __name__ == '__main__':
    unittest.main()
