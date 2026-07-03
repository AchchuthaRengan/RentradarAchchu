import tempfile
import unittest
from pathlib import Path

from collectors.base import CollectorConfig
from collectors.google_indexed import (
    GoogleIndexedCollector,
    build_google_search_url,
    extract_indexed_candidates,
)
from collectors.housing import HousingCollector, build_focused_search_urls as housing_urls
from collectors.magicbricks import MagicBricksCollector, build_focused_search_urls as magic_urls
from core.models import RunStatus
from jobs.collect_and_telegram import default_collector_configs, fallback_collector_configs
from test_nobroker import FakeLocator, FakePage, FakePlaywrightFactory, listing_card


class FallbackCollectorTests(unittest.TestCase):
    def test_fallback_configs_are_disabled_by_default_and_not_in_frequent_run(self):
        fallback = fallback_collector_configs()
        frequent_names = [config.name for config in default_collector_configs()]

        self.assertEqual([config.name for config in fallback], ["housing", "magicbricks", "google_indexed"])
        self.assertTrue(all(not config.enabled for config in fallback))
        self.assertEqual([config.frequency_minutes for config in fallback], [240, 240, 1440])
        self.assertNotIn("housing", frequent_names)
        self.assertNotIn("magicbricks", frequent_names)
        self.assertNotIn("google_indexed", frequent_names)

    def test_housing_and_magicbricks_urls_are_focused(self):
        housing = housing_urls()
        magic = magic_urls()

        self.assertTrue(any("Whitefield" in url for url in housing))
        self.assertTrue(all("20000" in url for url in housing))
        self.assertTrue(all("fully-furnished" in url for url in housing))
        self.assertTrue(any("Whitefield" in url for url in magic))
        self.assertTrue(all("budgetMax=20000" in url for url in magic))
        self.assertTrue(all("furnished=Furnished" in url for url in magic))

    def test_housing_collects_fallback_candidates(self):
        page = FakePage(
            locators={
                "[data-testid*='property-card']": FakeLocator(
                    [
                        listing_card(
                            "Fully furnished 1 BHK flat in Whitefield. Rent Rs 20000, deposit 60000."
                        ),
                        listing_card("PG room in Whitefield. Rent 10000."),
                    ]
                )
            },
            body_text="Housing results",
        )
        collector = HousingCollector(
            CollectorConfig(
                name="housing",
                options={
                    "search_urls": ["https://housing.example/focused"],
                    "playwright_factory": FakePlaywrightFactory(page),
                },
            )
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.candidates[0].source, "housing")
        self.assertEqual(result.candidates[0].raw_payload["source_label"], "Housing Focused Fallback")

    def test_magicbricks_collects_fallback_candidates(self):
        page = FakePage(
            locators={
                "[class*='mb-srp__card']": FakeLocator(
                    [
                        listing_card(
                            "Furnished 1 BHK flat in Hoodi. Rent Rs 20000, deposit 60000."
                        ),
                        listing_card("Resale apartment in Hoodi. Rent 20000."),
                    ]
                )
            },
            body_text="MagicBricks results",
        )
        collector = MagicBricksCollector(
            CollectorConfig(
                name="magicbricks",
                options={
                    "search_urls": ["https://magicbricks.example/focused"],
                    "playwright_factory": FakePlaywrightFactory(page),
                },
            )
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.candidates[0].source, "magicbricks")
        self.assertEqual(result.candidates[0].raw_payload["source_label"], "MagicBricks Focused Fallback")

    def test_housing_block_saves_sanitized_artifacts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            page = FakePage(
                body_text="Access denied. Verify you are human.",
                html="<html>Cookie: housing-secret</html>",
            )
            collector = HousingCollector(
                CollectorConfig(
                    name="housing",
                    options={
                        "search_urls": ["https://housing.example/focused"],
                        "playwright_factory": FakePlaywrightFactory(page),
                        "artifacts_dir": temp_dir,
                    },
                )
            )

            result = collector.collect()

            self.assertEqual(result.status, RunStatus.FAILED)
            self.assertTrue((Path(temp_dir) / "housing_blocked.html").exists())
            html = (Path(temp_dir) / "housing_blocked.html").read_text(encoding="utf-8")
            self.assertNotIn("housing-secret", html)
            self.assertIn("[REDACTED]", html)

    def test_magicbricks_block_saves_sanitized_artifacts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            page = FakePage(
                body_text="Blocked for unusual traffic.",
                html="<html>Set-Cookie: magic-secret</html>",
            )
            collector = MagicBricksCollector(
                CollectorConfig(
                    name="magicbricks",
                    options={
                        "search_urls": ["https://magicbricks.example/focused"],
                        "playwright_factory": FakePlaywrightFactory(page),
                        "artifacts_dir": temp_dir,
                    },
                )
            )

            result = collector.collect()

            self.assertEqual(result.status, RunStatus.FAILED)
            self.assertTrue((Path(temp_dir) / "magicbricks_blocked.html").exists())
            html = (Path(temp_dir) / "magicbricks_blocked.html").read_text(encoding="utf-8")
            self.assertNotIn("magic-secret", html)
            self.assertIn("[REDACTED]", html)

    def test_google_search_url_is_high_intent_and_domain_scoped(self):
        url = build_google_search_url("fully furnished 1BHK Whitefield rent 20000")

        self.assertIn("fully+furnished+1BHK+Whitefield+rent+20000", url)
        self.assertIn("site%3Ahousing.com", url)
        self.assertIn("site%3Amagicbricks.com", url)
        self.assertIn("site%3Anobroker.in", url)

    def test_google_extracts_allowed_indexed_candidates(self):
        html = """
<a href="/url?q=https%3A%2F%2Fhousing.com%2Flisting-1&sa=U">
Fully furnished 1BHK Whitefield rent 20000</a>
<span>Deposit 60000 peaceful flat</span>
<a href="/url?q=https%3A%2F%2Fjunk.example%2Flisting&sa=U">Junk rent 10000 Whitefield</a>
"""

        candidates = extract_indexed_candidates(html, query="q")

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].source, "google_indexed")
        self.assertEqual(candidates[0].source_url, "https://housing.com/listing-1")
        self.assertEqual(candidates[0].raw_payload["source_label"], "Google Indexed Daily Sweep")

    def test_google_collector_blocks_on_challenge(self):
        def transport(url, headers, timeout):
            return 200, "Our systems have detected unusual traffic captcha"

        collector = GoogleIndexedCollector(
            CollectorConfig(
                name="google_indexed",
                options={"transport": transport, "queries": ["q"]},
            )
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertIn("blocked or challenged", result.errors[0])

    def test_google_collector_returns_candidates_with_mock_transport(self):
        def transport(url, headers, timeout):
            return (
                200,
                """
<a href="/url?q=https%3A%2F%2Fnobroker.in%2Fproperty%2F123&sa=U">
Private room fully furnished 3BHK Whitefield rent 19000</a>
<span>Deposit 60000 near ITPL</span>
""",
            )

        collector = GoogleIndexedCollector(
            CollectorConfig(
                name="google_indexed",
                options={"transport": transport, "queries": ["q"], "max_results": 5},
            )
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.candidates[0].source_url, "https://nobroker.in/property/123")


if __name__ == "__main__":
    unittest.main()
