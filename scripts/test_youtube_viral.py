import os
import unittest
from unittest.mock import patch

import fetch_youtube_viral as yv


class YoutubeViralTests(unittest.TestCase):
    def test_duration_and_title_match(self):
        self.assertEqual(yv.parse_duration("PT2M59S"), 179)
        self.assertEqual(yv.parse_duration("PT1H"), 3600)
        self.assertIsNone(yv.parse_duration("bad"))
        self.assertTrue(yv.matches("R.E.P.O. funny moments", ["repo"]))
        self.assertTrue(yv.matches("Liar's Bar but...", ["liarsbar"]))
        self.assertFalse(yv.matches("Minecraft hardcore", ["repo"]))

    def test_histogram_launch_is_first_review_day(self):
        h = yv.parse_histogram({"results": {"start_date": 1740528000, "rollup_type": "week",
                                            "rollups": [{"date": 1740528000, "recommendations_up": 9, "recommendations_down": 1}]}})
        self.assertEqual((h["launch"], h["rollup"], h["rows"]), ("2025-02-26", "week", [["2025-02-26", 10]]))

    def test_summary_splits_shorts_and_finds_first_big_channel(self):
        reviews = {"launch": "2025-03-01", "rollup": "week", "rows": [["2025-03-01", 10], ["2025-03-08", 50]]}
        videos = [
            {"id": "a", "title": "x", "channel": "Small", "channel_id": "c1", "subs": 5000, "views": 100, "published": "2025-02-25T00:00:00Z", "seconds": 40},
            {"id": "b", "title": "y", "channel": "Big", "channel_id": "c2", "subs": 2_000_000, "views": 900, "published": "2025-03-04T00:00:00Z", "seconds": 1200},
        ]
        s = yv.summarize({}, videos, reviews)
        self.assertEqual((s["views_total"], s["views_short"], s["views_pre_launch"]), (1000, 100, 100))
        self.assertEqual((s["first_big"]["channel"], s["first_big"]["day"]), ("Big", 3))
        self.assertEqual(s["review_peak"]["day"], 7)
        self.assertEqual(s["first_video_day"], -4)

    def test_missing_key_keeps_previous_file(self):
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": ""}):
            self.assertIsNone(yv.collect("2026-12-01"))

    def test_key_never_written(self):
        with self.assertRaises(AssertionError):
            yv.validate({"games": {}, "note": "AIzaSyFAKE"})

    def test_quota_guard(self):
        q = yv.Quota(limit=150)
        q.spend(100)
        with self.assertRaises(yv.ApiError):
            q.spend(100)


if __name__ == "__main__":
    unittest.main()
