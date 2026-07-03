import json
import unittest
import urllib.parse

from core.db import DatabaseError, HttpResponse, SupabaseDB
from core.models import AlertType, RunStatus
from core.settings import Settings


def test_settings():
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-secret",
        telegram_bot_token="telegram-token",
        telegram_chat_id="chat-id",
        rentradar_username="rent-user",
        rentradar_password="rent-pass",
        dry_run=True,
    )


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "body": body.decode("utf-8") if body else None,
                "timeout": timeout,
            }
        )
        return self.responses.pop(0)


class SupabaseDBContractTests(unittest.TestCase):
    def test_upsert_listing_uses_external_key_conflict_and_updates_last_seen(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    201,
                    json.dumps(
                        [
                            {
                                "id": "listing-1",
                                "external_key": "rent-radar-1",
                                "source": "rentradar",
                            }
                        ]
                    ),
                )
            ]
        )
        db = SupabaseDB(test_settings(), transport=transport)

        row = db.upsert_listing(
            {
                "external_key": "rent-radar-1",
                "source": "rentradar",
                "title": "Whitefield room",
            }
        )

        self.assertEqual(row["id"], "listing-1")
        call = transport.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertIn("/rest/v1/listings", call["url"])
        self.assertIn("on_conflict=external_key", call["url"])
        self.assertEqual(
            call["headers"]["Prefer"],
            "resolution=merge-duplicates,return=representation",
        )
        payload = json.loads(call["body"])
        self.assertEqual(payload["external_key"], "rent-radar-1")
        self.assertIn("last_seen_at", payload)
        self.assertIn("first_seen_at", payload)

    def test_upsert_listing_requires_external_key(self):
        db = SupabaseDB(test_settings(), transport=FakeTransport([]))

        with self.assertRaises(DatabaseError) as raised:
            db.upsert_listing({"source": "manual"})

        self.assertEqual(str(raised.exception), "external_key is required")

    def test_create_alert_event_uses_unique_telegram_key(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    201,
                    json.dumps(
                        [
                            {
                                "id": "alert-1",
                                "listing_id": "listing-1",
                                "alert_type": "PERFECT",
                                "channel": "telegram",
                            }
                        ]
                    ),
                )
            ]
        )
        db = SupabaseDB(test_settings(), transport=transport)

        row = db.create_alert_event(
            listing_id="listing-1",
            alert_type=AlertType.PERFECT,
            message_hash="hash-1",
        )

        self.assertEqual(row["id"], "alert-1")
        call = transport.calls[0]
        self.assertIn("on_conflict=listing_id,alert_type,channel", call["url"])
        self.assertEqual(
            call["headers"]["Prefer"],
            "resolution=ignore-duplicates,return=representation",
        )
        payload = json.loads(call["body"])
        self.assertEqual(payload["channel"], "telegram")
        self.assertEqual(payload["alert_type"], "PERFECT")

    def test_duplicate_alert_event_returns_none(self):
        db = SupabaseDB(test_settings(), transport=FakeTransport([HttpResponse(201, "[]")]))

        result = db.create_alert_event(
            listing_id="listing-1",
            alert_type="URGENT",
            message_hash="hash-1",
        )

        self.assertIsNone(result)

    def test_job_and_source_runs_map_to_models(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    201,
                    json.dumps(
                        [
                            {
                                "id": "job-1",
                                "job_name": "collect",
                                "status": "started",
                                "started_at": "2026-07-03T00:00:00+00:00",
                            }
                        ]
                    ),
                ),
                HttpResponse(
                    201,
                    json.dumps(
                        [
                            {
                                "id": "source-1",
                                "job_run_id": "job-1",
                                "source_name": "manual",
                                "status": "started",
                                "started_at": "2026-07-03T00:01:00+00:00",
                            }
                        ]
                    ),
                ),
            ]
        )
        db = SupabaseDB(test_settings(), transport=transport)

        job_run = db.create_job_run("collect")
        source_run = db.create_source_run("manual", job_run_id=job_run.id)

        self.assertEqual(job_run.id, "job-1")
        self.assertEqual(job_run.status, RunStatus.STARTED)
        self.assertEqual(source_run.id, "source-1")
        self.assertEqual(source_run.job_run_id, "job-1")
        self.assertEqual(source_run.status, RunStatus.STARTED)

    def test_finish_run_errors_are_redacted(self):
        transport = FakeTransport([HttpResponse(200, json.dumps([{"id": "job-1"}]))])
        db = SupabaseDB(test_settings(), transport=transport)

        db.finish_job_run(
            "job-1",
            status="failed",
            error_message="bad service-role-secret telegram-token rent-pass",
        )

        payload = json.loads(transport.calls[0]["body"])
        self.assertNotIn("service-role-secret", payload["error_message"])
        self.assertNotIn("telegram-token", payload["error_message"])
        self.assertNotIn("rent-pass", payload["error_message"])
        self.assertEqual(payload["error_message"].count("[REDACTED]"), 3)

    def test_http_errors_are_redacted(self):
        transport = FakeTransport(
            [HttpResponse(500, "failed with service-role-secret and telegram-token")]
        )
        db = SupabaseDB(test_settings(), transport=transport)

        with self.assertRaises(DatabaseError) as raised:
            db.get_daily_digest_listings()

        message = str(raised.exception)
        self.assertNotIn("service-role-secret", message)
        self.assertNotIn("telegram-token", message)
        self.assertIn("[REDACTED]", message)

    def test_daily_digest_query_is_quality_bucket_limited(self):
        transport = FakeTransport([HttpResponse(200, "[]")])
        db = SupabaseDB(test_settings(), transport=transport)

        rows = db.get_daily_digest_listings(limit=5)

        self.assertEqual(rows, [])
        query = urllib.parse.urlparse(transport.calls[0]["url"]).query
        self.assertIn("bucket=in.(PERFECT,URGENT,CALL_NOW,GOOD,MAYBE)", query)
        self.assertIn("order=score.desc,first_seen_at.desc", query)
        self.assertIn("limit=5", query)

    def test_record_source_stats_uses_rpc_and_redacts_error(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    200,
                    json.dumps(
                        [
                            {
                                "name": "manual_import",
                                "total_new_listings": 2,
                                "useful_rate": 0.5,
                            }
                        ]
                    ),
                )
            ]
        )
        db = SupabaseDB(test_settings(), transport=transport)

        row = db.record_source_stats(
            name="manual_import",
            mode="manual",
            enabled=True,
            frequency_minutes=15,
            new_count=2,
            perfect_count=1,
            urgent_count=0,
            good_count=0,
            maybe_count=1,
            rejected_count=0,
            status="success",
            error="bad service-role-secret",
        )

        self.assertEqual(row["name"], "manual_import")
        call = transport.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertIn("/rest/v1/rpc/record_source_stats", call["url"])
        payload = json.loads(call["body"])
        self.assertEqual(payload["p_maybe_count"], 1)
        self.assertNotIn("service-role-secret", payload["p_error"])
        self.assertIn("[REDACTED]", payload["p_error"])

    def test_schema_contains_required_tables_and_constraints(self):
        with open("db/schema.sql", "r", encoding="utf-8") as schema_file:
            schema = schema_file.read()

        for table_name in ("listings", "alert_events", "job_runs", "source_runs", "sources"):
            self.assertIn(f"create table if not exists {table_name}", schema)

        self.assertIn("external_key text not null unique", schema)
        self.assertIn("unique(listing_id, alert_type, channel)", schema)
        self.assertIn("constraint chk_alert_events_channel check (channel = 'telegram')", schema)
        self.assertIn("maybe_count int not null default 0", schema)
        self.assertIn("create or replace function record_source_stats", schema)
        self.assertIn("calculated_useful_rate", schema)
        self.assertNotIn("email", schema.lower())
        self.assertNotIn("whatsapp", schema.lower())
        self.assertNotIn("sqlite", schema.lower())


if __name__ == "__main__":
    unittest.main()
