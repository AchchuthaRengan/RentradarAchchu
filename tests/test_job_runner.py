import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from collectors.base import Collector, CollectorConfig, successful_result
from collectors.registry import CollectorRegistry
from core.models import ListingCandidate, RunStatus
from core.settings import Settings
from jobs.collect_and_telegram import DryRunDB, run_collect_and_telegram, main as collect_main


def settings(send_summary=True, max_alerts=10):
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-secret",
        telegram_bot_token="telegram-token-secret",
        telegram_chat_id="chat-id-secret",
        rentradar_username="rent-user",
        rentradar_password="rent-pass",
        send_run_summary=send_summary,
        max_telegram_alerts_per_run=max_alerts,
        dry_run=True,
    )


class RecordingDB(DryRunDB):
    def __init__(self):
        super().__init__()
        self.events = []
        self.finished_jobs = []
        self.finished_sources = []
        self.source_stats = []

    def upsert_listing(self, listing):
        self.events.append(("upsert_listing", listing["external_key"]))
        return super().upsert_listing(listing)

    def create_alert_event(self, **fields):
        self.events.append(("create_alert_event", fields["listing_id"]))
        return super().create_alert_event(**fields)

    def finish_job_run(self, job_run_id, **fields):
        self.finished_jobs.append((job_run_id, fields))
        return super().finish_job_run(job_run_id, **fields)

    def finish_source_run(self, source_run_id, **fields):
        self.finished_sources.append((source_run_id, fields))
        return super().finish_source_run(source_run_id, **fields)

    def record_source_stats(self, **fields):
        self.source_stats.append(fields)
        return super().record_source_stats(**fields)


class RecordingTelegramer:
    def __init__(self):
        self.messages = []
        self.events = []

    def send_message(self, message):
        self.events.append(("send_message", getattr(message, "text", str(message))))
        self.messages.append(message)
        return {"ok": True}


class FailingCollector(Collector):
    source_name = "failing"

    def collect(self):
        raise RuntimeError("selector exploded")


class WorkingCollector(Collector):
    source_name = "working"

    def collect(self):
        return successful_result(
            self.source_name,
            [
                ListingCandidate(
                    source=self.source_name,
                    raw_text=(
                        "Private room in fully furnished 3BHK at Prestige Shantiniketan "
                        "Whitefield. Rent 19k, deposit 60k. 400m from metro. Cook maid balcony."
                    ),
                )
            ],
        )


class JobRunnerTests(unittest.TestCase):
    def test_collect_job_stores_before_alerting_and_sends_summary(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "manual.txt"
            path.write_text(
                """
---POST---
source_url: https://example.com/lead
text:
Private room in fully furnished 3BHK at Prestige Shantiniketan Whitefield.
Rent 19k, deposit 60k. 400m from metro. Cook maid balcony.
---END---
""",
                encoding="utf-8",
            )
            db = RecordingDB()
            telegramer = RecordingTelegramer()

            summary = run_collect_and_telegram(
                settings=settings(send_summary=True),
                db=db,
                telegramer=telegramer,
                collector_configs=[
                    CollectorConfig(name="manual_import", path=str(path)),
                ],
            )

        self.assertEqual(summary.collected, 1)
        self.assertEqual(summary.new, 1)
        self.assertGreaterEqual(summary.telegram_sent, 1)
        self.assertEqual(db.finished_jobs[-1][1]["status"], RunStatus.SUCCESS.value)
        self.assertEqual(db.source_stats[0]["name"], "manual_import")
        self.assertEqual(db.source_stats[0]["new_count"], 1)
        self.assertEqual(db.source_stats[0]["perfect_count"], 1)
        event_names = [event[0] for event in db.events]
        self.assertLess(event_names.index("upsert_listing"), event_names.index("create_alert_event"))
        self.assertTrue(any("Rental Radar Run" in message.text for message in telegramer.messages))

    def test_collect_job_records_source_runs_and_continues_after_failure(self):
        registry = CollectorRegistry({"failing": FailingCollector, "working": WorkingCollector})
        db = RecordingDB()
        telegramer = RecordingTelegramer()

        summary = run_collect_and_telegram(
            settings=settings(send_summary=True),
            db=db,
            telegramer=telegramer,
            registry=registry,
            collector_configs=[
                CollectorConfig(name="failing"),
                CollectorConfig(name="working"),
            ],
        )

        self.assertEqual(summary.collected, 1)
        self.assertEqual(len(summary.source_errors), 1)
        self.assertEqual(db.finished_jobs[-1][1]["status"], RunStatus.PARTIAL.value)
        self.assertEqual(len(db.finished_sources), 2)
        self.assertEqual(db.finished_sources[0][1]["status"], RunStatus.FAILED.value)
        self.assertEqual(db.finished_sources[1][1]["status"], RunStatus.SUCCESS.value)
        self.assertEqual(db.source_stats[0]["name"], "failing")
        self.assertEqual(db.source_stats[0]["status"], RunStatus.FAILED)
        self.assertEqual(db.source_stats[1]["name"], "working")
        self.assertEqual(db.source_stats[1]["status"], RunStatus.SUCCESS)
        self.assertTrue(any("Rental Radar Source Error" in message.text for message in telegramer.messages))

    def test_bad_manual_block_records_source_warning_without_source_error_alert(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "manual.txt"
            path.write_text(
                """
---POST---
source_url: https://example.com/bad
---END---
---POST---
text:
Fully furnished 1BHK Hoodi. Rent 20k, deposit 60k.
---END---
""",
                encoding="utf-8",
            )
            db = RecordingDB()
            telegramer = RecordingTelegramer()

            summary = run_collect_and_telegram(
                settings=settings(send_summary=True),
                db=db,
                telegramer=telegramer,
                collector_configs=[
                    CollectorConfig(name="manual_import", path=str(path)),
                ],
            )

        self.assertEqual(summary.source_errors, [])
        self.assertIn("Skipped post 1", db.finished_sources[0][1]["error_message"])
        self.assertFalse(any("Rental Radar Source Error" in message.text for message in telegramer.messages))

    def test_collect_dry_run_main_executes_without_live_secrets(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(collect_main(["--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
