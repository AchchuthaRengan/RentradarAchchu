"""Telegram message formatting and sending."""

from __future__ import annotations

import html
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

from core.logging_config import redact_text
from core.models import ListingBucket, ScoredListing
from core.settings import Settings


TelegramTransport = Callable[[str, bytes, float], Mapping[str, Any]]


class TelegramError(RuntimeError):
    """Raised for sanitized Telegram send failures."""


@dataclass(frozen=True)
class TelegramMessage:
    text: str
    parse_mode: str = "HTML"
    disable_web_page_preview: bool = False


class Telegramer:
    """Small Telegram Bot API sender with injectable transport."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: TelegramTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        if not settings.telegram_bot_token:
            raise TelegramError("TELEGRAM_BOT_TOKEN is required")
        if not settings.telegram_chat_id:
            raise TelegramError("TELEGRAM_CHAT_ID is required")

        self.bot_token = settings.telegram_bot_token
        self.chat_id = settings.telegram_chat_id
        self.timeout = timeout
        self.transport = transport or _urllib_telegram_transport
        self._secrets = settings.secret_values()

    def send_message(self, message: TelegramMessage | str) -> Mapping[str, Any]:
        payload_message = (
            message if isinstance(message, TelegramMessage) else TelegramMessage(str(message))
        )
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        body = urllib.parse.urlencode(
            {
                "chat_id": self.chat_id,
                "text": payload_message.text,
                "parse_mode": payload_message.parse_mode,
                "disable_web_page_preview": (
                    "true" if payload_message.disable_web_page_preview else "false"
                ),
            }
        ).encode("utf-8")
        try:
            response = self.transport(url, body, self.timeout)
        except Exception as exc:  # pragma: no cover - transport specifics vary
            raise TelegramError(redact_text(str(exc), self._secrets)) from exc

        if not response.get("ok"):
            description = response.get("description") or "Telegram send failed"
            raise TelegramError(redact_text(description, self._secrets))
        return response


def build_listing_alert_message(scored: ScoredListing) -> TelegramMessage:
    candidate = scored.candidate
    heading = "PERFECT - CALL NOW" if scored.bucket == ListingBucket.PERFECT else "URGENT RENTAL LEAD"
    lines = [
        f"<b>{_e(heading)}</b>",
        "",
        f"Source: {_e(candidate.source)}",
        f"Society: {_e(candidate.society or 'Ask')}",
        f"Area: {_e(candidate.area or 'Ask')}",
        f"Type: {_e(candidate.listing_type or 'Ask')}",
        f"Rent: {_money(candidate.rent)}",
        f"Deposit: {_money(candidate.deposit) if candidate.deposit is not None else 'Ask'}",
        f"Metro: {_metro(candidate.metro_walk_km)}",
        f"Furnished: {_e(candidate.furnishing or 'Ask')}",
        f"Score: {scored.score}/100",
    ]
    if scored.match_reasons:
        lines.extend(["", "<b>Why:</b>"])
        lines.extend(f"- {_e(reason)}" for reason in scored.match_reasons[:6])
    if scored.ask_prompts:
        lines.extend(["", "<b>Ask:</b>"])
        lines.extend(f"{index}. {_e(prompt)}" for index, prompt in enumerate(scored.ask_prompts[:5], 1))
    if candidate.source_url:
        lines.extend(["", f"Link: {_e(candidate.source_url)}"])
    return TelegramMessage("\n".join(lines), disable_web_page_preview=False)


def build_run_summary_message(counts: Mapping[str, Any]) -> TelegramMessage:
    lines = [
        "<b>Rental Radar Run</b>",
        "",
        f"Collected: {counts.get('collected', 0)}",
        f"New: {counts.get('new', 0)}",
        f"Perfect: {counts.get('perfect', 0)}",
        f"Urgent: {counts.get('urgent', 0)}",
        f"Good: {counts.get('good', 0)}",
        f"Maybe: {counts.get('maybe', 0)}",
        f"Rejected: {counts.get('rejected', 0)}",
    ]
    if counts.get("overflow"):
        lines.append(f"Alert cap overflow: {counts['overflow']}")
    if counts.get("top_source"):
        lines.append(f"Top source: {_e(counts['top_source'])}")
    if counts.get("noisy_source"):
        lines.append(f"Noisy source: {_e(counts['noisy_source'])}")
    return TelegramMessage("\n".join(lines), disable_web_page_preview=True)


def build_daily_digest_message(rows: list[Mapping[str, Any]]) -> TelegramMessage:
    lines = ["<b>Daily Rental Radar Digest</b>", ""]
    if not rows:
        lines.append("No useful listings today.")
        return TelegramMessage("\n".join(lines), disable_web_page_preview=True)

    for index, row in enumerate(rows[:10], 1):
        title = row.get("society") or row.get("title") or row.get("area") or "Listing"
        rent = _money(row.get("rent"))
        score = row.get("score", "?")
        lines.append(f"{index}. {_e(title)} - {rent} - {score}")
    return TelegramMessage("\n".join(lines), disable_web_page_preview=True)


def build_error_message(source: str, problem: str, impact: str = "Other sources continued") -> TelegramMessage:
    return TelegramMessage(
        "\n".join(
            [
                "<b>Rental Radar Source Error</b>",
                "",
                f"Source: {_e(source)}",
                f"Problem: {_e(problem)}",
                f"Impact: {_e(impact)}",
            ]
        ),
        disable_web_page_preview=True,
    )


def _urllib_telegram_transport(url: str, body: bytes, timeout: float) -> Mapping[str, Any]:
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TelegramError("Telegram returned invalid JSON") from exc
    if isinstance(parsed, dict):
        return parsed
    raise TelegramError("Telegram returned unexpected JSON")


def _money(value: Any) -> str:
    if value is None:
        return "Ask"
    try:
        return f"Rs {int(value):,}"
    except (TypeError, ValueError):
        return _e(value)


def _metro(value: float | None) -> str:
    if value is None:
        return "Verify"
    if value < 1:
        return f"~{int(round(value * 1000))}m"
    return f"~{value:g}km"


def _e(value: Any) -> str:
    return html.escape(str(value), quote=False)
