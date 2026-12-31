import json
import unittest

import fetch_rare_prices as rare


class RarePrices(unittest.TestCase):
    def test_name_purity_and_range(self):
        rows = [dict(code=code, name="氧化" + name, fspec="≥" + purity + "%",
                     price="<span>1,020 ~ 1,040</span>") for code, _, name, purity, _ in rare.OXIDES]
        self.assertEqual(rare.ranges(rows)["Dy"], [1020, 1040])
        for change in [dict(name="金属镧"), dict(fspec="≥99.5%"), dict(price="10 ~ 8")]:
            with self.assertRaises(ValueError):
                rare.ranges([{**rows[0], **change}, *rows[1:]])

    def test_bulletin_date(self):
        html = """<td class="card_title_desc" title="2025年4月3日主要稀土产品价格"
                   onclick='view("94c2aabd-0768-460f-bc6d-c67368e9ed34")'></td>"""
        self.assertTrue(rare.publication(html, "2025-04-03"))
        with self.assertRaises(ValueError):
            rare.publication(html, "2025-04-04")

    def test_join_and_late_backfill(self):
        history = {}
        rare.merge(history, "2025-04-03", {}, {}, {"Y": {"2025-04-02": 5}})
        self.assertEqual(history["2025-04-03"], {"usd": {}})
        rare.merge(history, "2025-04-04", {}, {"2025-04-03": {"CNY": 7}}, {"Y": {"2025-04-03": 8}})
        self.assertEqual(history["2025-04-03"], {"usd": {"Y": 8}, "cnyPerUsd": 7})
        self.assertEqual(history["2025-04-04"], {"usd": {}})
        with self.assertRaises(ValueError):
            rare.merge(history, "2025-04-03", {}, {}, {})

    def test_komis_units_and_coverage(self):
        specs, quotes = rare.komis()
        self.assertEqual(len(specs), 15)
        self.assertEqual(sum(s["basis"] == "FOB" for s in specs.values()), 9)
        for sym, file, divisor in [("Nd", "comm_neodymium", 1000), ("Dy", "comm_dysprosium", 1)]:
            doc = json.loads((rare.DIR / (file + ".json")).read_bytes())
            day, price = next(iter(doc["series"].values()))[-1]
            self.assertAlmostEqual(quotes[sym][day], price / divisor, places=5)
        saved = json.loads(rare.OUT.read_bytes())
        self.assertEqual(saved["specs"], specs)
        for issue in saved["history"].values():
            self.assertEqual(set(issue["cny"]), set(specs))
