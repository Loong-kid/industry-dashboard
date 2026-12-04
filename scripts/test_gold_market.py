import unittest

from fetch_gold_market import latest_wgc_url, parse_dollar, parse_real_yields, parse_wgc, read


class GoldMarketTest(unittest.TestCase):
    def test_prefers_latest_quarterly_report(self):
        path = "/goldhub/research/gold-demand-trends"
        html = f'<a href="{path}">All reports</a><a href="{path}/gold-demand-trends-q3-2026">Latest</a>'
        self.assertTrue(latest_wgc_url(html).endswith("gold-demand-trends-q3-2026"))

    def test_wgc_ignores_annual_and_yoy_columns_and_preserves_outflows(self):
        rows = [
            ("Mine Production", "1,100.0", "1,070.9"),
            ("Recycled Gold", "350.0", "314.5"),
            ("Central Banks & Other inst.", "295.0", "321.2"),
            ("ETFs & Similar Products", "−47.3", "211.2"),
            ("Total Bar & Coin Demand", "308.6", "267.8"),
            ("Jewellery Fabrication", "311.0", "340.1"),
            ("Technology", "80.9", "84.8"),
        ]
        header = "<tr><th>Tonnes</th><th>2025</th><th>Q2’26</th><th>Q3'26</th><th>y/y</th></tr>"
        body = "".join(f"<tr><td>{label}</td><td>999</td><td>{q2}</td><td>{q3}</td><td>10</td></tr>"
                       for label, q2, q3 in rows)
        parsed = parse_wgc(f"<table>{header}{body}</table>")
        self.assertEqual(parsed["etf"], {"2026-06-30": -47.3, "2026-09-30": 211.2})
        self.assertEqual(parsed["mine"]["2026-09-30"], 1070.9)

    def test_real_yields_use_real_ten_year_field(self):
        xml = """<feed xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices"
                    xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">
                  <m:properties><d:NEW_DATE>2026-12-03T00:00:00</d:NEW_DATE>
                    <d:TC_10YEAR>1.90</d:TC_10YEAR><d:TC_5YEAR>1.42</d:TC_5YEAR></m:properties>
                  <m:properties><d:NEW_DATE>2026-12-04T00:00:00</d:NEW_DATE><d:TC_10YEAR /></m:properties>
                </feed>"""
        self.assertEqual(parse_real_yields(xml), {"2026-12-03": 1.9})

    def test_dollar_skips_nd_and_future_dates(self):
        html = """<table><tr><th scope="row">26-NOV-26</th><td>ND</td></tr>
                  <tr><th scope="row">27-NOV-26</th><td>123.9881</td></tr>
                  <tr><th scope="row">30-NOV-26</th><td>124.2</td></tr></table>"""
        self.assertEqual(parse_dollar(html, "2026-11-29"), [("2026-11-27", 123.9881)])

    def test_public_snapshots_match_filings_and_quote_symbols(self):
        companies = read("gold_miners")["companies"]
        self.assertEqual({c["ticker"] for c in companies}, {"NEM", "AEM", "B", "AU", "GFI", "KGC"})
        for company in companies:
            ticker = company["ticker"]
            self.assertTrue(0.85 <= company["gold_revenue_usd_m"] / company["total_revenue_usd_m"] <= 1)
            self.assertTrue(all(url.startswith("https://") for _, url in company["sources"]))
            self.assertIn(f"/{ticker}/history", read(f"gold_quote_{ticker.lower()}")["source_url"])
        investment = read("gold_investment_demand")["series"]
        self.assertGreaterEqual(len(investment["중앙은행·공적기관 순매입"]), 17)
        self.assertIn("2026-09-30", dict(investment["글로벌 금 ETF 순유입"]))


if __name__ == "__main__":
    unittest.main()
