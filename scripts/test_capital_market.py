from datetime import date, datetime, timezone
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from fetch_capital_market import (EVENT_BASE, OUT, ROOT, SUCCESSION, WATCHLIST, allowed_date, closing_prices,
                                  listed_shares, naver_facts, official_list, parse_kind, quote_stats,
                                  stock_quote)


class CapitalMarketTests(unittest.TestCase):
    def test_official_publication_keeps_codes_dates_and_latest_cohort(self):
        html = """<table class="bbs_tb"><tr><th>번호</th><th>시장구분</th><th>종목코드</th><th>회사명</th>
        <th>공표일자</th><th>PBR</th><th>GICS업종</th><th>PBR기준일</th><th>결산월</th></tr>
        <tr><td>1</td><td>유가</td><td>000070</td><td>삼양홀딩스</td><td>2026-11-02</td><td>0.22</td>
        <td>소재</td><td>2026-10-22</td><td>12</td></tr>
        <tr><td>2</td><td>코스닥</td><td>000000</td><td>예시</td><td>2026-10-01</td><td>0.40</td>
        <td>정보기술</td><td>2026-09-20</td><td>12</td></tr></table>"""
        published, rows = parse_kind(html)
        self.assertEqual(published, "2026-11-02")
        self.assertEqual(rows, [{"code": "000070", "name": "삼양홀딩스", "market": "KOSPI", "sector": "소재",
                                 "published": published, "pbr": 0.22, "basis": "2026-10-22"}])
        with self.assertRaises(ValueError):
            parse_kind("<title>Service unavailable</title>")

    @patch("fetch_capital_market.fetch")
    def test_kind_failure_preserves_official_cohort(self, fetch):
        fetch.return_value.text = "<html>Service unavailable</html>"
        previous = {"published": "2026-11-02", "rows": [{"code": "000070"}], "retained": False}
        self.assertEqual(official_list(previous), {**previous, "retained": True})

    def test_completed_close_and_event_return_require_actual_trading_dates(self):
        morning = datetime(2026, 12, 4, 8, 59, tzinfo=timezone.utc)
        limit = allowed_date(morning)
        self.assertEqual(limit, date(2026, 12, 3))
        xml = """<protocol><chartdata symbol="123456" timeframe="day">
          <item data="20261201|80|80|80|80|200"/>
          <item data="20261202|100|100|100|100|250"/>
          <item data="20261203|125|125|125|125|300"/>
          <item data="20261204|160|160|160|160|400"/>
          <item data="20261205|160|160|160|160|0"/>
          </chartdata></protocol>"""
        prices = closing_prices(xml, "123456", limit)
        self.assertEqual(quote_stats(prices, sorted(prices)), {
            "date": "2026-12-03", "close": 125, "event_pct": 25, "day_pct": 25, "month_pct": None,
        })
        del prices[EVENT_BASE]
        self.assertIsNone(quote_stats(prices, [date(2026, 12, 1), EVENT_BASE, limit])["event_pct"])
        self.assertNotIn(date(2026, 12, 5), closing_prices(xml, "123456", date(2026, 12, 6)))
        with self.assertRaises(ValueError):
            closing_prices(xml, "654321", limit)

    def test_fundamentals_require_issuer_and_report_period(self):
        item = {"itemCode": "000070", "stockEndType": "stock",
                "totalInfos": [{"code": "bps", "value": "125,000원", "valueDesc": "2026.09."},
                               {"code": "eps", "value": "-5,000원", "valueDesc": "2026.09."},
                               {"code": "cnsEps", "value": "9,000원"}]}
        self.assertEqual(naver_facts(item, "000070"), {
            "bps": 125000, "bps_month": "2026-09", "eps": -5000, "eps_month": "2026-09",
        })
        item["totalInfos"][0]["valueDesc"] = None
        self.assertIsNone(naver_facts(item, "000070")["bps"])
        with self.assertRaises(ValueError):
            naver_facts(item, "123456")

    @patch("fetch_capital_market.fetch")
    def test_listed_shares_require_the_matching_snapshot_date_and_security(self, fetch):
        stamp = datetime(2026, 12, 9, 12, tzinfo=timezone.utc).timestamp() * 1000
        fetch.return_value.json.return_value = {
            "resultCode": "success", "result": {"time": stamp, "areas": [{"name": "SERVICE_ITEM", "datas": [
                {"cd": "000070", "countOfListedStock": 12345}, {"cd": "000080", "countOfListedStock": 0},
                {"cd": "111111", "countOfListedStock": 67890},
            ]}]},
        }
        codes = ["000070", "000080"]
        self.assertEqual(listed_shares(codes, "2026-12-09"), {"000070": 12345})
        self.assertEqual(listed_shares(codes, "2026-12-08"), {})
        stamp = datetime(2026, 12, 9, 17, tzinfo=timezone.utc).timestamp() * 1000  # 02:00 KST, before the next session
        fetch.return_value.json.return_value["result"]["time"] = stamp
        self.assertEqual(listed_shares(codes, "2026-12-09"), {"000070": 12345})

    @patch("fetch_capital_market.fetch_prices")
    @patch("fetch_capital_market.fetch")
    def test_valuations_use_completed_close_and_same_day_share_count(self, fetch, fetch_prices):
        day = date(2026, 12, 9)
        fetch_prices.return_value = {day: 16000}
        eps = {"code": "eps", "value": "800원", "valueDesc": "2026.09."}
        fetch.return_value.json.return_value = {"itemCode": "000070", "stockEndType": "stock", "totalInfos": [eps]}
        params = ("000070", {"market": "KOSPI"}, day, {"KOSPI": [day]})
        quote = stock_quote(*params, {}, {"000070": 1000}, "2026-12-09")["quote"]
        self.assertEqual((quote["per"], quote["market_cap_krw"]), (20, 16000000))
        eps["value"] = "0원"
        retry = stock_quote(*params, {"quote": quote}, {}, "2026-12-10")["quote"]
        self.assertEqual((retry["eps"], retry["per"], retry["market_cap_krw"]), (0, None, 16000000))
        quote = stock_quote(*params, {}, {"000070": 3000}, "2026-12-10")["quote"]
        self.assertIsNone(quote["market_cap_krw"])

    def test_published_snapshots_cover_watchlist_and_keep_valuation_bases_separate(self):
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        industry = next(ind for ind in catalog["industries"] if ind["id"] == "capital_market")
        self.assertEqual(industry["name"], "자본시장활성화 TF")
        self.assertEqual([tab["id"] for tab in industry["tabs"]], ["policy", "holdings", "parent_ratio", "low_pbr", "treasury_ratio", "preferred", "succession"])
        self.assertEqual([(section["tab"], section["indicators"]) for section in industry["sections"]],
                         [("policy", ["policy"]), ("holdings", ["watchlist"]), ("parent_ratio", ["parent_ratio"]),
                          ("low_pbr", ["watchlist"]), ("treasury_ratio", ["treasury_ratio"]), ("preferred", ["preferred"]), ("succession", ["succession"])])
        doc = json.loads(OUT.read_bytes())
        registry = json.loads(WATCHLIST.read_bytes())
        by_code = {row["code"]: row for row in doc["rows"]}
        self.assertEqual(len(by_code), len(doc["rows"]))
        self.assertEqual({row["code"] for row in doc["official"]["rows"]}, {r["code"] for r in doc["rows"] if "krx" in r})
        for group, companies in registry.items():
            self.assertEqual({code for code, row in by_code.items() if row.get("holding") == group}, set(companies))
        for row in doc["rows"]:
            q = row["quote"]
            if not q:
                continue
            self.assertLessEqual(q["date"], doc["updated"])
            for multiple, denominator in (("pbr", "bps"), ("per", "eps")):
                if q.get(multiple) is not None:
                    self.assertGreater(q[denominator], 0)
                    self.assertEqual(q[multiple], round(q["close"] / q[denominator], 6))
            if q.get("market_cap_krw") is not None:
                self.assertEqual(q["market_cap_krw"], round(q["close"] * q["listed_shares"]))
        policy = json.loads(OUT.with_name("policy.json").read_bytes())
        self.assertTrue(policy["manual"])
        self.assertEqual(len(policy["low_pbr_rules"]), 2)
        self.assertTrue(all(item["sources"] for item in policy["events"]))

    def test_succession_cases_use_official_sources_and_correct_quote_markets(self):
        doc = json.loads(SUCCESSION.read_bytes())
        quotes = {row["code"]: row for row in json.loads(OUT.read_bytes())["rows"]}
        checked = date.fromisoformat(doc["updated"])
        self.assertTrue(doc["manual"])
        self.assertTrue(doc["rows"])
        self.assertTrue(doc["method"])
        for row in doc["rows"]:
            with self.subTest(code=row["code"], filed=row["filed"]):
                self.assertEqual(quotes[row["code"]]["market"], row["market"])
                self.assertIn(row["status"], {"pending", "planned", "inherited", "gift"})
                filed = date.fromisoformat(row["filed"])
                self.assertLessEqual(filed, checked)
                if row["status"] in {"inherited", "gift"}:
                    self.assertLessEqual(date.fromisoformat(row["event_date"]), filed)
                else:
                    self.assertIsNone(row["event_date"])
                if row["status"] == "planned":
                    self.assertLess(filed, date.fromisoformat(row["schedule_start"]))
                    self.assertLessEqual(date.fromisoformat(row["schedule_start"]), date.fromisoformat(row["schedule_end"]))
                self.assertTrue(row["stake_basis"] and row["follow_up"])
                self.assertTrue(row["sources"])
                for source in row["sources"]:
                    parsed = urlsplit(source["url"])
                    self.assertEqual(parsed.scheme, "https")
                    self.assertIn(parsed.hostname, {"dart.fss.or.kr", "kind.krx.co.kr"})

    def test_governance_watch_reuses_quotes_and_cites_stake_filings(self):
        watch = json.loads(SUCCESSION.read_bytes())["governance_watch"]
        quotes = {row["code"]: row for row in json.loads(OUT.read_bytes())["rows"]}
        checked = date.fromisoformat(watch["updated"])
        codes = {row["code"] for row in watch["rows"]}
        self.assertTrue({"027410", "002020", "095570", "004690", "003100", "001720"} <= codes)
        self.assertEqual(len(codes), len(watch["rows"]))
        for row in watch["rows"]:
            with self.subTest(code=row["code"]):
                self.assertEqual(row["market"], quotes[row["code"]]["market"])
                self.assertLessEqual(date.fromisoformat(row["stake_filed"]), checked)
                self.assertTrue(row["owners"] and row["successors"] and row["follow_up"])
                for person in row["owners"] + row["successors"]:
                    self.assertTrue(person["role"])
                    if person["stake_pct"] is not None:
                        self.assertTrue(0 <= person["stake_pct"] <= 100)
                self.assertTrue(any(urlsplit(source["url"]).hostname in {"dart.fss.or.kr", "kind.krx.co.kr"}
                                    for source in row["sources"]))

    def test_succession_birth_dates_preserve_precision_and_link_to_filings(self):
        doc = json.loads(SUCCESSION.read_bytes())
        watch = doc["governance_watch"]
        cases = [row for row in doc["rows"] if row["status"] == "inherited"]
        people = [person for row in watch["rows"] for person in row["owners"] + row["successors"]]
        for row in cases:
            participants = row["inheritance_participants"]
            self.assertEqual({person["role"] for person in participants}, {"상속인", "피상속인"})
            people.extend(participants)
        for person in people:
            with self.subTest(person=person["name"]):
                birth = person.get("birth_date")
                if birth is None:
                    self.assertNotIn("birth_source", person)
                    continue
                self.assertRegex(birth, r"^\d{4}-\d{2}(-\d{2})?$")
                parsed = date.fromisoformat(birth if len(birth) == 10 else birth + "-01")
                self.assertLessEqual(parsed, date.fromisoformat(doc["updated"]))
                source = urlsplit(person["birth_source"])
                self.assertEqual(source.scheme, "https")
                self.assertIn(source.hostname, {"dart.fss.or.kr", "kind.krx.co.kr"})


if __name__ == "__main__":
    unittest.main()
