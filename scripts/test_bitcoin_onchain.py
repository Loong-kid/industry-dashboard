import datetime as dt
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from fetch_bitcoin_onchain import (
    RICH_LIMIT, SATOSHIS, TOTAL_SUBSIDY_SATS, day_rows, network_docs, scheduled_sats, subsidy_sats,
)
from fetch_bitcoin_patoshi import GROUP_SIZE, address_for_key
import fetch_bitcoin_patoshi as patoshi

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
        self.assertNotIn("patoshi", [row["id"] for row in bitcoin["tabs"]])
        docs = {}
        for section in bitcoin["sections"]:
            if section["tab"] == "onchain":
                if any(key in {"onchain_summary", "address_distribution", "whale_addresses", "patoshi_addresses"} for key in section["indicators"]):
                    self.assertEqual((section["type"], section["table_kind"]), ("table", "bitcoin_onchain"))
                if "patoshi_addresses" in section["indicators"]:
                    self.assertEqual(section["anchor"], "btc-patoshi")
                for key in section["indicators"]:
                    docs[key] = json.loads((ROOT / f"data/bitcoin/{key}.json").read_text(encoding="utf-8"))
        self.assertEqual(set(docs), {
            "onchain_summary", "onchain_supply", "onchain_issuance", "onchain_hashrate", "address_distribution", "whale_addresses",
            "patoshi_addresses",
        })
        self.assertEqual(next(reversed(docs)), "patoshi_addresses")
        dist = docs["address_distribution"]
        self.assertEqual(sum(row["addresses"] for row in dist["rows"]), dist["total_addresses"])
        self.assertEqual(sum(row["btc"] for row in dist["rows"]), dist["total_btc"])
        whales = docs["whale_addresses"]["rows"]
        self.assertEqual(RICH_LIMIT, 100)
        self.assertEqual([row["rank"] for row in whales], list(range(1, RICH_LIMIT + 1)))
        self.assertEqual(len({row["address"] for row in whales}), RICH_LIMIT)
        self.assertEqual([row["btc"] for row in whales], sorted((row["btc"] for row in whales), reverse=True))

    def test_patoshi_snapshot_totals_exclude_spent_coinbases_and_genesis(self):
        doc = json.loads((ROOT / "data/bitcoin/patoshi_addresses.json").read_text(encoding="utf-8"))
        rows = doc["rows"]
        self.assertEqual(len(rows), GROUP_SIZE)
        self.assertEqual(len({row[1] for row in rows}), GROUP_SIZE)
        self.assertEqual(doc["original_sats"], sum(row[2] for row in rows))
        self.assertEqual(doc["remaining_sats"], sum(row[3] for row in rows))
        self.assertEqual({str(row[0]) for row in rows if row[3] == 0}, set(doc["spends"]))
        self.assertEqual(doc["subsidy_remaining_sats"], (GROUP_SIZE - len(doc["spends"])) * 50 * SATOSHIS)
        self.assertEqual(doc["spent_count"], len(doc["spends"]))
        self.assertEqual(next(row for row in rows if row[0] == 9)[1:], ["12cbQLTFMXRnSzktFkuoG3eHoMeFtpTu3S", 50 * SATOSHIS, 0])
        self.assertEqual(doc["spends"]["9"]["date"], "2009-01-12")
        supplemental = set(doc["supplemental_spends"])
        for height, spend in doc["spends"].items():
            limit = doc["updated"] if int(height) in supplemental else doc["checked_through"]
            self.assertLessEqual(dt.date.fromisoformat(spend["date"]), dt.date.fromisoformat(limit))
        recent = {
            30150: ("5dddee8cd4d1994baa42bd534c636a63128ca6825ad2e9f3dad39f18bfa9119d", 1796512746),
            30178: ("31fa458a6a5abf63a74c832ca904f2207a56cfa6fa1c8f73ff486e1f2dd93140", 1796468031),
        }
        self.assertEqual(set(doc["highlighted_spends"]), set(recent))
        for height, (txid, block_time) in recent.items():
            self.assertEqual(next(row for row in rows if row[0] == height)[2:], [50 * SATOSHIS, 0])
            self.assertEqual(doc["spends"][str(height)]["txid"], txid)
            self.assertEqual(doc["spends"][str(height)]["block_time"], block_time)
        self.assertTrue(all(height > 0 and remaining in (0, original) for height, _, original, remaining in rows))

    def test_separately_verified_spend_survives_until_source_catches_up(self):
        doc = json.loads((ROOT / "data/bitcoin/patoshi_addresses.json").read_bytes())
        key = "04" + "aa" * 64
        heights = {9, 30150, 30178}
        coins = {height: patoshi.Coinbase(height, 0, key, patoshi.REWARD_SATS) for height in heights}
        spends = {height: doc["spends"][str(height)] for height in heights}
        previous = {"source_updated": "2026-12-02T04:47:00+00:00", "spends": {"9": spends[9]}}
        with (patch.object(patoshi, "load", return_value=previous) as load,
              patch.object(patoshi, "fetch"),
              patch.object(patoshi, "spend_snapshot", return_value=(
                  heights, {9}, "2026-11-06", "2026-12-02", previous["source_updated"])) as snapshot,
              patch.object(patoshi, "read_coinbases", return_value=coins),
              patch.object(patoshi, "verify_coinbase", side_effect=lambda coin, spent: spends[coin.height] if spent else None) as verify,
              patch.object(patoshi, "save") as save):
            patoshi.collect()
            published = save.call_args.args[1]
            self.assertEqual((published["checked_through"], published["updated"]), ("2026-12-02", "2026-12-05"))
            self.assertEqual(published["supplemental_spends"], [30150, 30178])
            self.assertEqual(published["remaining_sats"], 0)
            self.assertEqual(verify.call_count, 2)
            self.assertIn((coins[30178], True), [c.args for c in verify.call_args_list])

            load.return_value = published
            save.reset_mock()
            patoshi.collect()
            save.assert_not_called()

            snapshot.return_value = (heights, {9, 30178}, "2026-11-10", "2026-12-06", "2026-12-06T03:00:00+00:00")
            patoshi.collect()
            published = save.call_args.args[1]
            self.assertEqual(published["supplemental_spends"], [30150])

            load.return_value = published
            snapshot.return_value = (heights, heights, "2026-11-12", "2026-12-08", "2026-12-08T03:00:00+00:00")
            patoshi.collect()
            published = save.call_args.args[1]
            self.assertEqual(published["supplemental_spends"], [])
            self.assertEqual(set(published["spends"]), {"9", "30150", "30178"})

    def test_legacy_pubkey_display_address(self):
        key = ("0411db93e1dcdb8a016b49840f8c53bc1eb68a382e97b1482ecad7b148a6909a5"
               "cb2e0eaddfb84ccf9744464f82e160bfa9b8b64f9d4c03f999b8643f656b412a3")
        self.assertEqual(address_for_key(key), "12cbQLTFMXRnSzktFkuoG3eHoMeFtpTu3S")


if __name__ == "__main__":
    unittest.main()
