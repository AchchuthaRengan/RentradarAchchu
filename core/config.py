"""Runtime search/source configuration loader."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from collectors.base import CollectorConfig


DEFAULT_CONFIG_PATH = Path("config/search_rules.json")


class ConfigError(ValueError):
    """Raised when runtime config cannot be loaded."""


def load_search_rules(path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    config_path = Path(path)
    if not config_path.exists():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{config_path} is invalid JSON") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{config_path} must contain a JSON object")
    return data


def collector_configs_from_rules(rules: Mapping[str, Any], *, headless: bool = True) -> list[CollectorConfig]:
    source_rules = rules.get("sources", {})
    if not isinstance(source_rules, Mapping):
        raise ConfigError("sources must be an object")

    configs: list[CollectorConfig] = []
    for source_name, source_data in source_rules.items():
        if not isinstance(source_data, Mapping):
            raise ConfigError(f"sources.{source_name} must be an object")
        options = dict(source_data.get("options", {}))
        if not isinstance(options, dict):
            raise ConfigError(f"sources.{source_name}.options must be an object")
        options.setdefault("headless", headless)
        config = CollectorConfig(
            name=str(source_name),
            enabled=bool(source_data.get("enabled", False)),
            mode=str(source_data.get("mode", "manual")),
            path=source_data.get("path"),
            frequency_minutes=int(source_data.get("frequency_minutes", 60)),
            options=options,
        )
        configs.append(config)
    return configs
