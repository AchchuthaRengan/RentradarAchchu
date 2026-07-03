import tempfile
import unittest
from pathlib import Path

from collectors.base import CollectorConfig
from collectors.rentradar import (
    RentRadarCollector,
    _sanitize_html,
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
        self.filled_values = []
        self.clicked = False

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

    def fill(self, value, timeout=None):
        self.filled_values.append(value)

    def click(self, timeout=None):
        self.clicked = True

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
        self.closed = False

    def new_page(self):
        return self.page

    def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, page):
        self.context = FakeContext(page)
        self.closed = False

    def new_context(self):
        return self.context

    def close(self):
        self.closed = True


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


def listing_card(text, href="https://rentradar.example/listing/1"):
    return FakeLocator(text=text, visible=True, href=href)


class RentRadarCollectorTests(unittest.TestCase):
    def test_extract_visible_listing_cards_to_candidates(self):
        page = FakePage(
            locators={
                "[data-testid*='listing']": FakeLocator(
                    [
                        listing_card(
                            "Private room in fully furnished 3BHK Whitefield. Rent 19k, deposit 60k."
                        ),
                        FakeLocator(text="tiny", visible=True),
                    ]
                )
            }
        )

        candidates = extract_visible_listing_candidates(page)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].source, "rentradar")
        self.assertEqual(candidates[0].source_url, "https://rentradar.example/listing/1")
        self.assertTrue(candidates[0].external_key)
        self.assertIn("raw_card_text", candidates[0].raw_payload)

    def test_collect_logs_in_and_returns_candidates_without_leaking_credentials(self):
        username = FakeLocator(visible=True)
        password = FakeLocator(visible=True)
        submit = FakeLocator(visible=True)
        page = FakePage(
            locators={
                "input[name='email']": FakeLocator([username]),
                "input[type='password']": FakeLocator([password]),
                "button[type='submit']": FakeLocator([submit]),
                "[data-testid*='listing']": FakeLocator(
                    [
                        listing_card(
                            "Private room in fully furnished 3BHK Whitefield. Rent 19k, deposit 60k."
                        )
                    ]
                ),
            },
            body_text="RentRadar listings",
        )
        collector = RentRadarCollector(
            CollectorConfig(
                name="rentradar",
                options={
                    "username": "rent-user-secret",
                    "password": "rent-pass-secret",
                    "start_url": "https://rentradar.example",
                    "playwright_factory": FakePlaywrightFactory(page),
                    "headless": True,
                },
            )
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(username.filled_values, ["rent-user-secret"])
        self.assertEqual(password.filled_values, ["rent-pass-secret"])
        self.assertTrue(submit.clicked)
        self.assertEqual(result.errors, [])

    def test_missing_settings_fail_diagnosably_without_secret_values(self):
        collector = RentRadarCollector(
            CollectorConfig(
                name="rentradar",
                options={
                    "username": "rent-user-secret",
                    "password": "rent-pass-secret",
                },
            )
        )

        result = collector.collect()

        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertIn("RENTRADAR_START_URL", result.errors[0])
        self.assertNotIn("rent-user-secret", result.errors[0])
        self.assertNotIn("rent-pass-secret", result.errors[0])

    def test_access_challenge_saves_artifacts_and_stops(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            page = FakePage(
                body_text="Please complete captcha to verify you are human",
                html=(
                    "<html><input type=\"password\" value=\"rent-pass-secret\">"
                    "Cookie: session-secret</html>"
                ),
            )
            collector = RentRadarCollector(
                CollectorConfig(
                    name="rentradar",
                    options={
                        "username": "rent-user-secret",
                        "password": "rent-pass-secret",
                        "start_url": "https://rentradar.example",
                        "playwright_factory": FakePlaywrightFactory(page),
                        "artifacts_dir": temp_dir,
                    },
                )
            )

            result = collector.collect()
            html_path = Path(temp_dir) / "rentradar_access_challenge.html"
            png_path = Path(temp_dir) / "rentradar_access_challenge.png"

            self.assertEqual(result.status, RunStatus.FAILED)
            self.assertIn("access challenge", result.errors[0])
            self.assertTrue(html_path.exists())
            self.assertTrue(png_path.exists())
            html = html_path.read_text(encoding="utf-8")
            self.assertNotIn("rent-pass-secret", html)
            self.assertNotIn("session-secret", html)
            self.assertIn("[REDACTED]", html)

    def test_selector_failure_saves_artifacts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            page = FakePage(body_text="RentRadar listings loaded", html="<html>No cards</html>")
            collector = RentRadarCollector(
                CollectorConfig(
                    name="rentradar",
                    options={
                        "username": "rent-user-secret",
                        "password": "rent-pass-secret",
                        "start_url": "https://rentradar.example",
                        "playwright_factory": FakePlaywrightFactory(page),
                        "artifacts_dir": temp_dir,
                    },
                )
            )

            result = collector.collect()

            self.assertEqual(result.status, RunStatus.FAILED)
            self.assertIn("listing cards not found", result.errors[0])
            self.assertTrue((Path(temp_dir) / "rentradar_selector_failure.html").exists())
            self.assertTrue((Path(temp_dir) / "rentradar_selector_failure.png").exists())

    def test_default_configs_include_rentradar_only_for_live_enabled_settings(self):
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

        self.assertEqual(default_collector_configs(live)[0].name, "rentradar")
        self.assertNotIn("rentradar", [config.name for config in default_collector_configs(dry)])

    def test_sanitize_html_redacts_sensitive_values(self):
        html = "<input type='password' value='secret'> Authorization: bearer-token"

        sanitized = _sanitize_html(html)

        self.assertNotIn("secret", sanitized)
        self.assertNotIn("bearer-token", sanitized)
        self.assertEqual(sanitized.count("[REDACTED]"), 2)


if __name__ == "__main__":
    unittest.main()
