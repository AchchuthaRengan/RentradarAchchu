"""Google indexed daily sweep collector.

This is a low-frequency fallback source. It builds high-intent Google search
URLs, reads only public result snippets/links, and fails if Google blocks or
challenges the request. It does not use proxies or bot-evasion behavior.
"""

from __future__ import annotations

import html
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping, Tuple

from collectors.base import Collector, failed_result, successful_result
from core.dedupe import attach_external_key
from core.models import CollectorResult, ListingCandidate
from core.normalizer import normalize_whitespace


GOOGLE_SEARCH_URL = "https://www.google.com/search"
QUERY_TARGETS = (
    "fully furnished 1BHK Whitefield rent 20000",
    "fully furnished 1BHK Hoodi rent 20000",
    "private room fully furnished 3BHK Whitefield rent 20000",
    "flatmate replacement Prestige Shantiniketan rent 20000",
)
ALLOWED_RESULT_DOMAINS = (
    "housing.com",
    "magicbricks.com",
    "nobroker.in",
    "rentradar",
)
BLOCK_PATTERNS = re.compile(
    r"captcha|unusual traffic|verify you are human|blocked|our systems have detected",
    re.IGNORECASE,
)
RESULT_RE = re.compile(
    r"<a[^>]+href=\"(?P<href>[^\"]+)\"[^>]*>(?P<title>.*?)</a>(?P<tail>.{0,500})",
    re.IGNORECASE | re.DOTALL,
)


HttpTransport = Callable[[str, Mapping[str, str], float], Tuple[int, str]]


class GoogleIndexedCollector(Collector):
    source_name = "google_indexed"

    def collect(self) -> CollectorResult:
        timeout = float(self.config.options.get("timeout", 20))
        max_results = int(self.config.options.get("max_results", 20))
        queries = list(self.config.options.get("queries") or QUERY_TARGETS)
        transport = self.config.options.get("transport") or _urllib_transport

        candidates: list[ListingCandidate] = []
        try:
            for query in queries:
                url = build_google_search_url(query)
                status, body = transport(url, _headers(), timeout)
                if status < 200 or status >= 300:
                    return failed_result(self.source_name, f"Google indexed sweep HTTP {status}")
                if BLOCK_PATTERNS.search(body or ""):
                    return failed_result(self.source_name, "Google indexed sweep blocked or challenged")
                candidates.extend(extract_indexed_candidates(body, query=query))
                candidates = _dedupe_candidates(candidates)
                if len(candidates) >= max_results:
                    break
        except Exception as exc:
            return failed_result(self.source_name, _safe_runtime_error(exc))

        return successful_result(self.source_name, candidates[:max_results])


def build_google_search_url(query: str) -> str:
    scoped_query = (
        f"{query} (site:housing.com OR site:magicbricks.com OR site:nobroker.in OR rentradar)"
    )
    return f"{GOOGLE_SEARCH_URL}?{urllib.parse.urlencode({'q': scoped_query, 'num': '10'})}"


def extract_indexed_candidates(html_text: str, *, query: str) -> list[ListingCandidate]:
    candidates: list[ListingCandidate] = []
    for match in RESULT_RE.finditer(html_text or ""):
        href = _extract_result_url(html.unescape(match.group("href")))
        if not href or not _allowed_domain(href):
            continue
        title = _strip_html(match.group("title"))
        snippet = _strip_html(match.group("tail"))
        text = normalize_whitespace(f"{title} {snippet}")
        if not _looks_like_indexed_listing(text):
            continue
        candidates.append(
            attach_external_key(
                ListingCandidate(
                    source=GoogleIndexedCollector.source_name,
                    source_url=href,
                    raw_text=text,
                    title=title or None,
                    description=text,
                    raw_payload={
                        "source_label": "Google Indexed Daily Sweep",
                        "query": query,
                    },
                )
            )
        )
    return _dedupe_candidates(candidates)


def _extract_result_url(href: str) -> str | None:
    if href.startswith("/url?"):
        parsed = urllib.parse.urlparse(href)
        query = urllib.parse.parse_qs(parsed.query)
        href = query.get("q", [None])[0]
    if not href or not href.startswith(("http://", "https://")):
        return None
    return href


def _allowed_domain(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(domain in host or domain in url.lower() for domain in ALLOWED_RESULT_DOMAINS)


def _looks_like_indexed_listing(text: str) -> bool:
    lower = text.lower()
    has_area = any(area in lower for area in ("whitefield", "itpl", "hoodi", "kadugodi", "kundalahalli"))
    has_listing_signal = bool(re.search(r"\b(?:rent|rs|₹|\d+\s*k|bhk|room|flat|deposit)\b", text, re.IGNORECASE))
    has_bad_signal = bool(re.search(r"\b(?:pg|hostel|sale|resale)\b", text, re.IGNORECASE))
    return has_area and has_listing_signal and not has_bad_signal


def _strip_html(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return normalize_whitespace(html.unescape(text))


def _dedupe_candidates(candidates: list[ListingCandidate]) -> list[ListingCandidate]:
    seen: set[str] = set()
    deduped: list[ListingCandidate] = []
    for candidate in candidates:
        key = candidate.external_key or candidate.source_url or candidate.raw_text
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


def _headers() -> dict[str, str]:
    return {
        "User-Agent": "RentalRadarWorker/1.0 (+manual rental search)",
        "Accept": "text/html",
    }


def _urllib_transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, str]:
    request = urllib.request.Request(url, headers=dict(headers), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _safe_runtime_error(error: Exception) -> str:
    return (str(error) or "Google indexed collector failed")[:500]
