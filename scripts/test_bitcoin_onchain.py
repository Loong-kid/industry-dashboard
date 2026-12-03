import datetime as dt
import json
from pathlib import Path
import unittest

from fetch_bitcoin_onchain import (
    SATOSHIS, TOTAL_SUBSIDY_SATS, day_rows, network_docs, scheduled_sats, subsidy_sats,
)

ROOT = Path(__file__).resolve().parents[1]


class BitcoinOnchainTests(unittest.TestCase):
    def test_halving_and_remaining_supply(self):
        self.assertEqual(subsidy_sats(839_999), 625_000_000)
        self.assertEqual(subsidy_sats(840_000), 312_500_000)
        self.assertEqual(subsidy_sats(1_050_000), 156_250_000)
        self.assertEqual(scheduled_sats(840_000) - scheduled_sats(839_999), subsidy_sats(840_000))
        self.assertEqual(TOTAL_SUBSIDY_SATS, 2_099_999_997_690_000)

    def test_latest_completed_day_and_distinct_speed_measures(self):
        now = dt.datetime(2026, 11, 9, 10, tzinfo=dt.timezone.utc)
        payload = {"data": [
            {"asset": "btc", "time": f"2026-11-{day:02}T00:00:00Z", "SplyCur": str(20_000_000 + day * 400),
             "BlkCnt": "132", "HashRate": "1000000000"}
            for day in range(1, 10)
        ]}
        rows = day_rows(payload, now)
        tip = {"id": "0" * 64, "height": 960_000, "timestamp": int(now.timestamp())}
        summary, _, issuance, _ = network_docs(rows, tip, now)
        self.assertEqual(summary["updated"], "2026-11-08")
        self.assertEqual(summary["recent_btc_per_day"], 400)
        self.assertEqual(summary["target_btc_per_day"], 450)
        self.assertEqual(summary["recent_hashrate_ehs"], 1)
        self.assertAlmostEqual(summary["recent_block_minutes"], 10.909)
        self.assertEqual(summary["remaining_subsidy_btc"], (TOTAL_SUBSIDY_SATS - scheduled_sats(960_000)) / SATOSHIS)
        self.assertEqual(issuance["series"]["7일 평균"][-1], ["2026-11-08", 400])
        payload["data"].pop(3)
        with self.assertRaises(ValueError):
            day_rows(payload, now)

    def test_published_tab_and_wallet_snapshots(self):
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        bitcoin = next(row for row in catalog["industries"] if row["id"] == "bitcoin")
        self.assertIn("onchain", [row["id"] for row in bitcoin["tabs"]])
        docs = {}
        for section in bitcoin["sections"]:
            if section["tab"] == "onchain":
                if any(key in {"onchain_summary", "address_distribution", "whale_addresses"} for key in section["indicators"]):
                    self.assertEqual((section["type"], section["table_kind"]), ("table", "bitcoin_onchain"))
                for key in section["indicators"]:
                    docs[key] = json.loads((ROOT / f"data/bitcoin/{key}.json").read_text(encoding="utf-8"))
        self.assertEqual(set(docs), {
            "onchain_summary", "onchain_supply", "onchain_issuance", "onchain_hashrate", "address_distribution", "whale_addresses",
        })
        dist = docs["address_distribution"]
        self.assertEqual(sum(row["addresses"] for row in dist["rows"]), dist["total_addresses"])
        self.assertEqual(sum(row["btc"] for row in dist["rows"]), dist["total_btc"])
        whales = docs["whale_addresses"]["rows"]
        self.assertEqual([row["rank"] for row in whales], list(range(1, 21)))
        self.assertEqual(len({row["address"] for row in whales}), 20)
        self.assertEqual([row["btc"] for row in whales], sorted((row["btc"] for row in whales), reverse=True))


if __name__ == "__main__":
    unittest.main()
