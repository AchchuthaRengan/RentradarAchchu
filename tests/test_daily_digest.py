import unittest
from contextlib import redirect_stdout
from io import StringIO

from core.models import RunStatus
from jobs.daily_telegram_digest import DryRunDigestDB, main as digest_main, run_daily_digest
from test_job_runner import RecordingTelegramer, settings


class RecordingDigestDB(DryRunDigestDB):
    def __init__(self):
        super().__init__()
        self.finished_jobs = []
        self.digest_rows = [
            {
                "id": "listing-1",
                "society": "Prestige Shantiniketan",
                "rent": 19500,
                "score": 94,
                "bucket": "PERFECT",
            },
            {
                "id": "listing-2",
                "title": "Hoodi 1BHK",
                "rent": 20000,
                "score": 88,
                "bucket": "CALL_NOW",
            },
        ]

    def get_daily_digest_listings(self, *, limit=10):
        return self.digest_rows[:limit]

    def finish_job_run(self, job_run_id, **fields):
        self.finished_jobs.append((job_run_id, fields))
        return super().finish_job_run(job_run_id, **fields)


class DailyDigestTests(unittest.TestCase):
    def test_daily_digest_sends_top_rows_and_records_job(self):
        db = RecordingDigestDB()
        telegramer = RecordingTelegramer()

        result = run_daily_digest(
            settings=settings(),
            db=db,
            telegramer=telegramer,
            limit=10,
        )

        self.assertEqual(result, {"sent": 1, "listed": 2})
        self.assertEqual(len(telegramer.messages), 1)
        self.assertIn("Daily Rental Radar Digest", telegramer.messages[0].text)
        self.assertIn("Prestige Shantiniketan", telegramer.messages[0].text)
        self.assertEqual(db.finished_jobs[-1][1]["status"], RunStatus.SUCCESS.value)
        self.assertEqual(db.finished_jobs[-1][1]["telegram_sent_count"], 1)
        self.assertEqual(db.finished_jobs[-1][1]["perfect_count"], 1)
        self.assertEqual(db.finished_jobs[-1][1]["urgent_count"], 1)

    def test_daily_digest_dry_run_main_executes_without_live_secrets(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(digest_main(["--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
