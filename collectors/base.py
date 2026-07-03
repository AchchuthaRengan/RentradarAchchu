"""Collector interface and shared helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Mapping

from core.models import CollectorResult, ListingCandidate, RunStatus, utc_now


@dataclass(frozen=True)
class CollectorConfig:
    name: str
    enabled: bool = True
    mode: str = "manual"
    path: str | None = None
    frequency_minutes: int = 60
    options: Mapping[str, Any] = field(default_factory=dict)


class Collector(ABC):
    source_name: str

    def __init__(self, config: CollectorConfig | None = None) -> None:
        self.config = config or CollectorConfig(name=self.source_name)

    @abstractmethod
    def collect(self) -> CollectorResult:
        """Return a CollectorResult. Collectors must not send alerts."""


def successful_result(source_name: str, candidates: list[ListingCandidate]) -> CollectorResult:
    return CollectorResult(
        source_name=source_name,
        candidates=candidates,
        errors=[],
        started_at=utc_now(),
        finished_at=utc_now(),
        status=RunStatus.SUCCESS,
    )


def failed_result(source_name: str, error: str) -> CollectorResult:
    return CollectorResult(
        source_name=source_name,
        candidates=[],
        errors=[sanitize_collector_error(error)],
        started_at=utc_now(),
        finished_at=utc_now(),
        status=RunStatus.FAILED,
    )


def sanitize_collector_error(error: object) -> str:
    text = str(error)
    return text[:500] if text else "collector failed"
