import tempfile
import unittest
from pathlib import Path

from collectors.base import CollectorConfig
from collectors.facebook_manual import FacebookManualCollector
from collectors.manual_import import ManualImportCollector, parse_manual_posts
from core.models import CollectorResult, ListingCandidate, RunStatus


class ManualImportTests(unittest.TestCase):
    def test_parse_multiple_posts(self):
        content = """
---POST---
source_url: https://example.com/one
text:
Private room available in fully furnished 3BHK Whitefield.
Rent 19k, deposit 60k.
---END---
---POST---
source_url: https://example.com/two
text:
Fully furnished 1BHK near Hoodi. Rent 20k, deposit 60k.
---END---
"""

        candidates, errors = parse_manual_posts(content)

        self.assertEqual(errors, [])
        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates[0].source_url, "https://example.com/one")
        self.assertEqual(candidates[1].source_url, "https://example.com/two")
        self.assertTrue(candidates[0].external_key)

    def test_missing_source_url_is_allowed_and_deterministic(self):
        content = """
---POST---
source_url:
text:
Private room in fully furnished 3BHK Whitefield. Rent 19k, deposit 60k.
---END---
"""

        first, first_errors = parse_manual_posts(content)
        second, second_errors = parse_manual_posts(content)

        self.assertEqual(first_errors, [])
        self.assertEqual(second_errors, [])
        self.assertIsNone(first[0].source_url)
        self.assertEqual(first[0].external_key, second[0].external_key)

    def test_bad_block_skips_safely(self):
        content = """
---POST---
source_url: https://example.com/bad
---END---
---POST---
text:
Private room in Whitefield. Rent 19k.
---END---
"""

        candidates, errors = parse_manual_posts(content)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("Skipped post 1", errors[0])

    def test_preserves_raw_post_text(self):
        content = """
---POST---
source_url: https://example.com/raw
text:
Private room with cook and maid.
---END---
"""

        candidates, _ = parse_manual_posts(content)

        self.assertIn("source_url: https://example.com/raw", candidates[0].raw_payload["raw_post_text"])
        self.assertEqual(candidates[0].raw_payload["source_label"], "Generic Manual Import")

    def test_manual_import_collector_reads_configured_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "manual_posts.txt"
            path.write_text(
                """
---POST---
source_url: https://example.com/manual
text:
Fully furnished 1BHK near Hoodi. Rent 20k.
---END---
""",
                encoding="utf-8",
            )

            collector = ManualImportCollector(
                CollectorConfig(name="manual_import", path=str(path))
            )
            result = collector.collect()

        self.assertIsInstance(result, CollectorResult)
        self.assertEqual(result.source_name, "manual_import")
        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.candidates), 1)
        self.assertIsInstance(result.candidates[0], ListingCandidate)

    def test_facebook_manual_source_label_is_correct(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "facebook_posts.txt"
            path.write_text(
                """
---POST---
source_url: https://facebook.com/example-post
text:
Flatmate replacement in fully furnished 3BHK Whitefield. Rent 19k.
---END---
""",
                encoding="utf-8",
            )

            collector = FacebookManualCollector(
                CollectorConfig(name="facebook_manual", path=str(path))
            )
            result = collector.collect()

        self.assertEqual(result.source_name, "facebook_manual")
        self.assertEqual(result.candidates[0].source, "facebook_manual")
        self.assertEqual(
            result.candidates[0].raw_payload["source_label"],
            "Facebook Manual Import",
        )

    def test_missing_default_file_returns_empty_success(self):
        collector = ManualImportCollector(
            CollectorConfig(name="manual_import", path="does-not-exist.txt")
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(result.candidates, [])
        self.assertEqual(result.errors, [])


if __name__ == "__main__":
    unittest.main()
