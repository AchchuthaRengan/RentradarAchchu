"""Core data models for the Rental Radar worker.

These types are deliberately behavior-light. Persistence, network access,
collection, scoring, and Telegram sending belong in later phases.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime | None) -> datetime | None:
    """Normalize datetimes to timezone-aware UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class ListingBucket(str, Enum):
    PERFECT = "PERFECT"
    URGENT = "URGENT"
    CALL_NOW = "CALL_NOW"
    GOOD = "GOOD"
    MAYBE = "MAYBE"
    REJECTED = "REJECTED"


PERFECT = ListingBucket.PERFECT.value
URGENT = ListingBucket.URGENT.value
CALL_NOW = ListingBucket.CALL_NOW.value
GOOD = ListingBucket.GOOD.value
MAYBE = ListingBucket.MAYBE.value
REJECTED = ListingBucket.REJECTED.value


class AlertType(str, Enum):
    PERFECT = "PERFECT"
    URGENT = "URGENT"
    CALL_NOW = "CALL_NOW"
    RUN_SUMMARY = "RUN_SUMMARY"
    DAILY_DIGEST = "DAILY_DIGEST"
    ERROR = "ERROR"


class AlertChannel(str, Enum):
    TELEGRAM = "telegram"


class RunStatus(str, Enum):
    STARTED = "started"
    SUCCESS = "success"
    FAILED = "failed"
    PARTIAL = "partial"
    SKIPPED = "skipped"


class ListingStatus(str, Enum):
    NEW = "new"
    CALLED = "called"
    VISIT_PLANNED = "visit_planned"
    REJECTED_BY_USER = "rejected_by_user"
    SHORTLISTED = "shortlisted"
    FINALIZED = "finalized"
    EXPIRED = "expired"


@dataclass
class ListingCandidate:
    source: str
    raw_text: str
    source_url: str | None = None
    external_key: str | None = None
    title: str | None = None
    description: str | None = None
    area: str | None = None
    society: str | None = None
    bhk: int | None = None
    listing_type: str | None = None
    rent: int | None = None
    deposit: int | None = None
    furnishing: str | None = None
    metro_station: str | None = None
    metro_walk_km: float | None = None
    posted_at: datetime | None = None
    contact_hint: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)
    collected_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.posted_at = ensure_utc(self.posted_at)
        self.collected_at = ensure_utc(self.collected_at) or utc_now()


@dataclass
class ScoredListing:
    candidate: ListingCandidate
    score: int
    bucket: ListingBucket
    alert_level: AlertType | None = None
    match_reasons: list[str] = field(default_factory=list)
    reject_reasons: list[str] = field(default_factory=list)
    ask_prompts: list[str] = field(default_factory=list)
    scored_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.scored_at = ensure_utc(self.scored_at) or utc_now()


@dataclass
class CollectorResult:
    source_name: str
    candidates: list[ListingCandidate] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    started_at: datetime = field(default_factory=utc_now)
    finished_at: datetime | None = None
    status: RunStatus = RunStatus.SUCCESS

    def __post_init__(self) -> None:
        self.started_at = ensure_utc(self.started_at) or utc_now()
        self.finished_at = ensure_utc(self.finished_at)


@dataclass
class AlertDecision:
    listing: ScoredListing | None
    alert_type: AlertType
    should_send: bool
    channel: AlertChannel = AlertChannel.TELEGRAM
    reason: str | None = None
    message_hash: str | None = None
    decided_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.decided_at = ensure_utc(self.decided_at) or utc_now()


@dataclass
class JobRun:
    job_name: str
    status: RunStatus
    id: str | None = None
    started_at: datetime = field(default_factory=utc_now)
    finished_at: datetime | None = None
    collected_count: int = 0
    new_count: int = 0
    perfect_count: int = 0
    urgent_count: int = 0
    good_count: int = 0
    maybe_count: int = 0
    rejected_count: int = 0
    telegram_sent_count: int = 0
    error_message: str | None = None

    def __post_init__(self) -> None:
        self.started_at = ensure_utc(self.started_at) or utc_now()
        self.finished_at = ensure_utc(self.finished_at)


@dataclass
class SourceRun:
    source_name: str
    status: RunStatus
    job_run_id: str | None = None
    id: str | None = None
    started_at: datetime = field(default_factory=utc_now)
    finished_at: datetime | None = None
    collected_count: int = 0
    new_count: int = 0
    perfect_count: int = 0
    urgent_count: int = 0
    good_count: int = 0
    maybe_count: int = 0
    rejected_count: int = 0
    error_message: str | None = None

    def __post_init__(self) -> None:
        self.started_at = ensure_utc(self.started_at) or utc_now()
        self.finished_at = ensure_utc(self.finished_at)
