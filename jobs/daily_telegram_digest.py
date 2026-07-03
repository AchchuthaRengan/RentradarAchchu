"""Daily Telegram digest job."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import SupabaseDB
from core.models import RunStatus
from core.settings import Settings, load_settings
from core.telegramer import Telegramer, build_daily_digest_message
from jobs.collect_and_telegram import DryRunDB, DryRunTelegramer


def run_daily_digest(*, settings: Settings, db: Any, telegramer: Any, limit: int = 10) -> dict[str, Any]:
    job_run = db.create_job_run("daily_telegram_digest")
    rows = db.get_daily_digest_listings(limit=limit)
    telegramer.send_message(build_daily_digest_message(rows))
    db.finish_job_run(
        job_run.id,
        status=RunStatus.SUCCESS.value,
        collected_count=len(rows),
        new_count=0,
        perfect_count=sum(1 for row in rows if row.get("bucket") == "PERFECT"),
        urgent_count=sum(1 for row in rows if row.get("bucket") in {"URGENT", "CALL_NOW"}),
        good_count=sum(1 for row in rows if row.get("bucket") == "GOOD"),
        maybe_count=sum(1 for row in rows if row.get("bucket") == "MAYBE"),
        rejected_count=0,
        telegram_sent_count=1,
    )
    return {"sent": 1, "listed": len(rows)}


class DryRunDigestDB(DryRunDB):
    def get_daily_digest_listings(self, *, limit: int = 10) -> list[dict[str, Any]]:
        return list(self.listings.values())[:limit]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args(argv)

    settings = load_settings(dry_run=args.dry_run)
    if args.dry_run:
        db = DryRunDigestDB()
        telegramer = DryRunTelegramer()
    else:
        db = SupabaseDB(settings)
        telegramer = Telegramer(settings)

    result = run_daily_digest(
        settings=settings,
        db=db,
        telegramer=telegramer,
        limit=args.limit,
    )
    print(f"Daily digest complete: listed={result['listed']} sent={result['sent']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
