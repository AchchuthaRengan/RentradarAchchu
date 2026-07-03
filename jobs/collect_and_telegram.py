"""Scheduled collection job: collect, normalize, score, store, then alert."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Mapping

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collectors.base import CollectorConfig, failed_result
from collectors.registry import CollectorRegistry
from core.alert_router import route_instant_alerts
from core.config import collector_configs_from_rules, load_search_rules
from core.db import SupabaseDB
from core.dedupe import attach_external_key
from core.models import (
    CollectorResult,
    ListingBucket,
    ListingCandidate,
    RunStatus,
    ScoredListing,
)
from core.normalizer import normalize_candidate
from core.scoring import score_listing
from core.settings import Settings, load_settings
from core.telegramer import TelegramMessage, Telegramer, build_error_message, build_run_summary_message


@dataclass
class JobSummary:
    collected: int = 0
    new: int = 0
    perfect: int = 0
    urgent: int = 0
    good: int = 0
    maybe: int = 0
    rejected: int = 0
    telegram_sent: int = 0
    source_errors: list[str] = field(default_factory=list)

    def as_counts(self) -> dict[str, Any]:
        return {
            "collected": self.collected,
            "new": self.new,
            "perfect": self.perfect,
            "urgent": self.urgent,
            "good": self.good,
            "maybe": self.maybe,
            "rejected": self.rejected,
            "telegram_sent": self.telegram_sent,
            "source_errors": len(self.source_errors),
        }


class DryRunDB:
    """In-memory DB stand-in for `--dry-run`; no network or persistence."""

    def __init__(self) -> None:
        self._job_id = 0
        self._source_id = 0
        self._listing_id = 0
        self._alert_id = 0
        self.listings: dict[str, dict[str, Any]] = {}
        self.messages: list[str] = []

    def create_job_run(self, job_name: str, status: RunStatus | str = RunStatus.STARTED):
        self._job_id += 1
        from core.models import JobRun

        return JobRun(id=f"dry-job-{self._job_id}", job_name=job_name, status=RunStatus(status))

    def finish_job_run(self, job_run_id: str, **fields: Any) -> dict[str, Any]:
        return {"id": job_run_id, **fields}

    def create_source_run(
        self,
        source_name: str,
        *,
        job_run_id: str | None = None,
        status: RunStatus | str = RunStatus.STARTED,
    ):
        self._source_id += 1
        from core.models import SourceRun

        return SourceRun(
            id=f"dry-source-{self._source_id}",
            job_run_id=job_run_id,
            source_name=source_name,
            status=RunStatus(status),
        )

    def finish_source_run(self, source_run_id: str, **fields: Any) -> dict[str, Any]:
        return {"id": source_run_id, **fields}

    def record_source_stats(self, **fields: Any) -> dict[str, Any]:
        new_count = int(fields.get("new_count", 0))
        useful_count = (
            int(fields.get("perfect_count", 0))
            + int(fields.get("urgent_count", 0))
            + int(fields.get("good_count", 0))
        )
        useful_rate = round(useful_count / new_count, 4) if new_count else 0
        return {**fields, "useful_rate": useful_rate}

    def upsert_listing(self, listing: Mapping[str, Any]) -> dict[str, Any]:
        external_key = str(listing["external_key"])
        is_new = external_key not in self.listings
        if is_new:
            self._listing_id += 1
            self.listings[external_key] = {"id": f"dry-listing-{self._listing_id}"}
        self.listings[external_key].update(dict(listing))
        self.listings[external_key]["_is_new"] = is_new
        return dict(self.listings[external_key])

    def create_alert_event(self, **fields: Any) -> dict[str, Any] | None:
        self._alert_id += 1
        return {"id": f"dry-alert-{self._alert_id}", **fields}

    def mark_alert_event_sent(self, alert_event_id: str) -> dict[str, Any]:
        return {"id": alert_event_id, "status": "sent"}

    def mark_alert_event_failed(self, alert_event_id: str, error: str) -> dict[str, Any]:
        return {"id": alert_event_id, "status": "failed", "error": error}

    def mark_listing_telegram_sent(self, listing_id: str) -> dict[str, Any]:
        return {"id": listing_id, "telegram_sent": True}

    def mark_listing_telegram_failed(self, listing_id: str, error: str) -> dict[str, Any]:
        return {"id": listing_id, "telegram_error": error}


class DryRunTelegramer:
    def __init__(self) -> None:
        self.messages: list[TelegramMessage | str] = []

    def send_message(self, message: TelegramMessage | str) -> dict[str, Any]:
        self.messages.append(message)
        return {"ok": True, "dry_run": True}


def default_collector_configs(settings: Settings | None = None) -> list[CollectorConfig]:
    configs = [
        CollectorConfig(name="manual_import", path="imports/manual_posts.txt"),
        CollectorConfig(name="facebook_manual", path="imports/facebook_posts.txt"),
    ]
    if settings is not None and settings.rentradar_enabled and not settings.dry_run:
        configs.insert(
            0,
            CollectorConfig(
                name="rentradar",
                options={
                    "username": settings.rentradar_username,
                    "password": settings.rentradar_password,
                    "start_url": settings.rentradar_start_url,
                    "headless": settings.headless,
                },
            ),
        )
    if settings is not None and not settings.dry_run:
        configs.append(
            CollectorConfig(
                name="nobroker",
                mode="focused",
                frequency_minutes=60,
                options={
                    "headless": settings.headless,
                    "max_cards": 30,
                },
            )
        )
    return configs


def runtime_collector_configs(
    settings: Settings,
    *,
    now_utc: datetime | None = None,
) -> list[CollectorConfig]:
    rules = load_search_rules()
    configs = collector_configs_from_rules(rules, headless=settings.headless)
    if not configs:
        return default_collector_configs(settings)

    now_utc = _ensure_utc(now_utc)
    resolved_configs: list[CollectorConfig] = []
    for config in configs:
        options = dict(config.options)
        enabled = config.enabled
        if config.name == "rentradar":
            options.update(
                {
                    "username": settings.rentradar_username,
                    "password": settings.rentradar_password,
                    "start_url": settings.rentradar_start_url,
                    "headless": settings.headless,
                }
            )
            enabled = bool(config.enabled and settings.rentradar_enabled and not settings.dry_run)
        elif config.name in {"nobroker", "housing", "magicbricks", "google_indexed"}:
            enabled = bool(config.enabled and not settings.dry_run)
            options.setdefault("headless", settings.headless)
        elif settings.dry_run and config.name not in {"manual_import", "facebook_manual"}:
            enabled = False
        if enabled and not _is_source_due(config, now_utc):
            enabled = False
        resolved_configs.append(replace(config, enabled=enabled, options=options))
    return resolved_configs


def fallback_collector_configs(settings: Settings | None = None) -> list[CollectorConfig]:
    headless = settings.headless if settings is not None else True
    return [
        CollectorConfig(
            name="housing",
            enabled=False,
            mode="fallback",
            frequency_minutes=240,
            options={"headless": headless, "max_cards": 20},
        ),
        CollectorConfig(
            name="magicbricks",
            enabled=False,
            mode="fallback",
            frequency_minutes=240,
            options={"headless": headless, "max_cards": 20},
        ),
        CollectorConfig(
            name="google_indexed",
            enabled=False,
            mode="daily",
            frequency_minutes=1440,
            options={"max_results": 20},
        ),
    ]


def _ensure_utc(value: datetime | None = None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _is_source_due(config: CollectorConfig, now_utc: datetime) -> bool:
    frequency = max(1, int(config.frequency_minutes))
    if frequency <= 15:
        return True
    minutes_since_midnight = now_utc.hour * 60 + now_utc.minute
    return minutes_since_midnight % frequency < 15


def run_collect_and_telegram(
    *,
    settings: Settings,
    db: Any,
    telegramer: Any,
    registry: CollectorRegistry | None = None,
    collector_configs: list[CollectorConfig] | None = None,
) -> JobSummary:
    registry = registry or CollectorRegistry()
    collector_configs = collector_configs or runtime_collector_configs(settings)
    summary = JobSummary()
    job_run = db.create_job_run("collect_and_telegram")
    all_scored: list[ScoredListing] = []

    for collector in registry.enabled_collectors(collector_configs):
        source_run = db.create_source_run(collector.source_name, job_run_id=job_run.id)
        try:
            collector_result = collector.collect()
        except Exception as exc:
            collector_result = failed_result(collector.source_name, str(exc))

        source_scored = _process_collector_result(collector_result, db, summary)
        all_scored.extend(source_scored)
        source_counts = _source_counts(source_scored)
        db.finish_source_run(
            source_run.id,
            status=collector_result.status.value,
            collected_count=len(collector_result.candidates),
            new_count=source_counts["new"],
            perfect_count=source_counts["perfect"],
            urgent_count=source_counts["urgent"],
            good_count=source_counts["good"],
            maybe_count=source_counts["maybe"],
            rejected_count=source_counts["rejected"],
            error_message="; ".join(collector_result.errors) or None,
        )
        _record_source_quality(db, collector.config, collector_result, source_counts)

        if collector_result.status != RunStatus.SUCCESS and collector_result.errors:
            summary.source_errors.extend(
                f"{collector_result.source_name}: {error}" for error in collector_result.errors
            )

    alert_result = route_instant_alerts(
        all_scored,
        db=db,
        telegramer=telegramer,
        settings=settings,
    )
    summary.telegram_sent = alert_result.sent_count

    _send_source_error_alerts(summary, telegramer)
    if settings.send_run_summary:
        telegramer.send_message(build_run_summary_message(summary.as_counts()))

    final_status = _final_status(summary, collector_configs)
    db.finish_job_run(
        job_run.id,
        status=final_status.value,
        collected_count=summary.collected,
        new_count=summary.new,
        perfect_count=summary.perfect,
        urgent_count=summary.urgent,
        good_count=summary.good,
        maybe_count=summary.maybe,
        rejected_count=summary.rejected,
        telegram_sent_count=summary.telegram_sent,
        error_message="; ".join(summary.source_errors) or None,
    )
    return summary


def _process_collector_result(
    collector_result: CollectorResult,
    db: Any,
    summary: JobSummary,
) -> list[ScoredListing]:
    scored_items: list[ScoredListing] = []
    summary.collected += len(collector_result.candidates)

    for candidate in collector_result.candidates:
        normalized = attach_external_key(normalize_candidate(candidate))
        scored = score_listing(normalized)
        row = db.upsert_listing(_listing_payload(scored))
        normalized.raw_payload["id"] = row.get("id")
        normalized.raw_payload["_is_new"] = bool(row.get("_is_new", True))
        if normalized.raw_payload["_is_new"]:
            summary.new += 1
        _increment_bucket(summary, scored.bucket)
        scored_items.append(scored)

    return scored_items


def _listing_payload(scored: ScoredListing) -> dict[str, Any]:
    candidate = scored.candidate
    return {
        "source": candidate.source,
        "source_url": candidate.source_url,
        "external_key": candidate.external_key,
        "title": candidate.title,
        "description": candidate.description or candidate.raw_text,
        "area": candidate.area,
        "society": candidate.society,
        "bhk": candidate.bhk,
        "listing_type": candidate.listing_type,
        "rent": candidate.rent,
        "deposit": candidate.deposit,
        "furnishing": candidate.furnishing,
        "metro_station": candidate.metro_station,
        "metro_walk_km": candidate.metro_walk_km,
        "posted_at": candidate.posted_at.isoformat() if candidate.posted_at else None,
        "contact_hint": candidate.contact_hint,
        "is_flatmate": candidate.listing_type == "flatmate",
        "is_fully_furnished": bool(candidate.raw_payload.get("is_fully_furnished")),
        "is_gated_society": "premium society" in candidate.raw_payload.get("bonus_signals", []),
        "has_cook_keyword": "cook" in candidate.raw_payload.get("bonus_signals", []),
        "has_maid_keyword": "maid" in candidate.raw_payload.get("bonus_signals", []),
        "has_broker_keyword": "broker" in candidate.raw_text.lower(),
        "score": scored.score,
        "bucket": scored.bucket.value,
        "alert_level": scored.alert_level.value if scored.alert_level else None,
        "match_reasons": scored.match_reasons,
        "reject_reasons": scored.reject_reasons,
        "ask_prompts": scored.ask_prompts,
        "raw_payload": candidate.raw_payload,
    }


def _increment_bucket(summary: JobSummary, bucket: ListingBucket) -> None:
    if bucket == ListingBucket.PERFECT:
        summary.perfect += 1
    elif bucket in {ListingBucket.URGENT, ListingBucket.CALL_NOW}:
        summary.urgent += 1
    elif bucket == ListingBucket.GOOD:
        summary.good += 1
    elif bucket == ListingBucket.MAYBE:
        summary.maybe += 1
    elif bucket == ListingBucket.REJECTED:
        summary.rejected += 1


def _source_counts(source_scored: list[ScoredListing]) -> dict[str, int]:
    return {
        "new": sum(1 for item in source_scored if item.candidate.raw_payload.get("_is_new")),
        "perfect": sum(1 for item in source_scored if item.bucket == ListingBucket.PERFECT),
        "urgent": sum(
            1 for item in source_scored if item.bucket in {ListingBucket.URGENT, ListingBucket.CALL_NOW}
        ),
        "good": sum(1 for item in source_scored if item.bucket == ListingBucket.GOOD),
        "maybe": sum(1 for item in source_scored if item.bucket == ListingBucket.MAYBE),
        "rejected": sum(1 for item in source_scored if item.bucket == ListingBucket.REJECTED),
    }


def _record_source_quality(
    db: Any,
    config: CollectorConfig,
    collector_result: CollectorResult,
    counts: dict[str, int],
) -> None:
    if not hasattr(db, "record_source_stats"):
        return
    db.record_source_stats(
        name=collector_result.source_name,
        mode=config.mode,
        enabled=config.enabled,
        frequency_minutes=config.frequency_minutes,
        new_count=counts["new"],
        perfect_count=counts["perfect"],
        urgent_count=counts["urgent"],
        good_count=counts["good"],
        maybe_count=counts["maybe"],
        rejected_count=counts["rejected"],
        status=collector_result.status,
        error="; ".join(collector_result.errors) or None,
    )


def _send_source_error_alerts(summary: JobSummary, telegramer: Any) -> None:
    for error in summary.source_errors:
        source, _, problem = error.partition(": ")
        telegramer.send_message(build_error_message(source, problem or "source failed"))


def _final_status(summary: JobSummary, collector_configs: list[CollectorConfig]) -> RunStatus:
    enabled_count = sum(1 for config in collector_configs if config.enabled)
    if summary.source_errors and summary.collected == 0 and enabled_count > 0:
        return RunStatus.FAILED
    if summary.source_errors:
        return RunStatus.PARTIAL
    return RunStatus.SUCCESS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    settings = load_settings(dry_run=args.dry_run)
    if args.dry_run:
        db = DryRunDB()
        telegramer = DryRunTelegramer()
    else:
        db = SupabaseDB(settings)
        telegramer = Telegramer(settings)

    summary = run_collect_and_telegram(
        settings=settings,
        db=db,
        telegramer=telegramer,
    )
    print(
        "Rental Radar run complete: "
        f"collected={summary.collected} new={summary.new} "
        f"perfect={summary.perfect} urgent={summary.urgent} good={summary.good} "
        f"maybe={summary.maybe} rejected={summary.rejected} telegram_sent={summary.telegram_sent}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
