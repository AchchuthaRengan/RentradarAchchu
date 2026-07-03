"""Authenticated RentRadar collector.

This collector uses a normal browser login with user-provided credentials.
It never bypasses CAPTCHA/MFA/bot checks, never saves browser auth state, and
only extracts visible listing card text from pages the user can access.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterable

from collectors.base import Collector, failed_result, successful_result
from core.dedupe import attach_external_key
from core.models import CollectorResult, ListingCandidate
from core.normalizer import normalize_whitespace


USERNAME_SELECTORS = (
    "input[name='email']",
    "input[name='username']",
    "input[type='email']",
    "input[autocomplete='username']",
)
PASSWORD_SELECTORS = (
    "input[type='password']",
    "input[name='password']",
    "input[autocomplete='current-password']",
)
SUBMIT_SELECTORS = (
    "button[type='submit']",
    "input[type='submit']",
    "button:has-text('Log in')",
    "button:has-text('Login')",
    "button:has-text('Sign in')",
)
LISTING_CARD_SELECTORS = (
    "[data-testid*='listing']",
    "[class*='listing']",
    "[class*='card']",
    "article",
)
CHALLENGE_PATTERNS = re.compile(
    r"captcha|mfa|multi[-\s]?factor|otp|one[-\s]?time password|bot check|verify you are human|access denied",
    re.IGNORECASE,
)


class RentRadarCollector(Collector):
    source_name = "rentradar"

    def collect(self) -> CollectorResult:
        username = _option(self.config.options, "username", "RENTRADAR_USERNAME")
        password = _option(self.config.options, "password", "RENTRADAR_PASSWORD")
        start_url = _option(self.config.options, "start_url", "RENTRADAR_START_URL")
        headless = _bool_option(self.config.options, "headless", "HEADLESS", default=True)
        timeout_ms = int(self.config.options.get("timeout_ms", 30000))
        artifacts_dir = Path(str(self.config.options.get("artifacts_dir", "artifacts")))
        playwright_factory = self.config.options.get("playwright_factory")

        if not start_url:
            return failed_result(self.source_name, "RENTRADAR_START_URL is required")
        if not username or not password:
            return failed_result(self.source_name, "RentRadar credentials are required")

        try:
            factory = playwright_factory or _load_playwright_factory()
        except RuntimeError as exc:
            return failed_result(self.source_name, str(exc))

        browser = None
        context = None
        try:
            with factory() as playwright:
                browser = playwright.chromium.launch(headless=headless)
                context = browser.new_context()
                page = context.new_page()
                page.goto(start_url, wait_until="domcontentloaded", timeout=timeout_ms)

                if _challenge_detected(page):
                    _save_artifacts(page, artifacts_dir, "rentradar_access_challenge")
                    return failed_result(
                        self.source_name,
                        "RentRadar access challenge detected; manual action required",
                    )

                _login_if_needed(page, username, password, timeout_ms)

                if _challenge_detected(page):
                    _save_artifacts(page, artifacts_dir, "rentradar_access_challenge")
                    return failed_result(
                        self.source_name,
                        "RentRadar access challenge detected; manual action required",
                    )

                candidates = extract_visible_listing_candidates(page)
                if not candidates:
                    _save_artifacts(page, artifacts_dir, "rentradar_selector_failure")
                    return failed_result(
                        self.source_name,
                        "RentRadar listing cards not found",
                    )
                return successful_result(self.source_name, candidates)
        except Exception as exc:
            if "page" in locals():
                _save_artifacts(locals()["page"], artifacts_dir, "rentradar_failure")
            return failed_result(self.source_name, _safe_runtime_error(exc))
        finally:
            if context is not None:
                _close_quietly(context)
            if browser is not None:
                _close_quietly(browser)


def extract_visible_listing_candidates(page: Any) -> list[ListingCandidate]:
    candidates: list[ListingCandidate] = []
    seen_texts: set[str] = set()
    for selector in LISTING_CARD_SELECTORS:
        locator = page.locator(selector)
        for index in range(_safe_count(locator)):
            card = locator.nth(index)
            if not _safe_is_visible(card):
                continue
            text = normalize_whitespace(_safe_inner_text(card))
            if not _looks_like_listing(text) or text in seen_texts:
                continue
            seen_texts.add(text)
            source_url = _first_href(card)
            candidates.append(
                attach_external_key(
                    ListingCandidate(
                        source=RentRadarCollector.source_name,
                        source_url=source_url,
                        raw_text=text,
                        description=text,
                        raw_payload={
                            "source_label": "RentRadar",
                            "raw_card_text": text,
                        },
                    )
                )
            )
    return candidates


def _login_if_needed(page: Any, username: str, password: str, timeout_ms: int) -> None:
    username_locator = _first_visible_locator(page, USERNAME_SELECTORS)
    password_locator = _first_visible_locator(page, PASSWORD_SELECTORS)
    if username_locator is None and password_locator is None:
        return
    if username_locator is None or password_locator is None:
        raise RuntimeError("RentRadar login form selector incomplete")

    username_locator.fill(username, timeout=timeout_ms)
    password_locator.fill(password, timeout=timeout_ms)
    submit = _first_visible_locator(page, SUBMIT_SELECTORS)
    if submit is None:
        raise RuntimeError("RentRadar login submit selector not found")
    submit.click(timeout=timeout_ms)
    try:
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)


def _first_visible_locator(page: Any, selectors: Iterable[str]) -> Any | None:
    for selector in selectors:
        locator = page.locator(selector)
        if _safe_count(locator) <= 0:
            continue
        candidate = locator.first
        if _safe_is_visible(candidate):
            return candidate
    return None


def _challenge_detected(page: Any) -> bool:
    try:
        text = page.locator("body").inner_text(timeout=2000)
    except Exception:
        try:
            text = page.content()
        except Exception:
            return False
    return bool(CHALLENGE_PATTERNS.search(text or ""))


def _save_artifacts(page: Any, artifacts_dir: Path, stem: str) -> None:
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = artifacts_dir / f"{stem}.png"
    html_path = artifacts_dir / f"{stem}.html"
    try:
        page.screenshot(path=str(screenshot_path), full_page=True)
    except Exception:
        pass
    try:
        html_path.write_text(_sanitize_html(page.content()), encoding="utf-8")
    except Exception:
        pass


def _sanitize_html(html: str) -> str:
    sanitized = re.sub(
        r"(<input[^>]+type=['\"]?password['\"]?[^>]+value=['\"])[^'\"]*(['\"])",
        r"\1[REDACTED]\2",
        html or "",
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"(Authorization|Cookie|Set-Cookie)(\s*[:=]\s*)([^<\n\r]+)",
        r"\1\2[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    return sanitized


def _looks_like_listing(text: str) -> bool:
    if len(text) < 20:
        return False
    return bool(
        re.search(r"\b(?:rent|rs|₹|\d+\s*k|bhk|room|flat|deposit)\b", text, re.IGNORECASE)
    )


def _first_href(card: Any) -> str | None:
    try:
        link = card.locator("a[href]").first
        href = link.get_attribute("href")
        return href or None
    except Exception:
        return None


def _safe_count(locator: Any) -> int:
    try:
        return int(locator.count())
    except Exception:
        return 0


def _safe_is_visible(locator: Any) -> bool:
    try:
        return bool(locator.is_visible())
    except Exception:
        return False


def _safe_inner_text(locator: Any) -> str:
    try:
        return locator.inner_text(timeout=2000)
    except Exception:
        return ""


def _safe_runtime_error(error: Exception) -> str:
    text = str(error)
    if not text:
        return "RentRadar collector failed"
    return text[:500]


def _close_quietly(resource: Any) -> None:
    try:
        resource.close()
    except Exception:
        pass


def _option(options: Any, option_name: str, env_name: str) -> str | None:
    value = options.get(option_name) if hasattr(options, "get") else None
    if value is None:
        value = os.environ.get(env_name)
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _bool_option(options: Any, option_name: str, env_name: str, *, default: bool) -> bool:
    value = options.get(option_name) if hasattr(options, "get") else None
    if value is None:
        value = os.environ.get(env_name)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _load_playwright_factory() -> Any:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required for RentRadar collector") from exc
    return sync_playwright
