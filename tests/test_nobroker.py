import tempfile
import unittest
from pathlib import Path

from collectors.base import CollectorConfig
from collectors.nobroker import (
    FOCUSED_AREAS,
    NoBrokerCollector,
    _sanitize_html,
    build_focused_search_urls,
    extract_visible_listing_candidates,
)
from core.models import RunStatus
from core.settings import Settings
from jobs.collect_and_telegram import default_collector_configs


class FakeLocator:
    def __init__(self, items=None, *, text="", visible=True, href=None):
        self.items = list(items or [])
        self.text = text
        self.visible = visible
        self.href = href

    @property
    def first(self):
        return self.nth(0)

    def count(self):
        return len(self.items) if self.items else (1 if self.visible or self.text or self.href else 0)

    def nth(self, index):
        if self.items:
            return self.items[index]
        if index == 0:
            return self
        raise IndexError(index)

    def is_visible(self):
        return self.visible

    def inner_text(self, timeout=None):
        return self.text

    def locator(self, selector):
        if selector == "a[href]" and self.href:
            return FakeLocator([FakeLocator(href=self.href)])
        return FakeLocator([])

    def get_attribute(self, name):
        if name == "href":
            return self.href
        return None


class FakePage:
    def __init__(self, locators=None, *, body_text="", html="<html></html>"):
        self.locators = dict(locators or {})
        self.body_text = body_text
        self.html = html
        self.visited = []
        self.waited = []
        self.screenshot_paths = []

    def locator(self, selector):
        if selector == "body":
            return FakeLocator(text=self.body_text, visible=True)
        return self.locators.get(selector, FakeLocator([]))

    def goto(self, url, wait_until=None, timeout=None):
        self.visited.append(url)

    def wait_for_load_state(self, state, timeout=None):
        self.waited.append(state)

    def content(self):
        return self.html

    def screenshot(self, path, full_page=True):
        self.screenshot_paths.append(path)
        Path(path).write_bytes(b"fake-png")


class FakeContext:
    def __init__(self, page):
        self.page = page

    def new_page(self):
        return self.page

    def close(self):
        pass


class FakeBrowser:
    def __init__(self, page):
        self.page = page

    def new_context(self):
        return FakeContext(self.page)

    def close(self):
        pass


class FakeChromium:
    def __init__(self, page):
        self.page = page
        self.launch_args = []

    def launch(self, **kwargs):
        self.launch_args.append(kwargs)
        return FakeBrowser(self.page)


class FakePlaywright:
    def __init__(self, page):
        self.chromium = FakeChromium(page)


class FakePlaywrightFactory:
    def __init__(self, page):
        self.page = page

    def __call__(self):
        return self

    def __enter__(self):
        return FakePlaywright(self.page)

    def __exit__(self, exc_type, exc, tb):
        return False


def listing_card(text, href="https://www.nobroker.in/property/123"):
    return FakeLocator(text=text, visible=True, href=href)


