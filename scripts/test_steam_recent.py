import json
import tempfile
import unittest
from pathlib import Path

import fetch_steam_recent as sr
import fetch_youtube_viral as yv


ROW = ('<a href="https://store.steampowered.com/app/{id}/X/" data-ds-appid="{id}" class="search_result_row">'
       '<span class="title">X</span><div class="search_released responsive_secondrow">{d}</div>{tip}</a>')
TIP = '<span class="search_review_summary positive" data-tooltip-html="Very Positive&lt;br&gt;95% of the 1,234 user reviews for this game are positive."></span>'


class SteamRecentTests(unittest.TestCase):
    def test_search_page(self):
        html = ROW.format(id=10, d="Nov 18, 2026", tip=TIP) + ROW.format(id=11, d="Coming soon", tip="") + \
            '<a href="https://store.steampowered.com/bundle/5/Y/" data-ds-bundleid="5" data-ds-appid="1,2">bundle</a>'
        self.assertEqual(sr.parse_search({"results_html": html}), [(10, "2026-11-18", 1234, 95), (11, None, 0, None)])

    def test_dates_and_tooltip(self):
        self.assertEqual(sr.parse_date("18 Nov, 2026"), "2026-11-18")
        self.assertIsNone(sr.parse_date("Q1 2027"))
        self.assertEqual(sr.parse_tooltip("Mixed<br>55% of the 12 user reviews"), (12, 55))

    def test_new_games_counted_once_per_month(self):
        state = {"pool": {}, "months": {}}
        rows = [(1, "2026-11-20", 0, None), (2, "2026-11-19", 5, 80), (3, "2025-01-01", 9, 90), (4, None, 0, None)]
        self.assertEqual(sr.add_found(state, rows, "2026-12-01"), "2025-01-01")
        sr.add_found(state, rows[:2], "2026-12-01")  # 다시 훑어도 두 번 세지 않는다
        self.assertEqual(state["months"], {"2026-11": 2})
        self.assertEqual(sorted(state["pool"]), ["1", "2"])
        self.assertEqual(state["cursor"], "2026-11-20")

    def test_prune_and_refresh(self):
        pool = {"1": ["2026-11-20", 0, None], "2": ["2026-09-01", 50, 90], "3": ["2026-09-01", 150, 90], "4": ["2025-10-01", 900, 90]}
        self.assertEqual(sorted(sr.prune(pool, "2026-12-01")), ["1", "3"])
        self.assertTrue(sr.refresh_due(["2026-11-25", 0, None], 7, "2026-12-01"))   # 14일 이내 매일
        self.assertTrue(sr.refresh_due(["2026-05-01", 150, 90], 7, "2026-12-01"))   # 리뷰 100+ 매일
        due = [a for a in range(7) if sr.refresh_due(["2026-11-01", 3, None], a, "2026-12-01")]
        self.assertEqual(len(due), 1)                                            # 15~45일·리뷰 적음: 주 1회

    def test_weeks_fill_gaps(self):
        day = 86400
        w = sr.parse_weeks({"results": {"start_date": 1000 * day + 3600, "rollup_type": "week", "rollups": [
            {"date": 1000 * day, "recommendations_up": 5, "recommendations_down": 1},
            {"date": 1014 * day, "recommendations_up": 2, "recommendations_down": 0}]}})
        self.assertEqual(w["weeks"], [6, 0, 2])
        old = sr.parse_weeks({"results": {"rollup_type": "month", "start_date": 1609459200, "rollups": [{"date": 1609459200}]}})
        self.assertEqual((old["first_review"], old["weeks"]), ("2021-01-01", None))  # 2년 넘은 게임: 첫 리뷰 날만

    def test_items(self):
        payload = {"response": {"store_items": [{"id": 9, "success": 1, "name": "G", "is_free": False,
            "reviews": {"summary_filtered": {"review_count": 800, "percent_positive": 91}},
            "best_purchase_option": {"final_price_in_cents": "499", "original_price_in_cents": "999"},
            "tags": [{"tagid": 1}, {"tagid": 2}], "release": {"steam_release_date": 1787234619, "is_early_access": True}}]}}
        g = sr.parse_items(payload, {1: "Roguelike", 2: "Co-op"})[9]
        self.assertEqual((g["reviews"], g["price"], g["tags"], g["ea"]), (800, 9.99, ["Roguelike", "Co-op"], True))

    def test_youtube_recent_targets(self):
        games = {"1": {"name": "Big Game: Deluxe", "reviews": 9000, "week0": "2026-10-01", "first_review": "2026-10-01", "weeks": [5, 3]},
                 "2": {"name": "坦克", "reviews": 8000, "week0": "2026-10-01", "weeks": [1]},
                 "3": {"name": "Registry", "reviews": 7000, "week0": "2026-10-01", "weeks": [1]},
                 "4": {"name": "Small", "reviews": 600, "week0": "2026-10-01", "weeks": [1]}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            p.write_text(json.dumps({"games": games}), encoding="utf-8")
            t = yv.recent_targets("2026-12-01", {3}, path=p, top=1)
        self.assertEqual([(a, q, terms) for a, q, terms, _, _ in t], [(1, "Big Game game", ["biggame", "biggamedeluxe"])])
        self.assertEqual(t[0][3]["rows"], [["2026-10-01", 5], ["2026-10-08", 3]])


if __name__ == "__main__":
    unittest.main()
