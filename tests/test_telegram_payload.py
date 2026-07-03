import json
import unittest
import urllib.parse

from core.models import ListingBucket, ListingCandidate, ScoredListing
from core.settings import Settings
from core.telegramer import (
    TelegramError,
    TelegramMessage,
    Telegramer,
    build_daily_digest_message,
    build_error_message,
    build_listing_alert_message,
    build_run_summary_message,
)


def settings():
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-secret",
        telegram_bot_token="telegram-token-secret",
        telegram_chat_id="chat-id-secret",
        rentradar_username="rent-user",
        rentradar_password="rent-pass",
        dry_run=True,
    )


class FakeTelegramTransport:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def __call__(self, url, body, timeout):
        self.calls.append({"url": url, "body": body.decode("utf-8"), "timeout": timeout})
        return self.response


def scored_listing(bucket=ListingBucket.PERFECT, score=94):
    candidate = ListingCandidate(
        source="manual",
        source_url="https://example.com/listing?x=<tag>",
        raw_text="raw",
        title="Room <good>",
        area="Whitefield",
        society="Prestige <Shantiniketan>",
        bhk=3,
        listing_type="private_room",
        rent=19500,
        deposit=60000,
        furnishing="fully furnished",
        metro_walk_km=0.4,
        raw_payload={"id": "listing-1"},
    )
    return ScoredListing(
        candidate=candidate,
        score=score,
        bucket=bucket,
        match_reasons=["Rent <= Rs 20k", "Premium/gated society signal"],
        ask_prompts=["Ask cook availability", "Ask maid availability"],
    )


class TelegramPayloadTests(unittest.TestCase):
    def test_listing_alert_message_is_compact_and_escaped(self):
        message = build_listing_alert_message(scored_listing())

        self.assertIsInstance(message, TelegramMessage)
        self.assertEqual(message.parse_mode, "HTML")
        self.assertIn("<b>PERFECT - CALL NOW</b>", message.text)
        self.assertIn("Prestige &lt;Shantiniketan&gt;", message.text)
        self.assertIn("Rs 19,500", message.text)
        self.assertIn("~400m", message.text)
        self.assertIn("Ask cook availability", message.text)
        self.assertNotIn("Prestige <Shantiniketan>", message.text)

    def test_run_summary_message_counts_without_spam(self):
        message = build_run_summary_message(
            {
                "collected": 42,
                "new": 11,
                "perfect": 1,
                "urgent": 3,
                "good": 5,
                "maybe": 2,
                "rejected": 31,
                "overflow": 4,
            }
        )

        self.assertIn("Rental Radar Run", message.text)
        self.assertIn("Collected: 42", message.text)
        self.assertIn("Alert cap overflow: 4", message.text)
        self.assertTrue(message.disable_web_page_preview)

    def test_daily_digest_renders_top_listings(self):
        message = build_daily_digest_message(
            [
                {"society": "Prestige Shantiniketan", "rent": 19500, "score": 94},
                {"title": "Hoodi 1BHK", "rent": 20000, "score": 88},
            ]
        )

        self.assertIn("Daily Rental Radar Digest", message.text)
        self.assertIn("1. Prestige Shantiniketan - Rs 19,500 - 94", message.text)
        self.assertIn("2. Hoodi 1BHK - Rs 20,000 - 88", message.text)

    def test_error_message_is_telegram_only_status_payload(self):
        message = build_error_message("RentRadar", "Login selector not found")

        self.assertIn("Rental Radar Source Error", message.text)
        self.assertIn("Source: RentRadar", message.text)
        self.assertIn("Other sources continued", message.text)

    def test_send_message_posts_expected_payload(self):
        transport = FakeTelegramTransport({"ok": True, "result": {"message_id": 1}})
        telegramer = Telegramer(settings(), transport=transport)

        response = telegramer.send_message(TelegramMessage("hello", disable_web_page_preview=True))

        self.assertTrue(response["ok"])
        call = transport.calls[0]
        self.assertIn("https://api.telegram.org/bottelegram-token-secret/sendMessage", call["url"])
        payload = urllib.parse.parse_qs(call["body"])
        self.assertEqual(payload["chat_id"], ["chat-id-secret"])
        self.assertEqual(payload["text"], ["hello"])
        self.assertEqual(payload["parse_mode"], ["HTML"])
        self.assertEqual(payload["disable_web_page_preview"], ["true"])

    def test_send_failure_redacts_token_and_chat_id(self):
        transport = FakeTelegramTransport(
            {
                "ok": False,
                "description": "bad telegram-token-secret chat-id-secret",
            }
        )
        telegramer = Telegramer(settings(), transport=transport)

        with self.assertRaises(TelegramError) as raised:
            telegramer.send_message("hello")

        message = str(raised.exception)
        self.assertNotIn("telegram-token-secret", message)
        self.assertNotIn("chat-id-secret", message)
        self.assertEqual(message.count("[REDACTED]"), 2)


if __name__ == "__main__":
    unittest.main()
