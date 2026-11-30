import copy
import datetime as dt
import unittest

from fetch_bitcoin import cleanspark_facts, crypto_closes


class BitcoinTests(unittest.TestCase):
    def test_coin_prices_use_utc_days_and_drop_open_candle(self):
        days = ['2026-11-28', '2026-11-29', '2026-11-30']
        stamp = lambda day: int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp())
        raw = {'chart': {'result': [dict(meta=dict(symbol='BTC-USD', instrumentType='CRYPTOCURRENCY',
                    currency='USD', dataGranularity='1d'), timestamp=[stamp(d) for d in days],
                    indicators=dict(quote=[dict(close=[15, 17, 19])]))]}}
        now = dt.datetime.fromisoformat('2026-11-30T00:01:00+09:00')
        self.assertEqual(crypto_closes(raw,'BTC-USD',now), [['2026-11-28',15]])
        now = dt.datetime.fromisoformat('2026-11-30T09:35:00+09:00')
        self.assertEqual(crypto_closes(raw,'BTC-USD',now), [['2026-11-28',15],['2026-11-29',17]])
        invalid = copy.deepcopy(raw)
        invalid['chart']['result'][0]['meta']['instrumentType'] = 'ETF'
        with self.assertRaises(ValueError):
            crypto_closes(invalid,'BTC-USD',now)

    def test_cleanspark_prefers_actual_total_over_mining_subtotal(self):
        report = b"""<html><body>
          <xbrli:context id="current"><xbrli:period><xbrli:startdate>2024-04-01</xbrli:startdate>
          <xbrli:enddate>2024-06-30</xbrli:enddate></xbrli:period></xbrli:context>
          <table>
            <tr><td>Bitcoin mining revenue, net</td><td><ix:nonfraction name="clsk:DigitalCurrencyMiningRevenues"
             contextref="current" scale="3">100,000</ix:nonfraction></td></tr>
            <tr><td>Total revenues, net</td><td><ix:nonfraction name="us-gaap:Revenues"
             contextref="current" scale="3">104,108</ix:nonfraction></td></tr>
            <tr><td>Operating income</td><td><ix:nonfraction name="us-gaap:OperatingIncomeLoss"
             contextref="current">777</ix:nonfraction></td></tr>
          </table></body></html>"""
        filing = dict(accession='test',form='10-Q',filed='2024-08-09',report_date='2024-06-30')
        facts = cleanspark_facts(report,filing)
        self.assertEqual((facts[0]['val'], facts[0]['source_tag']), (104108000,'us-gaap:Revenues'))
        mining_only = report.replace(b'Total revenues, net',b'Other data')
        self.assertEqual(cleanspark_facts(mining_only,filing)[0]['val'],100000000)


if __name__=='__main__':
    unittest.main()
