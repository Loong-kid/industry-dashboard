import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fetch_us_housing as housing


class USHousingTests(unittest.TestCase):
    def test_redfin_uses_latest_public_edition_and_keeps_negative_balance(self):
        landing = '<script>window.location.href="https://datawrapper.dwcdn.net/RVNhQ/6/"</script>'
        earlier = [f"{year}-{month:02d}-01\t2.0%" for year in range(2014, 2024) for month in range(1, 13)]
        table = "\n".join(["MONTH\tSELLER_BUYER_PERC_DIFF", "2024-02-01\t-5.2%", *earlier, "\t"])
        with patch.object(housing, "download", side_effect=[landing, table]) as download:
            data = housing.redfin_chart("RVNhQ", "SELLER_BUYER_PERC_DIFF", signed=True)
        self.assertEqual(download.call_args.args[0], "https://datawrapper.dwcdn.net/RVNhQ/6/dataset.csv")
        self.assertEqual(len(data), 121)
        self.assertEqual(data[-1], ("2024-02-29", -5.2))

    def test_duplicate_month_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate month"):
            housing.monthly_points([("2024-01-01", "1"), ("2024-01-31", "2")], minimum=1)

    def test_nar_report_reads_national_column_and_skips_annual_rows(self):
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        report = (
            "2023    4,000,000\n"
            + "\n".join(f" 2024  {m} r  4,100,000  100,000" for m in months)
            + "\nSales Price of Existing Homes\n2023  390,000\n"
            + "\n".join(f" 2024  {m} p  405,000  150,000" for m in months)
        )
        volume, price = housing.nar_archive_rows(report)
        self.assertEqual((len(volume), len(price)), (12, 12))
        self.assertEqual(volume[1], ("2024-02-29", 4100000))
        self.assertEqual(price[-1], ("2024-12-31", 405000))

    def test_rolling_sources_keep_history_and_align_comparison(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(housing, "OUT", Path(directory)):
            def save(existing):
                housing.save_card(
                    "test", "name", "USD", "definition", "source", "https://example.org",
                    {"existing": "a", "new": "b"},
                    {"a": existing, "b": [("2010-01-31", 9), ("2025-02-28", 15)]},
                    [], compare_current=True,
                )
                return json.loads((housing.OUT / "housing_test.json").read_text(encoding="utf-8"))

            save([("2025-01-31", 10), ("2025-02-28", 11)])
            doc = save([("2025-02-28", 12), ("2025-03-31", 13)])
            self.assertEqual(doc["series"]["existing"][0], ["2025-01-31", 10])
            self.assertEqual(doc["series"]["existing"][1], ["2025-02-28", 12])
            self.assertEqual(doc["series_views"]["compare"]["series"]["new"], [["2025-02-28", 15]])
            doc = save([("2025-02-28", 8)])
            self.assertFalse(doc["collection_status"]["ok"])
            self.assertEqual(doc["series"]["existing"][1], ["2025-02-28", 12])
