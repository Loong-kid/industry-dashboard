from io import BytesIO
import json
import unittest

from openpyxl import Workbook

from fetch_coal import ROOT, generation_rows, pink_sheet_rows, queensland_trade, validate_series


def workbook_bytes(title, blank_rows, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    for _ in range(blank_rows):
        sheet.append([""])
    for row in rows:
        sheet.append(row)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


class CoalTests(unittest.TestCase):
    def test_pink_sheet_units_and_missing_prices(self):
        headers = [None, "Coal, South African **", "Coal, Australian"]
        rows = [headers, [None, "($/mt)", "($/mt)"], ["2026M10", "..", 152.3], ["2027M01", 100.8, 146.4]]
        raw = workbook_bytes("Monthly Prices", 4, rows)
        self.assertEqual(pink_sheet_rows(raw, "2026-12-22"),
                         {"호주 뉴캐슬": [["2026-10-01", 152.3]], "남아공 리처즈베이": []})
        rows[1][1] = "($/short ton)"
        with self.assertRaises(ValueError):
            pink_sheet_rows(workbook_bytes("Monthly Prices", 4, rows), "2026-12-22")

    def test_queensland_uses_tonnage_weighted_price_and_skips_incomplete_price(self):
        raw = workbook_bytes("Export by country and coal type", 5, [
            ["Region", "Country", "Year", "Quarter", "Coal type", "Total Tonnes", "Total Sales Value (AUD)"],
            ["Asia", "Japan", 2026, "Q1", "Hard Coking Coal", 1_000_000, 300_000_000],
            ["Asia", "South Korea", 2026, "Q1", "Hard Coking Coal", 3_000_000, 660_000_000],
            ["Asia", "Japan", 2026, "Q2", "Hard Coking Coal", 2_000_000, 620_000_000],
            ["Asia", "South Korea", 2026, "Q2", "Hard Coking Coal", 2_000_000, None],
            ["Asia", "South Korea", 2026, "Q1", "PCI", 100_000, 20_000_000],
        ])
        prices, exports, destinations = queensland_trade(raw, "2026-07-02")
        self.assertEqual(prices["강점결탄"], [["2026-03-31", 240]])
        self.assertEqual(exports["강점결탄"], [["2026-03-31", 4], ["2026-06-30", 4]])
        self.assertEqual(destinations["한국"], [["2026-03-31", 3], ["2026-06-30", 2]])

    def test_generation_selects_observed_country_coal(self):
        raw = (
            "ISO 3 code,Electricity source,Area type,Date,Generation (TWh),Share of generation (%)\n"
            "KOR,Coal,Country or economy,2026-09-01,16.334,34.366\n"
            "KOR,Gas,Country or economy,2026-09-01,12.8,30.2\n"
            "KOR,Coal,Country or economy,2026-10-01,,35\n"
            "KOR,Coal,Country or economy,2027-01-01,20,36\n"
        )
        volume, share = generation_rows(raw, "2026-12-22")
        self.assertEqual(volume["한국"], [["2026-09-01", 16.334]])
        self.assertEqual(share["한국"], [["2026-09-01", 34.366], ["2026-10-01", 35]])

    def test_published_coal_charts_and_history(self):
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        oil = next(ind for ind in catalog["industries"] if ind["id"] == "oil")
        self.assertEqual(next(tab for tab in oil["tabs"] if tab["id"] == "coal")["name"], "석탄")
        sections = [section for section in oil["sections"] if section["tab"] == "coal"]
        self.assertEqual(sum(len(section["indicators"]) for section in sections), 20)
        for section in sections:
            for key in section["indicators"]:
                with self.subTest(key=key):
                    path = ROOT / "data" / section["data_industry"] / f"{key}.json"
                    document = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual(document["id"], key)
                    validate_series(document, {}, document["fetched"])


if __name__ == "__main__":
    unittest.main()
