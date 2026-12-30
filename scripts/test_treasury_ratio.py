import json
import unittest
from types import SimpleNamespace

from fetch_treasury_ratio import (OUT, direct_buys, latest, parse_change,
                                  reconcile, share_rows, validate)


class TreasuryTest(unittest.TestCase):
    def test_null_dash_conservation_and_paid_in_total(self):
        records = [['', '001720', '', '', '2026-09-30', '보통주'] + [None]*7 + tail for tail in (
            [100, '-', 100], [100, '-', '-'], [100, 3, 98], [100, 3, 97])]
        sheet = SimpleNamespace(nrows=7, ncols=16, row_values=lambda i: records[i-3],
                                cell_value=lambda i, j: 'Ⅴ. 자기주식수')
        self.assertEqual([x[-1] for x in share_rows(sheet)], [0, 3])

    def test_separate_issues_and_latest_nonempty(self):
        stocks = {'000010': {'name': 'A', 'shares': 100}, '000015': {'name': 'A우', 'shares': 20},
                  '000017': {'name': 'A2우', 'shares': 10}}
        def row(day, common, issued, held):
            return ('000010', day, common, '보통주' if common else '우선주', issued, held)
        a = row('2026-06-30', True, 100, 7)
        b = row('2026-09-30', True, 100, 6)
        pooled = row('2026-09-30', False, 30, 2)
        result = latest(stocks, [pooled, b, a], '2026-12-30')
        self.assertEqual(list(result), ['000010'])
        self.assertEqual(result['000010']['held'], 6)
        self.assertEqual(latest(stocks, [a, b], '2026-07-01')['000010']['held'], 7)
        self.assertEqual(latest(stocks, [row('2026-09-30', False, 30, 0)], '2026-12-30')
                         ['000017']['held'], 0)

    def test_kind_kospi(self):
        html = """변경상장(주식소각) ▶ 기명식 보통주 1,000주 → 900주 ▶ 변경주식수 : -100주
        ▶ 기명식 1우선주 80주 → 70주 ▶ 변경주식수 : -10주
        발행일(소각일): 2026년10월13일 변경상장일: 2026년10월21일
        ▶ 보통주 표준코드 : KR123 (단축코드:A003570) ▶ 1우선주 표준코드 : KR124 (단축코드:A003575)"""
        change = parse_change(html, '003570')
        self.assertEqual(change, dict(after=900, shares=100, listed='2026-10-21', retired='2026-10-13'))
        self.assertEqual(parse_change(html, '003575')['shares'], 10)
        self.assertIsNone(parse_change(html, '003580'))
        self.assertIsNone(parse_change(html.replace('-100주', '-99주'), '003570'))
        self.assertIsNone(parse_change(html.replace('주식소각', '액면병합'), '003570'))

    def test_kind_kosdaq(self):
        html = '<table>' + ''.join('<tr><td>' + '</td><td>'.join(row) + '</td></tr>' for row in [
            ['보통주', 'A115310', '-1,132,868'], ['보통주', '12,565,815', '2026-01-01'],
            ['5.상장일', '2026-12-18'], ['보통주', '주식소각', '-', '-1,132,868', '-', "('26.11.30)"]]) + '</table>'
        self.assertEqual(parse_change(html, '115310'), dict(shares=1132868, after=12565815,
                         retired='2026-11-30', listed='2026-12-18'))

    def test_reconcile_only_confirmed_events_once(self):
        report = dict(issued=1000, held=200, asof='2026-09-30')
        change = dict(retired='2026-10-13', listed='2026-10-21', shares=100, after=900, receipt='1')
        prior = dict(change, retired='2026-09-30', after=1000, receipt='0')
        second = dict(change, listed='2026-11-02', after=800, receipt='2')
        changes = [prior, change, change, second]
        self.assertEqual(reconcile(report, 900, '2026-10-22', changes, [dict(shares=40)]),
                         dict(applied=['1'], bought=40, cancelled=100))
        self.assertEqual(reconcile(report, 800, '2026-11-10', changes, [])['cancelled'], 200)
        self.assertEqual(reconcile(report, 1000, '2026-10-01', changes, []), {})
        self.assertTrue(reconcile(report, 757, '2026-11-10', changes, [])['check'])
        self.assertTrue(reconcile(dict(report, held=10), 900, '2026-10-22', changes, [])['check'])

    def test_direct_fills_not_plans_or_overlaps(self):
        fill = dict(id='1', start_date='2026-10-01', issuer_id='00001', corp_name='A',
                    method='direct', planned_shares=500, executed_shares=100)
        rows = [fill, fill, dict(fill, id='2', corp_name='A우'), dict(fill, id='3', method='trust'),
                dict(fill, id='4', start_date='2026-09-30'), dict(fill, id='5', issuer_id='00002')]
        self.assertEqual([b['shares'] for b in direct_buys('000010', 'A', '2026-09-30', rows)], [100])

    def test_snapshot(self):
        doc = json.loads(OUT.read_bytes())
        validate(doc)
        self.assertTrue(any(r.get('held') == 0 for r in doc['rows']))
        for r in doc['rows']:
            if r.get('cancelled'):
                self.assertEqual(r['cancelled'], sum(c['shares'] for c in r['changes'] if c['receipt'] in r['applied']))
            if r.get('check'):
                self.assertFalse(r.get('applied') or r.get('bought'))
