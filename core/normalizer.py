"""Text normalization for rental listing candidates."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Iterable

from core.models import ListingCandidate


TARGET_AREAS = (
    "ITPL",
    "Whitefield",
    "Pattandur Agrahara",
    "Nallurhalli",
    "Kundalahalli",
    "Hoodi",
    "Kadugodi",
)

PREMIUM_SOCIETY_KEYWORDS = (
    "prestige",
    "sobha",
    "brigade",
    "godrej",
    "assetz",
    "shantiniketan",
    "gopalan",
    "vaswani",
)

REJECTION_PATTERNS = {
    "PG": re.compile(r"\bpg\b|paying guest", re.IGNORECASE),
    "hostel": re.compile(r"\bhostel\b", re.IGNORECASE),
    "double sharing": re.compile(r"double\s+sharing|2\s*sharing", re.IGNORECASE),
    "triple sharing": re.compile(r"triple\s+sharing|3\s*sharing", re.IGNORECASE),
    "unfurnished": re.compile(r"\bunfurnished\b", re.IGNORECASE),
    "semi furnished": re.compile(r"semi[-\s]?furnished", re.IGNORECASE),
    "token before visit": re.compile(r"token\s+(?:before|prior to)\s+visit", re.IGNORECASE),
    "deposit before visit": re.compile(
        r"(?:deposit|advance|security)\s+(?:before|prior to)\s+visit",
        re.IGNORECASE,
    ),
    "sale/resale": re.compile(r"\b(?:sale|resale|for sale)\b", re.IGNORECASE),
}

BONUS_PATTERNS = {
    "attached bathroom": re.compile(r"attached\s+(?:bathroom|bath)", re.IGNORECASE),
    "balcony": re.compile(r"\bbalcony\b", re.IGNORECASE),
    "cook": re.compile(r"\bcook\b", re.IGNORECASE),
    "maid": re.compile(r"\bmaid\b", re.IGNORECASE),
    "maintenance included": re.compile(r"maintenance\s+included", re.IGNORECASE),
    "peaceful": re.compile(r"\bpeaceful\b", re.IGNORECASE),
    "spacious": re.compile(r"\bspacious\b", re.IGNORECASE),
    "premium society": re.compile(
        r"gated\s+society|premium\s+society|" + "|".join(PREMIUM_SOCIETY_KEYWORDS),
        re.IGNORECASE,
    ),
}

_MONEY_RE = re.compile(
    r"(?P<prefix>₹|rs\.?|inr)?\s*"
    r"(?P<number>\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\s*"
    r"(?P<suffix>k)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MoneyMention:
    value: int
    start: int
    end: int
    context: str
    before_context: str
    after_context: str
    has_currency: bool
    has_k_suffix: bool


def normalize_whitespace(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_money_mentions(text: str) -> list[MoneyMention]:
    mentions: list[MoneyMention] = []
    source = text or ""
    for match in _MONEY_RE.finditer(source):
        value = _money_to_int(
            match.group("number"),
            has_k_suffix=bool(match.group("suffix")),
        )
        if value is None or value < 1000:
            continue
        if not _looks_like_money(match, value, source):
            continue
        context_start = max(0, match.start() - 35)
        context_end = min(len(source), match.end() + 35)
        before_start = max(0, match.start() - 24)
        after_end = min(len(source), match.end() + 24)
        mentions.append(
            MoneyMention(
                value=value,
                start=match.start(),
                end=match.end(),
                context=source[context_start:context_end],
                before_context=source[before_start : match.start()],
                after_context=source[match.end() : after_end],
                has_currency=bool(match.group("prefix")),
                has_k_suffix=bool(match.group("suffix")),
            )
        )
    return mentions


def parse_rent(text: str) -> int | None:
    mentions = parse_money_mentions(text)
    rent_context_mentions = [
        mention
        for mention in mentions
        if _is_rent_context(mention.before_context)
        and not _is_deposit_context_for_mention(mention)
    ]
    if rent_context_mentions:
        return rent_context_mentions[0].value

    for mention in mentions:
        if _is_deposit_context_for_mention(mention):
            continue
        if mention.has_currency or mention.has_k_suffix:
            return mention.value
    return None


def parse_deposit(text: str) -> int | None:
    for mention in parse_money_mentions(text):
        if _is_deposit_context_for_mention(mention):
            return mention.value
    return None


def parse_bhk(text: str) -> int | None:
    match = re.search(r"\b([1-4])\s*(?:bhk|bed(?:room)?s?)\b", text or "", re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def detect_furnishing(text: str) -> str | None:
    source = text or ""
    if re.search(r"semi[-\s]?furnished", source, re.IGNORECASE):
        return "semi furnished"
    if re.search(r"\bunfurnished\b", source, re.IGNORECASE):
        return "unfurnished"
    if re.search(r"fully[-\s]?furnished|full\s+furnished", source, re.IGNORECASE):
        return "fully furnished"
    if re.search(r"\bfurnished\b", source, re.IGNORECASE):
        return "furnished"
    return None


def detect_listing_type(text: str) -> str | None:
    source = text or ""
    if re.search(r"\b(?:private|single)\s+room\b", source, re.IGNORECASE):
        return "private_room"
    if re.search(r"\bflatmate|flat\s*mate|replacement\b", source, re.IGNORECASE):
        return "flatmate"
    if re.search(r"\b1\s*bhk\b", source, re.IGNORECASE):
        return "1bhk"
    if re.search(r"\broom\b", source, re.IGNORECASE):
        return "room"
    return None


def detect_area(text: str) -> str | None:
    lower = (text or "").lower()
    for area in TARGET_AREAS:
        if area.lower() in lower:
            return area
    return None


def detect_society(text: str) -> str | None:
    source = normalize_whitespace(text)
    patterns = (
        r"\b(?:at|in|near)\s+([A-Z][A-Za-z0-9 ]{2,60}?(?:Prestige|Sobha|Brigade|Godrej|Shantiniketan)[A-Za-z0-9 ]*)",
        r"\b((?:Prestige|Sobha|Brigade|Godrej|Assetz|Gopalan|Vaswani)[A-Za-z0-9 ]{2,60})",
    )
    for pattern in patterns:
        match = re.search(pattern, source)
        if match:
            return normalize_whitespace(match.group(1).strip(" .,-"))
    return None


def detect_metro_walk_km(text: str) -> float | None:
    source = text or ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*(km|kms|kilometers?)", source, re.IGNORECASE)
    if match:
        return float(match.group(1))
    match = re.search(r"(\d{2,4})\s*(m|meters?)", source, re.IGNORECASE)
    if match:
        return round(int(match.group(1)) / 1000, 2)
    return None


def detect_rejection_signals(text: str) -> list[str]:
    return _matching_names(text, REJECTION_PATTERNS)


def detect_bonus_signals(text: str) -> list[str]:
    return _matching_names(text, BONUS_PATTERNS)


def normalize_candidate(candidate: ListingCandidate) -> ListingCandidate:
    text = normalize_whitespace(
        " ".join(
            part
            for part in (candidate.title, candidate.description, candidate.raw_text)
            if part
        )
    )
    normalized = copy.copy(candidate)
    normalized.raw_text = text or candidate.raw_text
    normalized.title = candidate.title or _first_sentence(text)
    normalized.description = candidate.description or text
    normalized.rent = candidate.rent if candidate.rent is not None else parse_rent(text)
    normalized.deposit = (
        candidate.deposit if candidate.deposit is not None else parse_deposit(text)
    )
    normalized.bhk = candidate.bhk if candidate.bhk is not None else parse_bhk(text)
    normalized.furnishing = candidate.furnishing or detect_furnishing(text)
    normalized.listing_type = candidate.listing_type or detect_listing_type(text)
    normalized.area = candidate.area or detect_area(text)
    normalized.society = candidate.society or detect_society(text)
    normalized.metro_walk_km = (
        candidate.metro_walk_km
        if candidate.metro_walk_km is not None
        else detect_metro_walk_km(text)
    )
    normalized.raw_payload = dict(candidate.raw_payload)
    normalized.raw_payload.setdefault("rejection_signals", detect_rejection_signals(text))
    normalized.raw_payload.setdefault("bonus_signals", detect_bonus_signals(text))
    normalized.raw_payload.setdefault(
        "is_fully_furnished",
        normalized.furnishing == "fully furnished",
    )
    return normalized


def is_fully_furnished(candidate: ListingCandidate) -> bool:
    return candidate.furnishing == "fully furnished" or bool(
        candidate.raw_payload.get("is_fully_furnished")
    )


def _money_to_int(number: str, *, has_k_suffix: bool) -> int | None:
    try:
        parsed = float(number.replace(",", ""))
    except ValueError:
        return None
    if has_k_suffix:
        parsed *= 1000
    return int(round(parsed))


def _looks_like_money(match: re.Match[str], value: int, source: str) -> bool:
    if match.group("prefix") or match.group("suffix"):
        return True
    before = source[max(0, match.start() - 16) : match.start()].lower()
    after = source[match.end() : min(len(source), match.end() + 16)].lower()
    return bool(
        value >= 1000
        and (
            re.search(r"rent|deposit|security|advance|rs|inr|₹", before)
            or re.search(r"rent|deposit|security|advance", after)
        )
    )


def _is_deposit_context(context: str) -> bool:
    return bool(re.search(r"deposit|security|advance", context or "", re.IGNORECASE))


def _is_rent_context(context: str) -> bool:
    return bool(re.search(r"rent|monthly|per\s+month|\bpm\b", context or "", re.IGNORECASE))


def _is_deposit_context_for_mention(mention: MoneyMention) -> bool:
    before = mention.before_context.lower()
    rent_pos = max(before.rfind("rent"), before.rfind("monthly"), before.rfind("pm"))
    deposit_pos = max(
        before.rfind("deposit"),
        before.rfind("security"),
        before.rfind("advance"),
    )
    if deposit_pos > rent_pos:
        return True
    if rent_pos > deposit_pos:
        return False
    return _is_deposit_context(mention.after_context)


def _matching_names(text: str, patterns: dict[str, re.Pattern[str]]) -> list[str]:
    return [name for name, pattern in patterns.items() if pattern.search(text or "")]


def _first_sentence(text: str) -> str | None:
    cleaned = normalize_whitespace(text)
    if not cleaned:
        return None
    for separator in (".", "\n"):
        if separator in cleaned:
            return cleaned.split(separator, 1)[0][:120]
    return cleaned[:120]
