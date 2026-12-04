import unittest

from fetch_circle_kpis import AMOUNTS, KPIS, LATEST_FINANCE, OUT, QUARTER_DOCS, fiscal_fourth_kpis, numeric_cells, validate_quarter
from fetch_cpu_companies import load


class CircleKpisTests(unittest.TestCase):
    def test_sec_signs_and_q4_rate_use_the_quarter_column(self):
        self.assertEqual(numeric_cells(["$", "( 96,435 )", "%", "3.8", "—"]), [-96435, 3.8, 0])
        html = """Key Operating Indicators Q4 2025 YoY Change FY 2025 YoY Change
                  ($ in billions unless noted otherwise) USDC in Circulation, end of period
                  $75.3 72% $75.3 72% USDC in Circulation, average of period $76.2 100% $64.9 95%
                  Reserve Return Rate 3.8% (68bps) 4.1% (90bps) USDC on Platform, end of period"""
        self.assertEqual(fiscal_fourth_kpis(html, 2025), {"usdc_avg": 76200, "reserve_rate": 3.8})

    def test_operating_bridge_counts_distribution_and_other_direct_costs_once(self):
        quarter = dict(reserve=657624, other_revenue=207264, total_revenue=864888, distribution=409169,
                       other_direct=2465, direct_costs=411634, opex=244920, operating=208334,
                       usdc_avg=73264, usdc_end=73879, on_platform=13868, reserve_rate=3.5)
        self.assertEqual(set(quarter), set(AMOUNTS) | set(KPIS))
        result = validate_quarter(quarter)
        self.assertEqual((result["rldc"], result["reserve_margin"], result["rldc_margin"]), (453254, 37.78, 52.41))
        with self.assertRaises(ValueError):
            validate_quarter(dict(quarter, operating=208000))

    def test_all_cards_are_published_under_circle_and_share_quarter_dates(self):
        catalog = load(OUT.parent / "catalog.json", {})
        bitcoin = next(item for item in catalog["industries"] if item["id"] == "bitcoin")
        section = {key for row in bitcoin["sections"] if row["tab"] == "platforms" for key in row["indicators"]}
        expected = {*QUARTER_DOCS, "circle_usdc_current", "circle_usdxx_yield"}
        self.assertTrue(expected <= section)
        documents = {key: load(OUT / f"{key}.json", {}) for key in expected}
        dates = sorted(documents[LATEST_FINANCE]["period_sources"])
        self.assertGreaterEqual(len(dates), 7)
        self.assertIn("2025-12-31", dates)
        for key in QUARTER_DOCS:
            self.assertTrue(all([day for day, _ in rows] == dates for rows in documents[key]["series"].values()))
            self.assertEqual(documents[key]["updated"], dates[-1])
        self.assertEqual(documents["circle_usdc_current"]["unit"], "십억 USDC")
        self.assertEqual(documents["circle_usdxx_yield"]["unit"], "%")


if __name__ == "__main__":
    unittest.main()
