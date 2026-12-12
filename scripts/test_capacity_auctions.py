import json
import unittest
from pathlib import Path

from fetch_capacity_auctions import seasonal_miso


class TestCapacityAuctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "data/power/capacity_auctions.json"
        cls.markets = json.loads(path.read_text(encoding="utf-8"))["markets"]

    def test_pjm_published_prices_and_future_auction_are_distinct(self):
        events = {row["id"]: row for row in self.markets["PJM"]}
        self.assertEqual(events["2007-BRA"]["prices"]["RTO"], 40.8)
        self.assertEqual(events["2025-BRA"]["prices"]["DOM"], 444.26)
        self.assertEqual(events["2026-3IA"]["prices"]["RTO"], 164.70)
        row = events["2028-BRA"]
        self.assertEqual((row["prices"]["RTO"], row["scenario"], row["shortfall"]), (325, 554.72, 6831.3))
        self.assertNotEqual(row["close"], row["published"])
        for event in events.values():
            if event["status"] == "scheduled":
                self.assertFalse(event["prices"])
                self.assertNotIn("published", event)

    def test_market_histories(self):
        nyiso = self.markets["NYISO"]
        self.assertGreaterEqual(len(nyiso), 156)
        dec = next(row for row in nyiso if row["delivery"] == "2026-12")
        self.assertEqual(dec["published"], "2026-11-25")
        self.assertEqual(dec["prices"]["NYC"], 11.52)
        miso = next(row for row in self.markets["MISO"] if row["id"] == "2026-Summer")
        self.assertEqual((miso["prices"]["Z4"], miso["prices"]["Z9"]), (424.30, 412.10))
        ne = next(row for row in self.markets["ISO-NE"] if row["id"] == "2027-FCA")
        self.assertEqual(ne["prices"]["ROP"], 3.58)

    def test_season_crosses_calendar_year(self):
        row = seasonal_miso(2023, "Winter", "2023-05-19", "https://example.com", {})
        self.assertEqual((row["start"], row["end"]), ("2023-12-01", "2024-02-29"))


if __name__ == "__main__":
    unittest.main()
