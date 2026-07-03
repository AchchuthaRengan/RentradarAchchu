"""Supabase PostgREST client for Rental Radar persistence."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Mapping, Optional

from core.logging_config import redact_text
from core.models import AlertChannel, AlertType, JobRun, RunStatus, SourceRun
from core.settings import Settings


JsonObject = Dict[str, Any]


class DatabaseError(RuntimeError):
    """Raised for sanitized database client errors."""


@dataclass(frozen=True)
class HttpResponse:
    status_code: int
    body: str = ""


Transport = Callable[[str, str, Mapping[str, str], Optional[bytes], float], HttpResponse]


def utc_iso(value: datetime | None = None) -> str:
    """Return an ISO-8601 UTC timestamp suitable for timestamptz columns."""
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc).isoformat()


class SupabaseDB:
    """Small PostgREST wrapper with testable transport injection."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: Transport | None = None,
        timeout: float = 30.0,
    ) -> None:
        if not settings.supabase_url:
            raise DatabaseError("SUPABASE_URL is required")
        if not settings.supabase_service_role_key:
            raise DatabaseError("SUPABASE_SERVICE_ROLE_KEY is required")

        self.supabase_url = settings.supabase_url.rstrip("/")
        self.service_role_key = settings.supabase_service_role_key
        self.timeout = timeout
        self.transport = transport or _urllib_transport
        self._secrets = settings.secret_values()

    def upsert_listing(self, listing: Mapping[str, Any]) -> JsonObject:
        """Insert or update a listing by external_key."""
        payload = dict(listing)
        external_key = payload.get("external_key")
        if not external_key:
            raise DatabaseError("external_key is required")

        payload["last_seen_at"] = utc_iso()
        payload.setdefault("first_seen_at", payload["last_seen_at"])

        rows = self._request(
            "POST",
            "listings",
            payload=payload,
            query={"on_conflict": "external_key"},
            prefer="resolution=merge-duplicates,return=representation",
        )
        return _single_row(rows, "listings upsert returned no rows")

    def create_alert_event(
        self,
        *,
        listing_id: str,
        alert_type: AlertType | str,
        message_hash: str,
        channel: AlertChannel | str = AlertChannel.TELEGRAM,
        status: str = "pending",
    ) -> JsonObject | None:
        """Create an alert event once; duplicate keys return None."""
        payload = {
            "listing_id": listing_id,
            "alert_type": _enum_value(alert_type),
            "channel": _enum_value(channel),
            "message_hash": message_hash,
            "attempted_at": utc_iso(),
            "status": status,
        }
        rows = self._request(
            "POST",
            "alert_events",
            payload=payload,
            query={"on_conflict": "listing_id,alert_type,channel"},
            prefer="resolution=ignore-duplicates,return=representation",
        )
        return rows[0] if rows else None

    def mark_alert_event_sent(self, alert_event_id: str) -> JsonObject:
        rows = self._request(
            "PATCH",
            "alert_events",
            payload={"status": "sent", "sent_at": utc_iso(), "error": None},
            query={"id": f"eq.{alert_event_id}"},
            prefer="return=representation",
        )
        return _single_row(rows, "alert event update returned no rows")

    def mark_alert_event_failed(self, alert_event_id: str, error: str) -> JsonObject:
        rows = self._request(
            "PATCH",
            "alert_events",
            payload={"status": "failed", "error": _safe_error(error, self._secrets)},
            query={"id": f"eq.{alert_event_id}"},
            prefer="return=representation",
        )
        return _single_row(rows, "alert event update returned no rows")

    def mark_listing_telegram_sent(self, listing_id: str) -> JsonObject:
        rows = self._request(
            "PATCH",
            "listings",
            payload={
                "telegram_sent": True,
                "telegram_sent_at": utc_iso(),
                "telegram_error": None,
            },
            query={"id": f"eq.{listing_id}"},
            prefer="return=representation",
        )
        return _single_row(rows, "listing telegram update returned no rows")

    def mark_listing_telegram_failed(self, listing_id: str, error: str) -> JsonObject:
        rows = self._request(
            "PATCH",
            "listings",
            payload={"telegram_error": _safe_error(error, self._secrets)},
            query={"id": f"eq.{listing_id}"},
            prefer="return=representation",
        )
        return _single_row(rows, "listing telegram update returned no rows")

    def create_job_run(self, job_name: str, status: RunStatus | str = RunStatus.STARTED) -> JobRun:
        rows = self._request(
            "POST",
            "job_runs",
            payload={"job_name": job_name, "status": _enum_value(status), "started_at": utc_iso()},
            prefer="return=representation",
        )
        row = _single_row(rows, "job run create returned no rows")
        return JobRun(
            id=row.get("id"),
            job_name=row["job_name"],
            status=RunStatus(row["status"]),
            started_at=_parse_timestamp(row.get("started_at")),
            finished_at=_parse_timestamp(row.get("finished_at")),
            collected_count=row.get("collected_count", 0),
            new_count=row.get("new_count", 0),
            perfect_count=row.get("perfect_count", 0),
            urgent_count=row.get("urgent_count", 0),
            good_count=row.get("good_count", 0),
            maybe_count=row.get("maybe_count", 0),
            rejected_count=row.get("rejected_count", 0),
            telegram_sent_count=row.get("telegram_sent_count", 0),
            error_message=row.get("error_message"),
        )

    def finish_job_run(self, job_run_id: str, **fields: Any) -> JsonObject:
        payload = dict(fields)
        payload["finished_at"] = utc_iso()
        if "error_message" in payload and payload["error_message"]:
            payload["error_message"] = _safe_error(payload["error_message"], self._secrets)
        rows = self._request(
            "PATCH",
            "job_runs",
            payload=payload,
            query={"id": f"eq.{job_run_id}"},
            prefer="return=representation",
        )
        return _single_row(rows, "job run update returned no rows")

    def create_source_run(
        self,
        source_name: str,
        *,
        job_run_id: str | None = None,
        status: RunStatus | str = RunStatus.STARTED,
    ) -> SourceRun:
        payload = {
            "source_name": source_name,
            "job_run_id": job_run_id,
            "status": _enum_value(status),
            "started_at": utc_iso(),
        }
        rows = self._request(
            "POST",
            "source_runs",
            payload=payload,
            prefer="return=representation",
        )
        row = _single_row(rows, "source run create returned no rows")
        return SourceRun(
            id=row.get("id"),
            job_run_id=row.get("job_run_id"),
            source_name=row["source_name"],
            status=RunStatus(row["status"]),
            started_at=_parse_timestamp(row.get("started_at")),
            finished_at=_parse_timestamp(row.get("finished_at")),
            collected_count=row.get("collected_count", 0),
            new_count=row.get("new_count", 0),
            perfect_count=row.get("perfect_count", 0),
            urgent_count=row.get("urgent_count", 0),
            good_count=row.get("good_count", 0),
            maybe_count=row.get("maybe_count", 0),
            rejected_count=row.get("rejected_count", 0),
            error_message=row.get("error_message"),
        )

    def finish_source_run(self, source_run_id: str, **fields: Any) -> JsonObject:
        payload = dict(fields)
        payload["finished_at"] = utc_iso()
        if "error_message" in payload and payload["error_message"]:
            payload["error_message"] = _safe_error(payload["error_message"], self._secrets)
        rows = self._request(
            "PATCH",
            "source_runs",
            payload=payload,
            query={"id": f"eq.{source_run_id}"},
            prefer="return=representation",
        )
        return _single_row(rows, "source run update returned no rows")

    def upsert_source_stats(self, source: Mapping[str, Any]) -> JsonObject:
        payload = dict(source)
        if not payload.get("name"):
            raise DatabaseError("source name is required")
        payload["updated_at"] = utc_iso()

        rows = self._request(
            "POST",
            "sources",
            payload=payload,
            query={"on_conflict": "name"},
            prefer="resolution=merge-duplicates,return=representation",
        )
        return _single_row(rows, "source stats upsert returned no rows")

    def record_source_stats(
        self,
        *,
        name: str,
        mode: str,
        enabled: bool,
        frequency_minutes: int,
        new_count: int,
        perfect_count: int,
        urgent_count: int,
        good_count: int,
        maybe_count: int,
        rejected_count: int,
        status: RunStatus | str,
        error: str | None = None,
    ) -> JsonObject:
        payload = {
            "p_name": name,
            "p_mode": mode,
            "p_enabled": enabled,
            "p_frequency_minutes": frequency_minutes,
            "p_new_count": new_count,
            "p_perfect_count": perfect_count,
            "p_urgent_count": urgent_count,
            "p_good_count": good_count,
            "p_maybe_count": maybe_count,
            "p_rejected_count": rejected_count,
            "p_status": _enum_value(status),
            "p_error": _safe_error(error, self._secrets) if error else None,
        }
        rows = self._request(
            "POST",
            "rpc/record_source_stats",
            payload=payload,
        )
        return _single_row(rows, "source stats update returned no rows")

    def get_daily_digest_listings(self, *, limit: int = 10) -> list[JsonObject]:
        return self._request(
            "GET",
            "listings",
            query={
                "select": (
                    "id,source,source_url,title,area,society,bhk,listing_type,"
                    "rent,deposit,score,bucket,alert_level,match_reasons,ask_prompts"
                ),
                "bucket": "in.(PERFECT,URGENT,CALL_NOW,GOOD,MAYBE)",
                "order": "score.desc,first_seen_at.desc",
                "limit": str(limit),
            },
        )

    def _request(
        self,
        method: str,
        table: str,
        *,
        payload: Mapping[str, Any] | None = None,
        query: Mapping[str, str] | None = None,
        prefer: str | None = None,
    ) -> list[JsonObject]:
        url = self._url(table, query)
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
            "Accept": "application/json",
        }
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if prefer:
            headers["Prefer"] = prefer

        try:
            response = self.transport(method, url, headers, body, self.timeout)
        except Exception as exc:  # pragma: no cover - exact transport failures vary
            raise DatabaseError(_safe_error(str(exc), self._secrets)) from exc

        if response.status_code < 200 or response.status_code >= 300:
            detail = response.body or f"HTTP {response.status_code}"
            raise DatabaseError(_safe_error(detail, self._secrets))

        if not response.body:
            return []
        try:
            parsed = json.loads(response.body)
        except json.JSONDecodeError as exc:
            raise DatabaseError("Supabase returned invalid JSON") from exc
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            return [parsed]
        raise DatabaseError("Supabase returned unexpected JSON")

    def _url(self, table: str, query: Mapping[str, str] | None = None) -> str:
        url = f"{self.supabase_url}/rest/v1/{table}"
        if not query:
            return url
        encoded = urllib.parse.urlencode(query, safe="(),.*")
        return f"{url}?{encoded}"


def _urllib_transport(
    method: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes | None,
    timeout: float,
) -> HttpResponse:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read().decode("utf-8")
            return HttpResponse(status_code=response.status, body=data)
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        return HttpResponse(status_code=exc.code, body=body_text)


def _single_row(rows: list[JsonObject], empty_message: str) -> JsonObject:
    if not rows:
        raise DatabaseError(empty_message)
    return rows[0]


def _enum_value(value: Any) -> str:
    return getattr(value, "value", value)


def _safe_error(error: Any, secrets: tuple[str, ...]) -> str:
    return redact_text(error, secrets)


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
