import csv
import io
import json
import unittest

import fetch_us_housing_regions as regions


class RegionalHousingTests(unittest.TestCase):
    def test_permit_file_counts_units_instead_of_buildings(self):
        output = io.StringIO()
        writer = csv.writer(output)
        for name in regions.STATES.values():
            writer.writerow(["202402", "01", "1", "1", name, 5, 5, 0, 1, 2, 0, 1, 3, 0, 3, 30, 0])
        writer.writerow(["202402", "US", "", "", "United States", *([100] * 12)])
        data = regions.parse_permits(output.getvalue(), "202402")
        self.assertEqual(len(data), 51)
        self.assertEqual(data["TX"], ["2024-02-29", 5, 35])
        self.assertEqual(data["DC"], data["TX"])

    def test_redfin_table_preserves_negative_gap_and_counts(self):
        table = """<table><tr><th>U.S. metro area</th><th>Balance of power</th>
        <th>Percent by which sellers outnumber buyers</th><th>Buyers</th><th>Sellers</th></tr>"""
        for index in range(49):
            table += f"<tr><td>Metro {index}</td><td>Seller's Market</td><td>−15.0%</td><td>2,000</td><td>1,700</td></tr>"
        data = regions.parse_redfin_report(table + "</table>")
        self.assertEqual(data["Metro 0"], {"gap": -15, "buyers": 2000, "sellers": 1700})

    def test_published_state_series_match_catalog(self):
        catalog = json.loads((regions.ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
        housing = next(item for item in catalog["industries"] if item["id"] == "housing")
        self.assertEqual(housing["tabs"][0]["id"], "us")
        for view in housing["tabs"][0]["views"]:
            for indicator in view.get("indicators", []):
                self.assertTrue((regions.OUT / f"{indicator}.json").is_file(), indicator)
        for filename in ("prices", "inventory", "permits"):
            data = json.loads((regions.OUT / f"{filename}.json").read_text(encoding="utf-8"))
            self.assertEqual(set(data["states"]), set(regions.STATES))
            series = data["series"] if filename != "prices" else data["series"]["zhvi"]
            self.assertEqual(set(series), set(regions.STATES))
