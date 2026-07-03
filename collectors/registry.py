"""Collector registry and failure isolation."""

from __future__ import annotations

from typing import Type

from collectors.base import Collector, CollectorConfig, failed_result
from collectors.facebook_manual import FacebookManualCollector
from collectors.google_indexed import GoogleIndexedCollector
from collectors.housing import HousingCollector
from collectors.magicbricks import MagicBricksCollector
from collectors.manual_import import ManualImportCollector
from collectors.nobroker import NoBrokerCollector
from collectors.rentradar import RentRadarCollector
from core.models import CollectorResult


DEFAULT_COLLECTORS: dict[str, Type[Collector]] = {
    RentRadarCollector.source_name: RentRadarCollector,
    ManualImportCollector.source_name: ManualImportCollector,
    FacebookManualCollector.source_name: FacebookManualCollector,
    NoBrokerCollector.source_name: NoBrokerCollector,
    HousingCollector.source_name: HousingCollector,
    MagicBricksCollector.source_name: MagicBricksCollector,
    GoogleIndexedCollector.source_name: GoogleIndexedCollector,
}


class CollectorRegistry:
    def __init__(self, collector_classes: dict[str, Type[Collector]] | None = None) -> None:
        self.collector_classes = dict(collector_classes or DEFAULT_COLLECTORS)

    def enabled_collectors(self, configs: list[CollectorConfig]) -> list[Collector]:
        collectors: list[Collector] = []
        for config in configs:
            if not config.enabled:
                continue
            collector_class = self.collector_classes.get(config.name)
            if collector_class is None:
                continue
            collectors.append(collector_class(config))
        return collectors

    def run_enabled(self, configs: list[CollectorConfig]) -> list[CollectorResult]:
        results: list[CollectorResult] = []
        for collector in self.enabled_collectors(configs):
            try:
                result = collector.collect()
            except Exception as exc:
                result = failed_result(collector.source_name, str(exc))
            results.append(result)
        return results
