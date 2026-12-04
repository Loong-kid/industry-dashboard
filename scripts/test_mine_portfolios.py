import unittest

from aggregate_mine_portfolios import build, read


class MinePortfoliosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = read("manual/mine_portfolios.json")
        cls.register = read("manual/copper_mines.json")
        cls.docs = {metal: build(cls.ledger, cls.register, metal) for metal in ("gold", "copper")}

    def row(self, metal, ticker, mine):
        return next(row for row in self.docs[metal]["rows"] if (row["company"], row["id"]) == (ticker, mine))

    def test_assets_are_published_for_the_listed_companies(self):
        gold_companies = read("data/commodities/gold_miners.json")["companies"]
        self.assertEqual({c["ticker"] for c in gold_companies}, {c["ticker"] for c in self.docs["gold"]["companies"]})
        self.assertEqual({c["ticker"] for c in self.docs["copper"]["companies"]}, {"FCX", "SCCO", "ERO"})
        for metal, doc in self.docs.items():
            self.assertEqual(read(f"data/commodities/{metal}_mine_portfolios.json"), doc)

    def test_copper_conversion_preserves_equity_and_vs_gross(self):
        morenci = self.row("copper", "FCX", "morenci")
        self.assertEqual(morenci["stake"], 72)
        self.assertAlmostEqual(morenci["production"]["value"], 225.435, places=3)
        self.assertIn("72%", morenci["production"]["basis"])
        self.assertEqual(morenci["reserves"]["value"], 5.3524)
        self.assertEqual(morenci["reserves_extra"]["value"], 3.8555)
        self.assertIn("귀속", morenci["reserves_extra"]["basis"])

    def test_joint_mines_keep_each_company_and_gold_equivalent_separate(self):
        self.assertEqual(self.row("gold", "NEM", "pueblo-viejo")["production"]["value"], 253)
        self.assertEqual(self.row("gold", "B", "pueblo-viejo")["production"]["value"], 379)
        self.assertEqual(self.row("gold", "AEM", "detour-lake")["reserves"]["value"], 18.575)
        self.assertEqual(self.row("gold", "KGC", "fort-knox-complex")["production"]["unit"], "koz GEO")
        self.assertIsNone(self.row("gold", "KGC", "fort-knox")["production"])

    def test_report_dates_and_missing_values_remain_meaningful(self):
        tucuma = self.row("copper", "ERO", "tucuma-boa-esperanca")
        self.assertEqual(tucuma["production"]["date"], "2025-12-31")
        self.assertEqual(tucuma["reserves"]["date"], "2021-08-31")
        self.assertEqual(tucuma["reserves"]["value"], 0.3566)
        pilar = self.row("copper", "ERO", "pilar")
        self.assertEqual(pilar["reserves"]["value"], 0.4997)
        self.assertIsNone(pilar["production"])
        self.assertIsNone(self.row("copper", "ERO", "furnas")["reserves"])
        self.assertEqual(self.row("gold", "GFI", "damang")["status"], "exited")
        self.assertIsNone(self.row("gold", "GFI", "damang")["reserves"])


if __name__ == "__main__":
    unittest.main()
