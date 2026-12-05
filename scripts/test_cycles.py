import json
import unittest
from datetime import date

from fetch_cycles import OUT, business_history, credit_history, federal_election, month_shift, rates_history


class CyclesTest(unittest.TestCase):
    def test_credit_baseline_uses_only_previous_months(self):
        month = date(2020, 1, 1)
        points = {month_shift(month, -i): 60 for i in range(1, 61)}
        points.update({month: 120, month_shift(month, 1): 1000})
        observed = credit_history(points, {}, month)[-1]
        self.assertEqual(observed, ['2020-01-01', 120, 60, 'wide_widen', 100, None])
        del points[month_shift(month, -3)]
        self.assertEqual(credit_history(points, {}, month)[-1][2:5], [None, None, None])

    def test_growth_level_and_direction(self):
        jan = date(2020, 1, 1)
        data = {jan: 101, month_shift(jan, 3): 102, month_shift(jan, 6): 100.5,
                month_shift(jan, 9): 97, month_shift(jan, 12): 98}
        self.assertEqual([r[3] for r in business_history(data, 100)], [None, 'expansion', 'slowdown', 'contraction', 'recovery'])

    def test_rate_change_leaves_rolling_window(self):
        rows = [(date(year, 1, 1), 2.0) for year in range(1980, 2000)]
        rows.append((date(2000, 2, 1), 2.5))
        actual = {r[0]: (r[2], r[3]) for r in rates_history(rows, date(2000, 6, 1))}
        self.assertEqual(actual['2000-02-01'], (50, 'hike'))
        self.assertEqual(actual['2000-05-01'], (0, 'hold'))

    def test_published_official_dates_and_monthly_coverage(self):
        data = json.loads(OUT.read_text(encoding='utf-8'))
        self.assertEqual(federal_election(2024).isoformat(), '2024-11-05')
        self.assertIn(['2020-02-01', '2020-04-01'], data['us']['recessions'])
        self.assertIn(['2017-09-01', '2020-05-01'], data['kr']['recessions'])
        self.assertEqual(data['kr']['elections'][-1][0], '2025-06-03')
        for country in ('kr', 'us'):
            self.assertGreater(len(data[country]['business']), 300)
            self.assertGreater(sum(row[3] is not None for row in data[country]['credit']), 200)
