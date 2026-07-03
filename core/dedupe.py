"""Deterministic keys for listing and alert deduplication."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from core.models import ListingCandidate


TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def canonicalize_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower() or "https"
    netloc = parsed.netloc.lower()
    path = re.sub(r"/+$", "", parsed.path)
    query_items = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key not in TRACKING_QUERY_KEYS and not key.startswith(TRACKING_QUERY_PREFIXES)
    ]
    query = urlencode(query_items)
    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_key_part(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def external_key_for_candidate(candidate: ListingCandidate) -> str:
    canonical_url = canonicalize_url(candidate.source_url)
    if canonical_url:
        raw_key = f"{normalize_key_part(candidate.source)}|{canonical_url}"
    else:
        raw_key = "|".join(
            [
                normalize_key_part(candidate.source),
                normalize_key_part(candidate.title or candidate.raw_text),
                normalize_key_part(candidate.rent),
                normalize_key_part(candidate.area),
                normalize_key_part(candidate.society),
                normalize_key_part(candidate.bhk),
                normalize_key_part(candidate.listing_type),
            ]
        )
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def attach_external_key(candidate: ListingCandidate) -> ListingCandidate:
    candidate.external_key = candidate.external_key or external_key_for_candidate(candidate)
    return candidate


def message_hash(parts: list[str]) -> str:
    raw = "|".join(normalize_key_part(part) for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
