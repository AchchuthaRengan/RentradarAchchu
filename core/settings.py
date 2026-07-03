"""Environment-only settings loader for Rental Radar."""

from __future__ import annotations

import os
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - exercised on Python < 3.9
    ZoneInfo = None  # type: ignore[assignment]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment]


REQUIRED_LIVE_SECRETS = (
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)

RENTRADAR_SECRETS = (
    "RENTRADAR_USERNAME",
    "RENTRADAR_PASSWORD",
)


class SettingsError(ValueError):
    """Raised when environment settings are missing or invalid."""


@dataclass(frozen=True)
class Settings:
    supabase_url: str | None
    supabase_service_role_key: str | None
    telegram_bot_token: str | None
    telegram_chat_id: str | None
    rentradar_username: str | None
    rentradar_password: str | None
    rentradar_enabled: bool = True
    rentradar_start_url: str | None = None
    headless: bool = True
    timezone: str = "Asia/Kolkata"
    min_urgent_score: int = 85
    min_perfect_score: int = 92
    max_telegram_alerts_per_run: int = 10
    send_run_summary: bool = True
    dry_run: bool = False

    def secret_values(self) -> tuple[str, ...]:
        """Return configured secret values for log redaction."""
        values = (
            self.supabase_url,
            self.supabase_service_role_key,
            self.telegram_bot_token,
            self.telegram_chat_id,
            self.rentradar_username,
            self.rentradar_password,
        )
        return tuple(value for value in values if value)


def load_settings(
    *,
    env: Mapping[str, str] | None = None,
    dry_run: bool = False,
) -> Settings:
    """Load settings from environment variables.

    Errors include variable names only. Secret values are never echoed.
    """
    source = MappingProxyType(dict(os.environ if env is None else env))
    errors: list[str] = []

    rentradar_enabled = _parse_bool(
        source,
        "RENTRADAR_ENABLED",
        default=True,
        errors=errors,
    )

    if not dry_run:
        _require(source, REQUIRED_LIVE_SECRETS, errors)
        if rentradar_enabled:
            _require(source, RENTRADAR_SECRETS, errors)

    headless = _parse_bool(source, "HEADLESS", default=True, errors=errors)
    send_run_summary = _parse_bool(
        source,
        "SEND_RUN_SUMMARY",
        default=True,
        errors=errors,
    )
    min_urgent_score = _parse_int(
        source,
        "MIN_URGENT_SCORE",
        default=85,
        errors=errors,
    )
    min_perfect_score = _parse_int(
        source,
        "MIN_PERFECT_SCORE",
        default=92,
        errors=errors,
    )
    max_alerts = _parse_int(
        source,
        "MAX_TELEGRAM_ALERTS_PER_RUN",
        default=10,
        errors=errors,
    )
    timezone_name = _get_optional(source, "TIMEZONE") or "Asia/Kolkata"

    _validate_timezone(timezone_name, errors)
    _validate_score("MIN_URGENT_SCORE", min_urgent_score, errors)
    _validate_score("MIN_PERFECT_SCORE", min_perfect_score, errors)
    if min_perfect_score < min_urgent_score:
        errors.append("MIN_PERFECT_SCORE must be greater than or equal to MIN_URGENT_SCORE")
    if max_alerts < 0:
        errors.append("MAX_TELEGRAM_ALERTS_PER_RUN must be greater than or equal to 0")

    if errors:
        raise SettingsError("; ".join(errors))

    return Settings(
        supabase_url=_get_optional(source, "SUPABASE_URL"),
        supabase_service_role_key=_get_optional(source, "SUPABASE_SERVICE_ROLE_KEY"),
        telegram_bot_token=_get_optional(source, "TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=_get_optional(source, "TELEGRAM_CHAT_ID"),
        rentradar_username=_get_optional(source, "RENTRADAR_USERNAME"),
        rentradar_password=_get_optional(source, "RENTRADAR_PASSWORD"),
        rentradar_enabled=rentradar_enabled,
        rentradar_start_url=_get_optional(source, "RENTRADAR_START_URL"),
        headless=headless,
        timezone=timezone_name,
        min_urgent_score=min_urgent_score,
        min_perfect_score=min_perfect_score,
        max_telegram_alerts_per_run=max_alerts,
        send_run_summary=send_run_summary,
        dry_run=dry_run,
    )


def _get_optional(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _require(env: Mapping[str, str], names: tuple[str, ...], errors: list[str]) -> None:
    for name in names:
        if _get_optional(env, name) is None:
            errors.append(f"{name} is required")


def _parse_bool(
    env: Mapping[str, str],
    name: str,
    *,
    default: bool,
    errors: list[str],
) -> bool:
    value = _get_optional(env, name)
    if value is None:
        return default

    normalized = value.lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False

    errors.append(f"{name} must be a boolean")
    return default


def _parse_int(
    env: Mapping[str, str],
    name: str,
    *,
    default: int,
    errors: list[str],
) -> int:
    value = _get_optional(env, name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        errors.append(f"{name} must be an integer")
        return default


def _validate_timezone(name: str, errors: list[str]) -> None:
    if ZoneInfo is None:
        if name not in {"Asia/Kolkata", "UTC"}:
            errors.append("TIMEZONE must be a valid IANA timezone")
        return

    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError:
        errors.append("TIMEZONE must be a valid IANA timezone")


def _validate_score(name: str, value: int, errors: list[str]) -> None:
    if not 0 <= value <= 100:
        errors.append(f"{name} must be between 0 and 100")
