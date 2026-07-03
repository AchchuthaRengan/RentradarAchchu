import unittest

from core.alert_router import instant_alert_type, route_instant_alerts
from core.models import AlertType, ListingBucket, ListingCandidate, ScoredListing
from core.settings import Settings


def settings(max_alerts=10):
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-secret",
        telegram_bot_token="telegram-token-secret",
        telegram_chat_id="chat-id-secret",
        rentradar_username="rent-user",
        rentradar_password="rent-pass",
        max_telegram_alerts_per_run=max_alerts,
        dry_run=True,
    )


def scored(bucket, score, listing_id):
    return ScoredListing(
        candidate=ListingCandidate(
            source="manual",
            raw_text="x",
            title=f"Listing {listing_id}",
            rent=19000,
            deposit=60000,
            raw_payload={"id": listing_id},
        ),
        score=score,
        bucket=bucket,
        match_reasons=["Rent <= Rs 20k"],
        ask_prompts=["Ask cook availability"],
    )


class FakeDB:
    def __init__(self, duplicate_ids=None):
        self.duplicate_ids = set(duplicate_ids or [])
        self.created_events = []
        self.sent_events = []
        self.failed_events = []
        self.sent_listings = []
        self.failed_listings = []

    def create_alert_event(
        self,
        *,
        listing_id,
        alert_type,
        message_hash,
        channel="telegram",
        status="pending",
    ):
        self.created_events.append(
            {
                "listing_id": listing_id,
                "alert_type": getattr(alert_type, "value", alert_type),
                "message_hash": message_hash,
                "channel": channel,
                "status": status,
            }
        )
        if listing_id in self.duplicate_ids:
            return None
        return {"id": f"event-{listing_id}"}

    def mark_alert_event_sent(self, alert_event_id):
        self.sent_events.append(alert_event_id)
        return {"id": alert_event_id}

    def mark_alert_event_failed(self, alert_event_id, error):
        self.failed_events.append((alert_event_id, error))
        return {"id": alert_event_id}

    def mark_listing_telegram_sent(self, listing_id):
        self.sent_listings.append(listing_id)
        return {"id": listing_id}

    def mark_listing_telegram_failed(self, listing_id, error):
        self.failed_listings.append((listing_id, error))
        return {"id": listing_id}


class FakeTelegramer:
    def __init__(self, fail=False):
        self.fail = fail
        self.messages = []

    def send_message(self, message):
        self.messages.append(message)
        if self.fail:
            raise RuntimeError("telegram failed")
        return {"ok": True}


class AlertRoutingTests(unittest.TestCase):
    def test_only_perfect_urgent_and_call_now_are_instant_alerts(self):
        self.assertEqual(
            instant_alert_type(scored(ListingBucket.PERFECT, 94, "p")),
            AlertType.PERFECT,
        )
        self.assertEqual(
            instant_alert_type(scored(ListingBucket.CALL_NOW, 88, "c")),
            AlertType.CALL_NOW,
        )
        self.assertEqual(
            instant_alert_type(scored(ListingBucket.URGENT, 88, "u")),
            AlertType.URGENT,
        )
        self.assertIsNone(instant_alert_type(scored(ListingBucket.GOOD, 80, "g")))
        self.assertIsNone(instant_alert_type(scored(ListingBucket.MAYBE, 60, "m")))
        self.assertIsNone(instant_alert_type(scored(ListingBucket.REJECTED, 0, "r")))

    def test_routes_only_instant_buckets_to_telegram(self):
        db = FakeDB()
        telegramer = FakeTelegramer()

        result = route_instant_alerts(
            [
                scored(ListingBucket.PERFECT, 94, "p"),
                scored(ListingBucket.CALL_NOW, 88, "c"),
                scored(ListingBucket.GOOD, 80, "g"),
                scored(ListingBucket.MAYBE, 60, "m"),
            ],
            db=db,
            telegramer=telegramer,
            settings=settings(),
        )

        self.assertEqual(result.sent_count, 2)
        self.assertEqual(result.skipped_count, 2)
        self.assertEqual(len(telegramer.messages), 2)
        self.assertEqual([event["alert_type"] for event in db.created_events], ["PERFECT", "CALL_NOW"])
        self.assertEqual(db.sent_listings, ["p", "c"])

    def test_duplicate_alert_event_blocks_send(self):
        db = FakeDB(duplicate_ids={"p"})
        telegramer = FakeTelegramer()

        result = route_instant_alerts(
            [scored(ListingBucket.PERFECT, 94, "p")],
            db=db,
            telegramer=telegramer,
            settings=settings(),
        )

        self.assertEqual(result.duplicate_count, 1)
        self.assertEqual(result.sent_count, 0)
        self.assertEqual(telegramer.messages, [])

    def test_max_alerts_per_run_caps_sends(self):
        db = FakeDB()
        telegramer = FakeTelegramer()

        result = route_instant_alerts(
            [
                scored(ListingBucket.PERFECT, 96, "a"),
                scored(ListingBucket.PERFECT, 95, "b"),
                scored(ListingBucket.CALL_NOW, 88, "c"),
            ],
            db=db,
            telegramer=telegramer,
            settings=settings(max_alerts=2),
        )

        self.assertEqual(result.sent_count, 2)
        self.assertEqual(result.capped_count, 1)
        self.assertEqual(len(telegramer.messages), 2)
        self.assertEqual(db.sent_listings, ["a", "b"])

    def test_send_failure_records_failed_event_and_listing(self):
        db = FakeDB()
        telegramer = FakeTelegramer(fail=True)

        result = route_instant_alerts(
            [scored(ListingBucket.PERFECT, 94, "p")],
            db=db,
            telegramer=telegramer,
            settings=settings(),
        )

        self.assertEqual(result.failed_count, 1)
        self.assertEqual(result.sent_count, 0)
        self.assertEqual(db.failed_events[0][0], "event-p")
        self.assertEqual(db.failed_listings[0][0], "p")

    def test_alerting_requires_persisted_listing_id(self):
        item = ScoredListing(
            candidate=ListingCandidate(source="manual", raw_text="x"),
            score=94,
            bucket=ListingBucket.PERFECT,
        )

        with self.assertRaises(ValueError):
            route_instant_alerts(
                [item],
                db=FakeDB(),
                telegramer=FakeTelegramer(),
                settings=settings(),
            )


if __name__ == "__main__":
    unittest.main()
