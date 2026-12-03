import datetime as dt
import json
import unittest

from fetch_bitcoin_treasury import (
    ROOT, SALVADOR_ID, STRATEGY_ID, daily_balances, sec_holdings, wallet_history,
)


class BitcoinTreasuryTests(unittest.TestCase):
    def test_filing_parses_company_balance_not_period_purchases(self):
        html = """
        <table><tbody>
          <tr><td>November 23, 2026 to November 29, 2026</td><td>As of November 29, 2026</td></tr>
          <tr><td>BTC Purchased (1)</td><td>Aggregate Purchase Price (2)</td>
              <td>Aggregate BTC Holdings</td><td>Average Purchase Price (2)</td></tr>
          <tr><td>1,195</td><td>$</td><td>71.5</td><td>852,500</td><td>$75,424</td></tr>
        </tbody></table>
        """
        self.assertEqual(sec_holdings(html, "2026-11-30", "sec"),
                         dict(date="2026-11-30", as_of="2026-11-29", btc=852500, url="sec"))
        with self.assertRaises(ValueError):
            sec_holdings(html, "2026-11-28", "sec")
        self.assertIsNone(sec_holdings("<p>ATM program</p>", "2026-11-30", "sec"))

    def test_balances_preserve_reported_decreases(self):
        result = daily_balances([("2026-08-03", 842138), ("2026-08-05", 840447)])
        self.assertEqual(result, [["2026-08-03", 842138], ["2026-08-04", 842138], ["2026-08-05", 840447]])

    def test_same_transaction_transfers_between_disclosed_addresses_cancel(self):
        day = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
        transfer = int((day + dt.timedelta(days=1)).timestamp())
        now = day + dt.timedelta(days=2)
        sync = int(now.timestamp() * 1000)
        wallet = {
            "a": {"address": "a", "lastSync": sync, "stats": {"funded_txo_sum": 200, "spent_txo_sum": 50, "tx_count": 2},
                  "transactions": [{"txid": "first", "value": 200, "height": 1, "time": int(day.timestamp())},
                                   {"txid": "move", "value": -50, "height": 2, "time": transfer}]},
            "b": {"address": "b", "lastSync": sync, "stats": {"funded_txo_sum": 50, "spent_txo_sum": 0, "tx_count": 1},
                  "transactions": [{"txid": "move", "value": 50, "height": 2, "time": transfer}]},
        }
        points, as_of, total = wallet_history(wallet, now)
        self.assertEqual((total, as_of), (200, now))
        self.assertEqual(points, [("2026-12-01", 0.000002), ("2026-12-02", 0.000002), ("2026-12-03", 0.000002)])
        wallet["b"]["transactions"].clear()
        with self.assertRaises(ValueError):
            wallet_history(wallet, now)

    def test_published_cards_and_basis_match_their_latest_points(self):
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        bitcoin = next(item for item in catalog["industries"] if item["id"] == "bitcoin")
        for key, tab in [(STRATEGY_ID, "treasury"), (SALVADOR_ID, "sovereign")]:
            self.assertTrue(any(s["tab"] == tab and key in s["indicators"] for s in bitcoin["sections"]))
        company, country = [
            json.loads((ROOT / f"data/bitcoin/{key}.json").read_text(encoding="utf-8"))
            for key in [STRATEGY_ID, SALVADOR_ID]
        ]
        company_series = next(iter(company["series"].values()))
        country_series = next(iter(country["series"].values()))
        self.assertEqual(company_series[0], ["2020-08-11", 21454])
        self.assertEqual(company_series[-1], [company["updated"], company["latest_btc"]])
        self.assertEqual(country_series[-1], [country["updated"], country["balance_sats"] / 10**8])
        self.assertEqual(country["address_count"], len(set(country["addresses"])))


if __name__ == "__main__":
    unittest.main()