class NoBrokerCollectorTests(unittest.TestCase):
    def test_focused_search_urls_are_area_and_filter_limited(self):
        urls = build_focused_search_urls()

        self.assertEqual(len(urls), len(FOCUSED_AREAS))
        self.assertTrue(all("rent=0%2C20000" in url for url in urls))
        self.assertTrue(all("FULLY_FURNISHED" in url for url in urls))
        self.assertTrue(all("BHK1%2CBHK3%2CBHK4" in url for url in urls))
        self.assertTrue(any("Whitefield" in url for url in urls))

    def test_extract_visible_listing_candidates_filters_noise_and_pg(self):
        page = FakePage(
            locators={
                "[data-testid*='property-card']": FakeLocator(
                    [
                        listing_card(
                            "Fully furnished 1 BHK flat in Whitefield. Rent Rs 20000, deposit 60000."
                        ),
                        listing_card("PG room in Whitefield. Rent 10000."),
                        listing_card("Tiny"),
                    ]
                )
            }
        )

        candidates = extract_visible_listing_candidates(page)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].source, "nobroker")
        self.assertEqual(candidates[0].source_url, "https://www.nobroker.in/property/123")
        self.assertTrue(candidates[0].external_key)
        self.assertEqual(candidates[0].raw_payload["source_label"], "NoBroker Focused")

    def test_collect_returns_candidates_from_focused_urls(self):
        page = FakePage(
            locators={
                "[data-testid*='property-card']": FakeLocator(
                    [
                        listing_card(
                            "Fully furnished 1 BHK flat in Hoodi. Rent Rs 20000, deposit 60000."
                        )
                    ]
                )
            },
            body_text="NoBroker results",
        )
        collector = NoBrokerCollector(
            CollectorConfig(
                name="nobroker",
                options={
                    "search_urls": ["https://www.nobroker.in/focused"],
                    "playwright_factory": FakePlaywrightFactory(page),
                    "max_cards": 5,
                    "headless": True,
                },
            )
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(page.visited, ["https://www.nobroker.in/focused"])

    def test_blocked_access_saves_artifacts_and_returns_failure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            page = FakePage(
                body_text="Access denied. Verify you are human.",
                html="<html>Cookie: secret-cookie</html>",
            )
            collector = NoBrokerCollector(
                CollectorConfig(
                    name="nobroker",
                    options={
                        "search_urls": ["https://www.nobroker.in/focused"],
                        "playwright_factory": FakePlaywrightFactory(page),
                        "artifacts_dir": temp_dir,
                    },
                )
            )

            result = collector.collect()

            self.assertEqual(result.status, RunStatus.FAILED)
            self.assertIn("blocked or challenged", result.errors[0])
            self.assertTrue((Path(temp_dir) / "nobroker_blocked.html").exists())
            self.assertTrue((Path(temp_dir) / "nobroker_blocked.png").exists())
            html = (Path(temp_dir) / "nobroker_blocked.html").read_text(encoding="utf-8")
            self.assertNotIn("secret-cookie", html)
            self.assertIn("[REDACTED]", html)

    def test_selector_failure_saves_artifacts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            page = FakePage(body_text="NoBroker results", html="<html>No cards</html>")
            collector = NoBrokerCollector(
                CollectorConfig(
                    name="nobroker",
                    options={
                        "search_urls": ["https://www.nobroker.in/focused"],
                        "playwright_factory": FakePlaywrightFactory(page),
                        "artifacts_dir": temp_dir,
                    },
                )
            )

            result = collector.collect()

            self.assertEqual(result.status, RunStatus.FAILED)
            self.assertIn("listing cards not found", result.errors[0])
            self.assertTrue((Path(temp_dir) / "nobroker_selector_failure.html").exists())

    def test_default_live_configs_include_low_frequency_nobroker_but_dry_run_excludes_it(self):
        live = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role",
            telegram_bot_token="telegram-token",
            telegram_chat_id="chat-id",
            rentradar_username="rent-user",
            rentradar_password="rent-pass",
            rentradar_start_url="https://rentradar.example",
            dry_run=False,
        )
        dry = Settings(
            supabase_url=None,
            supabase_service_role_key=None,
            telegram_bot_token=None,
            telegram_chat_id=None,
            rentradar_username=None,
            rentradar_password=None,
            dry_run=True,
        )

        live_configs = default_collector_configs(live)
        nobroker_config = [config for config in live_configs if config.name == "nobroker"][0]

        self.assertEqual(nobroker_config.mode, "focused")
        self.assertEqual(nobroker_config.frequency_minutes, 60)
        self.assertNotIn("nobroker", [config.name for config in default_collector_configs(dry)])

    def test_sanitize_html_redacts_headers(self):
        html = "<html>Authorization: bearer-token\nSet-Cookie: session-token</html>"

        sanitized = _sanitize_html(html)

        self.assertNotIn("bearer-token", sanitized)
        self.assertNotIn("session-token", sanitized)
        self.assertEqual(sanitized.count("[REDACTED]"), 2)


if __name__ == "__main__":
    unittest.main()
