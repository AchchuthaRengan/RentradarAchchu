import tempfile
import unittest
from pathlib import Path

from collectors.base import CollectorConfig
from collectors.facebook_manual import FacebookManualCollector
from collectors.manual_import import ManualImportCollector
from collectors.registry import DEFAULT_COLLECTORS, CollectorRegistry
from core.models import CollectorResult, ListingCandidate


class CollectorsContractTests(unittest.TestCase):
    def test_default_collectors_are_phase_5_manual_only(self):
        self.assertEqual(
            set(DEFAULT_COLLECTORS),
            {
                "rentradar",
                "manual_import",
                "facebook_manual",
                "nobroker",
                "housing",
                "magicbricks",
                "google_indexed",
            },
        )

    def test_all_manual_collectors_return_collector_result_with_candidates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manual_path = Path(temp_dir) / "manual.txt"
            facebook_path = Path(temp_dir) / "facebook.txt"
            block = """
---POST---
source_url: https://example.com/post
text:
Private room in fully furnished 3BHK Whitefield. Rent 19k.
---END---
"""
            manual_path.write_text(block, encoding="utf-8")
            facebook_path.write_text(block, encoding="utf-8")

            collectors = [
                ManualImportCollector(CollectorConfig(name="manual_import", path=str(manual_path))),
                FacebookManualCollector(
                    CollectorConfig(name="facebook_manual", path=str(facebook_path))
                ),
            ]
            results = [collector.collect() for collector in collectors]

        for result in results:
            self.assertIsInstance(result, CollectorResult)
            self.assertEqual(len(result.candidates), 1)
            self.assertIsInstance(result.candidates[0], ListingCandidate)
            self.assertTrue(result.finished_at)

    def test_registry_runs_enabled_collectors_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "manual.txt"
            path.write_text(
                """
---POST---
text:
Private room in Whitefield. Rent 19k.
---END---
""",
                encoding="utf-8",
            )
            registry = CollectorRegistry()
            results = registry.run_enabled(
                [
                    CollectorConfig(name="manual_import", path=str(path), enabled=True),
                    CollectorConfig(name="facebook_manual", path=str(path), enabled=False),
                ]
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source_name, "manual_import")

    def test_unknown_collector_config_is_ignored(self):
        registry = CollectorRegistry()

        self.assertEqual(
            registry.run_enabled([CollectorConfig(name="unknown", enabled=True)]),
            [],
        )


if __name__ == "__main__":
    unittest.main()
