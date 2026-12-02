import json
import unittest
from pathlib import Path

from fetch_buybacks import attach_plan, date_in, parse_declarations, parse_plan, progress


class BuybacksTests(unittest.TestCase):
    def test_official_period_date_formats(self):
        for text in ['시작일2026년 11월 04일', '시작일2026.11.04', '2026-11-04', '2026/11/04']:
            self.assertEqual(date_in(text), '2026-11-04')
        self.assertIsNone(date_in('-'))

    def test_revised_body_and_notes_do_not_override_target(self):
        html = '''<p>정정 전 취득예정금액 999</p><table><tr><td>
        1. 취득예정주식(주) 보통주식 100 기타주식 -
        2. 취득예정금액(원) 보통주식 2,000 기타주식 -
        3. 취득예상기간 시작일 2026년 10월 29일 종료일 2027년 01월 28일
        4. 보유예상기간 시작일 - 종료일 -
        5. 취득목적 주주가치 제고 6. 취득방법 장내매수 7. 위탁투자중개업자 회사
        11. 기타사항 상기 '1. 취득예정주식(주)'은 가격에 따라 변동됩니다.
        상기 '2. 취득예정금액(원)'을 기준으로 산정했습니다.
        </td></tr></table>'''
        p = parse_plan(html)
        self.assertEqual(p['planned_amount_krw'], 2000)
        self.assertEqual(p['planned_shares'], 100)
        self.assertEqual(p['start_date'], '2026-10-29')

    def test_matching_requires_company_period_and_shares(self):
        row = dict(issuer_id='00123', start_date='2026-10-29', end_date='2027-01-28', planned_shares=100)
        plan = dict(**row, document_id='x', receipt='r', planned_amount_krw=2000, purpose='a', acquisition_method='b', url='u', document_url='d', content_sha256='h')
        self.assertEqual(attach_plan(row, [plan])['planned_amount_krw'], 2000)
        for key, val in [('issuer_id', 'other'), ('start_date', '2026-10-30'), ('planned_shares', 101)]:
            bad = dict(plan, **{key: val})
            self.assertIsNone(attach_plan(row, [bad])['planned_amount_krw'])
        self.assertEqual(attach_plan(row, [plan, dict(plan, document_id='another')])['plan_status'], 'ambiguous')
        self.assertEqual(attach_plan(row, [plan, plan])['planned_amount_krw'], 2000)

    def test_missing_is_not_zero_and_over_target_kept(self):
        row = dict(planned_amount_krw=None, executed_amount_krw=0, planned_shares=100, executed_shares=110)
        self.assertIsNone(progress(row))
        self.assertAlmostEqual(progress(row, 'shares'), 110)
        self.assertEqual(progress(dict(row, planned_amount_krw=100)), 0)

    def test_orders_or_trust_cannot_pass_as_actual_direct(self):
        def html(kind):
            return f'''<table><tbody><tr><td>2026-12-01</td><td><img alt="코스닥"><a onclick="companysummary_open('00123')">회사</a></td><td>{kind}</td><td>2026-12-02 ~ 2027-03-01</td><td>100</td><td>50</td><td>50 %</td><td>2,000</td></tr></tbody></table>'''
        self.assertEqual(parse_declarations(html('직접 / 취득'))[0]['executed_amount_krw'], 2000)
        with self.assertRaises(ValueError): parse_declarations(html('신탁 / 취득'))
        with self.assertRaises(ValueError): parse_declarations(html('직접 / 처분'))
        with self.assertRaises(ValueError): parse_declarations('<tbody><tr><td>신청수량</td><td>100</td></tr></tbody>')

    def test_published_data_consistency(self):
        path = Path(__file__).resolve().parents[1] / 'data/buybacks/tracker.json'
        if not path.exists(): self.skipTest('No published snapshot yet')
        doc = json.loads(path.read_text(encoding='utf-8')); rows = doc['rows']
        self.assertEqual(len(rows), doc['coverage']['declarations'])
        self.assertEqual(len(rows), len({r['id'] for r in rows}))
        for row in rows:
            self.assertEqual(row['method'], 'direct')
            self.assertEqual(row['amount_progress_pct'], progress(row))
            if row['planned_amount_krw'] is not None:
                self.assertEqual(row['plan_status'], 'matched')
                self.assertRegex(row['document_url'], r'^https://kind\.krx\.co\.kr/(external/|common/disclsviewer.do\?method=searchDocInfoForPrint&docNo=\d{14}$)')


if __name__ == '__main__': unittest.main()
