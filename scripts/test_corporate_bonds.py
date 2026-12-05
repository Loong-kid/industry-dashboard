import json
import unittest

from fetch_corporate_bonds import OUT, parse_filing


class BondPricingTest(unittest.TestCase):
    def test_multi_tranche_alignment_and_currency(self):
        html = '''<p>Pricing Term Sheet</p><table>
        <tr><td>Trade Date</td><td>October 29, 2026</td></tr>
        <tr><td>Principal Amount</td><td><p>$2,000,000,000</p><p>C$3,000,000,000</p></td></tr>
        <tr><td>Maturity Date</td><td><p>November 3, 2028</p><p>November 3, 2029</p></td></tr>
        <tr><td>Coupon</td><td><p>4.850%</p><p>5.000%</p></td></tr>
        <tr><td>Benchmark Treasury</td><td><p>UST 4.75% due September 30, 2028</p><p>N/A</p></td></tr>
        <tr><td>Benchmark Treasury Price and Yield</td><td><p>100-7+ / 4.619%</p><p>4.686%</p></td></tr>
        <tr><td>Yield to Maturity</td><td><p>4.869%</p><p>5.036%</p></td></tr>
        <tr><td>Spread to Benchmark Treasury</td><td><p>+25 basis points</p><p>+35 basis points</p></td></tr>
        <tr><td>CUSIP / ISIN</td><td><p>594918 CZ5 / US594918CZ59</p><p>594918 DA9 / US594918DA99</p></td></tr>
        </table>'''
        rows = parse_filing(html, 'https://www.sec.gov/example', '2026-10-30', 'MSFT')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['cusip'], '594918CZ5')
        self.assertEqual(rows[0]['amount_usd'], 2_000_000_000)
        self.assertEqual(rows[0]['priced'], '2026-10-29')
        self.assertEqual(rows[0]['yield_pct'], 4.869)
        self.assertEqual(rows[0]['spread_bp'], 25)
        self.assertEqual(parse_filing(html.replace('+25 basis points', '+35 basis points'), 'doc', '2026-10-30', 'MSFT'), [])

    def test_published_records(self):
        issue = json.loads((OUT / 'corporate_issuance.json').read_text(encoding='utf-8'))
        self.assertEqual(set(issue['issuers']), {row['ticker'] for row in issue['issues']})
        self.assertEqual(len(issue['issues']), len({(r['ticker'], r['priced'], r['cusip']) for r in issue['issues']}))
        oracle = next(r for r in issue['issues'] if r['cusip'] == '68389XEJ0' and r['priced'] == '2026-11-02')
        self.assertEqual((oracle['yield_pct'], oracle['spread_bp']), (7.062, 240))
        market = json.loads((OUT / 'corporate_market.json').read_text(encoding='utf-8'))['series']
        self.assertGreater(len(market['us_hqm_10']), 400)
        self.assertGreater(len(market['us_gz']), 400)
        treasury = dict(market['kr_gov_3'])
        aaa = dict(market['kr_aa_3'])
        for date, bp in market['kr_aa_spread']:
            self.assertAlmostEqual(bp, 100 * (aaa[date] - treasury[date]), delta=.01)
