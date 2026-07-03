"""Focused NoBroker collector.

This collector is intentionally narrow: it opens focused search URLs for the
Whitefield/ITPL corridor, extracts visible listing-card text, and stops safely
if the portal blocks automated access. It does not rotate proxies or evade bot
checks.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from collectors.base import Collector, failed_result, successful_result
from core.dedupe import attach_external_key
from core.models import CollectorResult, ListingCandidate
from core.normalizer import normalize_whitespace


FOCUSED_AREAS = (
    "Whitefield",
    "ITPL",
    "Pattandur Agrahara",
    "Nallurhalli",
    "Kundalahalli",
    "Hoodi",
    "Kadugodi",
)
LISTING_CARD_SELECTORS = (
    "[data-testid*='property-card']",
    "[id*='property-card']",
    "[class*='card']",
    "[class*='property']",
    "article",
)
BLOCK_PATTERNS = re.compile(
    r"captcha|verify you are human|access denied|unusual traffic|blocked|bot check|too many requests",
    re.IGNORECASE,
)
NOBROKER_BASE_URL = "https://www.nobroker.in"


class NoBrokerCollector(Collector):
    source_name = "nobroker"

    def collect(self) -> CollectorResult:
        headless = _bool_option(self.config.options, "headless", "HEADLESS", default=True)
        timeout_ms = int(self.config.options.get("timeout_ms", 30000))
        artifacts_dir = Path(str(self.config.options.get("artifacts_dir", "artifacts")))
        max_cards = int(self.config.options.get("max_cards", 30))
        search_urls = list(self.config.options.get("search_urls") or build_focused_search_urls())
        playwright_factory = self.config.options.get("playwright_factory")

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
                candidates: list[ListingCandidate] = []
                for url in search_urls:
                    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                    _settle_page(page, timeout_ms)
                    if _blocked(page):
                        _save_artifacts(page, artifacts_dir, "nobroker_blocked")
                        return failed_result(
                            self.source_name,
                            "NoBroker blocked or challenged automated access",
                        )
                    candidates.extend(extract_visible_listing_candidates(page))
                    candidates = _dedupe_candidates(candidates)
                    if len(candidates) >= max_cards:
                        break

                candidates = candidates[:max_cards]
                if not candidates:
                    _save_artifacts(page, artifacts_dir, "nobroker_selector_failure")
                    return failed_result(self.source_name, "NoBroker listing cards not found")
                return successful_result(self.source_name, candidates)
        except Exception as exc:
            if "page" in locals():
                _save_artifacts(locals()["page"], artifacts_dir, "nobroker_failure")
            return failed_result(self.source_name, _safe_runtime_error(exc))
        finally:
            if context is not None:
                _close_quietly(context)
            if browser is not None:
                _close_quietly(browser)


def build_focused_search_urls(areas: tuple[str, ...] = FOCUSED_AREAS) -> list[str]:
    urls: list[str] = []
    for area in areas:
        query = urlencode(
            {
                "searchParam": area,
                "rent": "0,20000",
                "furnishing": "FULLY_FURNISHED",
                "type": "BHK1,BHK3,BHK4",
                "radius": "2.0",
            }
        )
        urls.append(f"{NOBROKER_BASE_URL}/property/rent/bangalore/{quote(area)}?{query}")
    return urls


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
            if not _looks_like_useful_listing(text) or text in seen_texts:
                continue
            seen_texts.add(text)
            candidates.append(
                attach_external_key(
                    ListingCandidate(
                        source=NoBrokerCollector.source_name,
                        source_url=_first_href(card),
                        raw_text=text,
                        description=text,
                        raw_payload={
                            "source_label": "NoBroker Focused",
                            "raw_card_text": text,
                        },
                    )
                )
            )
    return candidates


def _looks_like_useful_listing(text: str) -> bool:
    if len(text) < 20:
        return False
    lower = text.lower()
    has_target_area = any(area.lower() in lower for area in FOCUSED_AREAS)
    has_listing_signal = bool(
        re.search(r"\b(?:rent|rs|₹|\d+\s*k|bhk|room|flat|deposit)\b", text, re.IGNORECASE)
    )
    has_bad_signal = bool(re.search(r"\b(?:pg|hostel)\b", text, re.IGNORECASE))
    return has_target_area and has_listing_signal and not has_bad_signal


def _blocked(page: Any) -> bool:
    try:
        text = page.locator("body").inner_text(timeout=2000)
    except Exception:
        try:
            text = page.content()
        except Exception:
            return False
    return bool(BLOCK_PATTERNS.search(text or ""))


def _settle_page(page: Any, timeout_ms: int) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        try:
            page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
        except Exception:
            pass


def _save_artifacts(page: Any, artifacts_dir: Path, stem: str) -> None:
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(artifacts_dir / f"{stem}.png"), full_page=True)
    except Exception:
        pass
    try:
        (artifacts_dir / f"{stem}.html").write_text(_sanitize_html(page.content()), encoding="utf-8")
    except Exception:
        pass


def _sanitize_html(html: str) -> str:
    sanitized = re.sub(
        r"(Authorization|Cookie|Set-Cookie)(\s*[:=]\s*)([^<\n\r]+)",
        r"\1\2[REDACTED]",
        html or "",
        flags=re.IGNORECASE,
    )
    return sanitized


def _dedupe_candidates(candidates: list[ListingCandidate]) -> list[ListingCandidate]:
    seen: set[str] = set()
    deduped: list[ListingCandidate] = []
    for candidate in candidates:
        key = candidate.external_key or candidate.raw_text
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


def _first_href(card: Any) -> str | None:
    try:
        link = card.locator("a[href]").first
        return link.get_attribute("href") or None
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
    return (text or "NoBroker collector failed")[:500]


def _close_quietly(resource: Any) -> None:
    try:
        resource.close()
    except Exception:
        pass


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
        raise RuntimeError("Playwright is required for NoBroker collector") from exc
    return sync_playwright
