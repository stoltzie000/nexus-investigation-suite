import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus import analysis, monitor
from nexus.cli import main
from nexus.monitor import FeedMonitor, parse_feed
from nexus.store import Store


FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return (FIXTURES / name).read_bytes()


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.cold = Store("cold-case", root / "cold.sqlite3")
        self.conspiracy = Store("conspiracy", root / "conspiracy.sqlite3")
        self.cold.initialize()
        self.conspiracy.initialize()

    def tearDown(self):
        self.temp.cleanup()

    def test_program_databases_are_separate_and_mismatch_is_rejected(self):
        cold_id = self.cold.add_record("Cold record", "case")
        conspiracy_id = self.conspiracy.add_record("Conspiracy record", "claim")

        with self.assertRaisesRegex(ValueError, "belongs to cold-case"):
            Store("conspiracy", self.cold.path).initialize()

        self.assertEqual(self.cold.show_record(cold_id)["title"], "Cold record")
        self.assertEqual(
            self.conspiracy.show_record(conspiracy_id)["title"], "Conspiracy record"
        )
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.cold.show_record(conspiracy_id)

    def test_existing_database_is_upgraded_to_candidate_link_schema(self):
        with self.cold.connect() as db:
            db.execute(
                "UPDATE app_metadata SET value='2' WHERE key='schema_version'"
            )

        self.cold.initialize()

        with self.cold.connect() as db:
            version = db.execute(
                "SELECT value FROM app_metadata WHERE key='schema_version'"
            ).fetchone()["value"]
            table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='candidate_links'"
            ).fetchone()
        self.assertEqual(version, "3")
        self.assertIsNotNone(table)

    def test_reviewed_claims_generate_persisted_reviewable_candidates(self):
        source_id = self.cold.add_source(
            "Public archive", "https://records.example.test/archive"
        )
        record_a = self.cold.add_record("Record A", "case")
        record_b = self.cold.add_record("Record B", "case")
        claim_a = self.cold.add_claim(
            record_a, "A shared historical archive documents an event", "reported_fact"
        )
        claim_b = self.cold.add_claim(
            record_b, "The same historical archive documents another event", "lead"
        )
        self.cold.link_source(claim_a, source_id, "supports", "Passage A")
        self.cold.link_source(claim_b, source_id, "contextualizes", "Passage B")

        self.assertEqual(analysis.suggest_links(self.cold.inference_corpus()), [])
        self.cold.review_claim(claim_a, "accepted", "Source passage checked")
        self.cold.review_claim(claim_b, "contested", "Requires corroboration")
        suggestions = analysis.suggest_links(self.cold.inference_corpus())
        self.assertEqual(len(suggestions), 1)

        saved = self.cold.save_candidate_links(
            suggestions, analysis.ALGORITHM_VERSION
        )
        candidate = saved[0]
        self.assertEqual(candidate["review_status"], "pending")
        self.assertEqual(candidate["algorithm_version"], "lexical-overlap-v1")
        self.assertEqual(candidate["source_basis"]["shared_sources"][0]["source_id"], source_id)
        claim_statuses = {
            claim["claim_id"]: claim["status"]
            for claim in self.cold.inference_corpus()
        }

        self.cold.review_candidate_link(
            candidate["id"], "rejected", "Shared publication does not establish a link"
        )
        self.assertEqual(
            {
                claim["claim_id"]: claim["status"]
                for claim in self.cold.inference_corpus()
            },
            claim_statuses,
        )
        repeated = self.cold.save_candidate_links(
            suggestions, analysis.ALGORITHM_VERSION
        )
        self.assertEqual(repeated[0]["id"], candidate["id"])
        self.assertEqual(repeated[0]["review_status"], "rejected")
        self.assertEqual(
            repeated[0]["reviewer_rationale"],
            "Shared publication does not establish a link",
        )
        self.assertEqual(len(self.cold.list_candidate_links(status="rejected")), 1)
        self.assertEqual(self.conspiracy.list_candidate_links(), [])

    def test_cli_reviews_candidate_in_selected_program_database(self):
        source_id = self.cold.add_source(
            "Public archive", "https://records.example.test/archive"
        )
        claim_ids = []
        for title in ("First record", "Second record"):
            record_id = self.cold.add_record(title, "case")
            claim_id = self.cold.add_claim(
                record_id, "A reviewed statement from a shared archive", "reported_fact"
            )
            self.cold.link_source(claim_id, source_id, "supports", "Relevant passage")
            self.cold.review_claim(claim_id, "accepted", "Checked")
            claim_ids.append(claim_id)
        suggestion = analysis.suggest_links(self.cold.inference_corpus())[0]
        candidate = self.cold.save_candidate_links(
            [suggestion], analysis.ALGORITHM_VERSION
        )[0]
        output = io.StringIO()

        with patch("sys.argv", [
            "nexus", "review-link", "cold-case", "--db", str(self.cold.path),
            "--candidate-id", candidate["id"], "--status", "accepted",
            "--rationale", "The source basis supports keeping this candidate for review",
        ]), patch("sys.stdout", output):
            main()

        self.assertEqual(json.loads(output.getvalue())["status"], "accepted")
        self.assertEqual(
            self.cold.list_candidate_links(status="accepted")[0]["id"], candidate["id"]
        )
        with patch("sys.argv", [
            "nexus", "review-link", "conspiracy", "--db", str(self.conspiracy.path),
            "--candidate-id", candidate["id"], "--status", "accepted", "--rationale", "Checked",
        ]), self.assertRaises(SystemExit) as result:
            main()
        self.assertEqual(result.exception.code, 2)


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store("cold-case", Path(self.temp.name) / "cold.sqlite3")
        self.store.initialize()
        self.store.add_feed(
            "Public archive", "https://records.example.test/feed.xml", ["amber"]
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_rss_repeat_is_suppressed_and_changed_item_is_preserved(self):
        with patch(
            "nexus.monitor.fetch_feed",
            side_effect=[
                fixture("rss_initial.xml"),
                fixture("rss_initial.xml"),
                fixture("rss_changed.xml"),
            ],
        ):
            monitor_service = FeedMonitor(self.store)
            first = monitor_service.run_once()
            repeated = monitor_service.run_once()
            changed = monitor_service.run_once()

        self.assertEqual(first["feeds"][0]["new_hits"], 1)
        self.assertEqual(repeated["feeds"][0]["new_hits"], 0)
        self.assertEqual(changed["feeds"][0]["new_hits"], 1)
        hits = self.store.list_monitor_hits()
        self.assertEqual(len(hits), 2)
        self.assertEqual(len({hit["entry_sha256"] for hit in hits}), 2)

    def test_atom_nested_xhtml_content_is_extracted(self):
        entry = parse_feed(fixture("atom_nested.xml"))[0]

        self.assertIn("Nested public record content.", entry["summary"])
        self.assertIn("Amber archive keyword is present.", entry["summary"])
        self.assertEqual(entry["guid"], "tag:records.example.test,2026:item-two")

    def test_private_literal_and_mixed_dns_answers_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "public IP"):
            monitor.resolve_public_https("https://127.0.0.1/feed.xml")

        public = (2, 1, 6, "", ("8.8.8.8", 443))
        private = (2, 1, 6, "", ("10.0.0.8", 443))
        with patch("nexus.monitor.socket.getaddrinfo", return_value=[public, private]):
            with self.assertRaisesRegex(ValueError, "public IP"):
                monitor.resolve_public_https("https://feeds.example.test/feed.xml")

    def test_redirect_to_private_or_non_https_destination_is_blocked(self):
        real_request = monitor.request_feed_url

        def redirect_then_request(url):
            if url == "https://records.example.test/feed.xml":
                return 302, "http://127.0.0.1/private", b""
            return real_request(url)

        with patch(
            "nexus.monitor.request_feed_url",
            side_effect=redirect_then_request,
        ) as request, patch("nexus.monitor.socket.create_connection") as connect:
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                monitor.fetch_feed("https://records.example.test/feed.xml")

        self.assertEqual(request.call_args_list[1].args[0], "http://127.0.0.1/private")
        connect.assert_not_called()

    def test_relative_https_redirect_resolves_against_source(self):
        with patch(
            "nexus.monitor.request_feed_url",
            side_effect=[
                (302, "/feed-v2.xml", b""),
                (200, None, fixture("rss_initial.xml")),
            ],
        ) as request:
            body = monitor.fetch_feed("https://records.example.test/feed.xml")

        self.assertEqual(body, fixture("rss_initial.xml"))
        self.assertEqual(
            request.call_args_list[1].args[0],
            "https://records.example.test/feed-v2.xml",
        )


if __name__ == "__main__":
    unittest.main()
