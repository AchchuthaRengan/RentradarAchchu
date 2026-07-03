"""Alert routing and idempotency for Telegram-only output."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from core.dedupe import message_hash
from core.models import AlertType, ListingBucket, ScoredListing
from core.settings import Settings
from core.telegramer import TelegramMessage, Telegramer, build_listing_alert_message


class AlertStore(Protocol):
    def create_alert_event(
        self,
        *,
        listing_id: str,
        alert_type: AlertType | str,
        message_hash: str,
        channel: str = "telegram",
        status: str = "pending",
    ) -> dict[str, Any] | None:
        ...

    def mark_alert_event_sent(self, alert_event_id: str) -> dict[str, Any]:
        ...

    def mark_alert_event_failed(self, alert_event_id: str, error: str) -> dict[str, Any]:
        ...

    def mark_listing_telegram_sent(self, listing_id: str) -> dict[str, Any]:
        ...

    def mark_listing_telegram_failed(self, listing_id: str, error: str) -> dict[str, Any]:
        ...


@dataclass
class AlertRouteResult:
    sent_count: int = 0
    skipped_count: int = 0
    duplicate_count: int = 0
    failed_count: int = 0
    capped_count: int = 0
    errors: list[str] = field(default_factory=list)


def instant_alert_type(scored: ScoredListing) -> AlertType | None:
    if scored.bucket == ListingBucket.PERFECT:
        return AlertType.PERFECT
    if scored.bucket in {ListingBucket.URGENT, ListingBucket.CALL_NOW}:
        return AlertType.CALL_NOW if scored.bucket == ListingBucket.CALL_NOW else AlertType.URGENT
    return None


def route_instant_alerts(
    scored_listings: list[ScoredListing],
    *,
    db: AlertStore,
    telegramer: Telegramer,
    settings: Settings,
) -> AlertRouteResult:
    result = AlertRouteResult()
    sent_this_run = 0

    for scored in sorted(scored_listings, key=lambda item: item.score, reverse=True):
        alert_type = instant_alert_type(scored)
        if alert_type is None:
            result.skipped_count += 1
            continue

        if sent_this_run >= settings.max_telegram_alerts_per_run:
            result.capped_count += 1
            continue

        listing_id = _listing_id(scored)
        message = build_listing_alert_message(scored)
        event = db.create_alert_event(
            listing_id=listing_id,
            alert_type=alert_type,
            message_hash=_message_hash(scored, message),
            channel="telegram",
            status="pending",
        )
        if event is None:
            result.duplicate_count += 1
            continue

        event_id = event.get("id")
        try:
            telegramer.send_message(message)
            if event_id:
                db.mark_alert_event_sent(event_id)
            db.mark_listing_telegram_sent(listing_id)
        except Exception as exc:
            error = str(exc)
            if event_id:
                db.mark_alert_event_failed(event_id, error)
            db.mark_listing_telegram_failed(listing_id, error)
            result.failed_count += 1
            result.errors.append(error)
            continue

        sent_this_run += 1
        result.sent_count += 1

    return result


def _listing_id(scored: ScoredListing) -> str:
    raw_id = scored.candidate.raw_payload.get("id") or scored.candidate.raw_payload.get("listing_id")
    if not raw_id:
        raise ValueError("persisted listing id is required before alerting")
    return str(raw_id)


def _message_hash(scored: ScoredListing, message: TelegramMessage) -> str:
    return message_hash(
        [
            _listing_id(scored),
            scored.bucket.value,
            str(scored.score),
            message.text,
        ]
    )
