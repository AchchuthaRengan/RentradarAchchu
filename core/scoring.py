"""Strict scoring rules for Rental Radar listings."""

from __future__ import annotations

from core.models import AlertType, ListingBucket, ListingCandidate, ScoredListing
from core.normalizer import detect_bonus_signals, detect_rejection_signals, is_fully_furnished


MAX_RENT = 20000
IDEAL_DEPOSIT_MIN = 30000
IDEAL_DEPOSIT_MAX = 80000


def score_listing(candidate: ListingCandidate) -> ScoredListing:
    reject_reasons = _hard_rejects(candidate)
    if reject_reasons:
        return ScoredListing(
            candidate=candidate,
            score=0,
            bucket=ListingBucket.REJECTED,
            alert_level=None,
            reject_reasons=reject_reasons,
            ask_prompts=[],
        )

    score = 45
    match_reasons: list[str] = []
    ask_prompts: list[str] = []

    is_primary = _is_primary_target(candidate)
    is_fallback = _is_fallback_target(candidate)

    if is_primary:
        score += 25
        match_reasons.append("Primary 3/4BHK shared/private room target")
    elif is_fallback:
        score += 15
        match_reasons.append("Fallback fully furnished 1BHK target")
    else:
        ask_prompts.append("Verify listing type")

    if candidate.rent is not None and candidate.rent <= MAX_RENT:
        score += 12
        match_reasons.append("Rent <= Rs 20k")
    elif candidate.rent is None:
        ask_prompts.append("Ask rent")

    if candidate.deposit is None:
        score -= 6
        ask_prompts.append("Ask deposit")
    elif IDEAL_DEPOSIT_MIN <= candidate.deposit <= IDEAL_DEPOSIT_MAX:
        score += 8
        match_reasons.append("Deposit in target range")
    else:
        score -= 3
        ask_prompts.append("Verify deposit")

    if is_fully_furnished(candidate):
        score += 10
        match_reasons.append("Fully furnished")
    else:
        score -= 8
        ask_prompts.append("Verify furnishing")

    if candidate.area:
        score += 5
        match_reasons.append(f"Target area: {candidate.area}")
    else:
        ask_prompts.append("Verify exact area")

    if candidate.metro_walk_km is None:
        ask_prompts.append("Verify metro distance")
    elif candidate.metro_walk_km <= 0.5:
        score += 8
        match_reasons.append("Metro <= 500m")
    elif candidate.metro_walk_km <= 1:
        score += 4
        match_reasons.append("Metro <= 1km")
    else:
        score -= 8
        ask_prompts.append("Verify commute distance")

    bonus_signals = _bonus_signals(candidate)
    score += min(12, len(bonus_signals) * 3)
    match_reasons.extend(_bonus_reason(signal) for signal in bonus_signals)

    if not _has_signal(candidate, "cook"):
        ask_prompts.append("Ask cook availability")
    if not _has_signal(candidate, "maid"):
        ask_prompts.append("Ask maid availability")

    score = max(0, min(100, score))
    if is_fallback and not is_primary:
        score = min(score, 88)
    bucket = _bucket_for_score(score)
    return ScoredListing(
        candidate=candidate,
        score=score,
        bucket=bucket,
        alert_level=_alert_for_bucket(bucket),
        match_reasons=_dedupe_preserve_order(match_reasons),
        reject_reasons=[],
        ask_prompts=_dedupe_preserve_order(ask_prompts),
    )


def _hard_rejects(candidate: ListingCandidate) -> list[str]:
    reasons = list(candidate.raw_payload.get("rejection_signals") or [])
    if not reasons:
        reasons.extend(detect_rejection_signals(candidate.raw_text))
    if candidate.rent is not None and candidate.rent > MAX_RENT:
        reasons.append("rent above Rs 20k")
    return _dedupe_preserve_order(reasons)


def _is_primary_target(candidate: ListingCandidate) -> bool:
    return bool(
        candidate.bhk in {3, 4}
        and candidate.listing_type in {"private_room", "flatmate", "room"}
        and is_fully_furnished(candidate)
    )


def _is_fallback_target(candidate: ListingCandidate) -> bool:
    return bool(candidate.bhk == 1 and is_fully_furnished(candidate))


def _bonus_signals(candidate: ListingCandidate) -> list[str]:
    signals = list(candidate.raw_payload.get("bonus_signals") or [])
    if not signals:
        signals = detect_bonus_signals(candidate.raw_text)
    if candidate.society and any(
        keyword in candidate.society.lower()
        for keyword in ("prestige", "sobha", "brigade", "godrej", "assetz")
    ):
        signals.append("premium society")
    return _dedupe_preserve_order(signals)


def _has_signal(candidate: ListingCandidate, signal: str) -> bool:
    return signal in _bonus_signals(candidate)


def _bonus_reason(signal: str) -> str:
    labels = {
        "cook": "Cook keyword",
        "maid": "Maid keyword",
        "premium society": "Premium/gated society signal",
    }
    return labels.get(signal, signal.capitalize())


def _bucket_for_score(score: int) -> ListingBucket:
    if score >= 92:
        return ListingBucket.PERFECT
    if score >= 85:
        return ListingBucket.CALL_NOW
    if score >= 70:
        return ListingBucket.GOOD
    if score >= 50:
        return ListingBucket.MAYBE
    return ListingBucket.REJECTED


def _alert_for_bucket(bucket: ListingBucket) -> AlertType | None:
    if bucket == ListingBucket.PERFECT:
        return AlertType.PERFECT
    if bucket == ListingBucket.CALL_NOW:
        return AlertType.CALL_NOW
    return None


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            result.append(item)
            seen.add(item)
    return result
