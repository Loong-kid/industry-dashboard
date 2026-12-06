from datetime import datetime
import json
import unittest
from unittest.mock import patch

from fetch_bitcoin_protocol import API, BIPS, CORE, OUT, ROOT, TOPICS, discover, pull_request, review_summary


class BitcoinProtocolTests(unittest.TestCase):
    def test_only_latest_formal_review_counts_and_approvals_are_revision_specific(self):
        reviews = [
            {"user": {"id": 1}, "state": "APPROVED", "commit_id": "new"},
            {"user": {"id": 1}, "state": "COMMENTED", "commit_id": "new"},
            {"user": {"id": 2}, "state": "APPROVED", "commit_id": "old"},
            {"user": {"id": 3}, "state": "APPROVED", "commit_id": "new"},
            {"user": {"id": 3}, "state": "CHANGES_REQUESTED", "commit_id": "new"},
            {"user": {"id": 4}, "state": "APPROVED", "commit_id": "new"},
            {"user": {"id": 4}, "state": "DISMISSED", "commit_id": "new"},
        ]
        self.assertEqual(review_summary(reviews, "new"), {
            "head_approvals": 1, "older_approvals": 1, "changes_requested": 1,
        })

    @patch("fetch_bitcoin_protocol.github")
    def test_title_discovery_excludes_unrelated_and_other_repositories(self, github):
        github.return_value = {"incomplete_results": False, "items": [
            {"number": 1, "repository_url": f"{API}/repos/{CORE}", "title": "Implement P2MR"},
            {"number": 2, "repository_url": f"{API}/repos/{CORE}", "title": "BIP 360 validation"},
            {"number": 3, "repository_url": f"{API}/repos/{CORE}", "title": "Update BIP 3600"},
            {"number": 4, "repository_url": f"{API}/repos/{BIPS}", "title": "Implement P2MR"},
        ]}
        self.assertEqual(discover(None, TOPICS[0]), [1, 2])
        github.return_value["incomplete_results"] = True
        with self.assertRaises(ValueError):
            discover(None, TOPICS[0])

    @patch("fetch_bitcoin_protocol.github")
    def test_only_core_merges_are_checked_against_release(self, github):
        pr = {"html_url": "https://github.com/bitcoin/bitcoin/pull/1", "head": {"sha": "head"},
              "merged": True, "state": "closed", "draft": False, "title": "P2MR", "commits": 2,
              "comments": 2, "review_comments": 3, "updated_at": "2026-12-06T07:00:00Z",
              "merged_at": "2026-12-06T07:00:00Z", "merge_commit_sha": "merge"}
        head = {"commit": {"message": "Subject\n\nBody", "committer": {"date": pr["updated_at"]}}}
        for repo, merged, graph_status, expected in (
            (CORE, True, "ahead", True), (CORE, True, "diverged", False),
            (CORE, False, None, None), (BIPS, True, None, None),
        ):
            with self.subTest(repo=repo, merged=merged, graph_status=graph_status):
                github.side_effect = [{**pr, "merged": merged}, head, []]
                if graph_status:
                    github.side_effect = [{**pr, "merged": merged}, head, [], {"status": graph_status}]
                result = pull_request(None, repo, 1, "implementation", {"tag": "v32.1"})
                self.assertEqual(result["state"], "merged" if merged else "closed")
                self.assertIs(result["latest_release_includes_merge"], expected)
                self.assertEqual((result["head_title"], result["comments"]), ("Subject", 5))

    def test_published_snapshot_and_route_include_pinned_proposals(self):
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        bitcoin = next(ind for ind in catalog["industries"] if ind["id"] == "bitcoin")
        self.assertIn("protocol", {tab["id"] for tab in bitcoin["tabs"]})
        section = next(section for section in bitcoin["sections"] if section["tab"] == "protocol")
        self.assertEqual((section["table_kind"], section["indicators"]), ("bitcoin_protocol", [OUT.stem]))
        snapshot = json.loads(OUT.read_bytes())
        self.assertIsNotNone(datetime.fromisoformat(snapshot["fetched_at"]).tzinfo)
        self.assertEqual([topic["id"] for topic in snapshot["topics"]], [topic["id"] for topic in TOPICS])
        for topic, spec in zip(snapshot["topics"], TOPICS):
            self.assertEqual(topic["spec"]["number"] if topic["spec"] else None, spec["bip"])
            tracked = {(pr["repo"], pr["number"], pr["kind"]) for pr in topic["pull_requests"]}
            self.assertLessEqual(set(spec["pinned"]), tracked)
            for pr in topic["pull_requests"]:
                self.assertRegex(pr["head"], r"^[0-9a-f]{40}$")
                self.assertTrue(pr["head_url"].endswith(f"/{pr['head']}"))
                self.assertTrue(pr["head_title"])


if __name__ == "__main__":
    unittest.main()
