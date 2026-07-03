import unittest

from collectors.base import Collector, CollectorConfig, successful_result
from collectors.registry import CollectorRegistry
from core.models import ListingCandidate, RunStatus


class FailingCollector(Collector):
    source_name = "failing"

    def collect(self):
        raise RuntimeError("boom secret-looking-token")


class WorkingCollector(Collector):
    source_name = "working"

    def collect(self):
        return successful_result(
            self.source_name,
            [ListingCandidate(source=self.source_name, raw_text="Rent 19k Whitefield")],
        )


class SourceFailureIsolationTests(unittest.TestCase):
    def test_one_source_failure_does_not_stop_other_sources(self):
        registry = CollectorRegistry(
            {
                "failing": FailingCollector,
                "working": WorkingCollector,
            }
        )

        results = registry.run_enabled(
            [
                CollectorConfig(name="failing"),
                CollectorConfig(name="working"),
            ]
        )

        self.assertEqual(len(results), 2)
        failed = results[0]
        worked = results[1]
        self.assertEqual(failed.source_name, "failing")
        self.assertEqual(failed.status, RunStatus.FAILED)
        self.assertIn("boom", failed.errors[0])
        self.assertEqual(worked.source_name, "working")
        self.assertEqual(worked.status, RunStatus.SUCCESS)
        self.assertEqual(len(worked.candidates), 1)

    def test_disabled_failing_source_does_not_run(self):
        registry = CollectorRegistry(
            {
                "failing": FailingCollector,
                "working": WorkingCollector,
            }
        )

        results = registry.run_enabled(
            [
                CollectorConfig(name="failing", enabled=False),
                CollectorConfig(name="working", enabled=True),
            ]
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source_name, "working")


if __name__ == "__main__":
    unittest.main()
