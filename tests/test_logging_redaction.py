import io
import logging
import unittest

from core.logging_config import (
    REDACTION_MARKER,
    SafeLogFilter,
    configure_logging,
    redact_secret,
    redact_text,
)


class LoggingRedactionTests(unittest.TestCase):
    def test_redact_secret_never_exposes_input(self):
        self.assertEqual(redact_secret("telegram-token"), REDACTION_MARKER)
        self.assertEqual(redact_secret(12345), REDACTION_MARKER)
        self.assertEqual(redact_secret(None), "")
        self.assertEqual(redact_secret(""), "")

    def test_redact_text_handles_empty_and_non_string_values(self):
        self.assertEqual(redact_text(None, ["secret"]), "")
        self.assertEqual(redact_text(12345, ["234"]), f"1{REDACTION_MARKER}5")
        self.assertEqual(redact_text("safe", None), "safe")

    def test_redact_text_replaces_repeated_known_secrets(self):
        text = "service-role token service-role chat-id token"
        result = redact_text(text, ["service-role", "token", "chat-id"])

        self.assertEqual(
            result,
            (
                f"{REDACTION_MARKER} {REDACTION_MARKER} "
                f"{REDACTION_MARKER} {REDACTION_MARKER} {REDACTION_MARKER}"
            ),
        )
        self.assertNotIn("service-role", result)
        self.assertNotIn("token", result)
        self.assertNotIn("chat-id", result)

    def test_safe_log_filter_redacts_emitted_message(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.addFilter(SafeLogFilter(["telegram-token", "chat-id"]))
        logger = logging.getLogger("test.safe_filter")
        logger.handlers = [handler]
        logger.setLevel(logging.INFO)
        logger.propagate = False

        logger.info("Sending to %s with %s", "chat-id", "telegram-token")

        output = stream.getvalue()
        self.assertIn(REDACTION_MARKER, output)
        self.assertNotIn("telegram-token", output)
        self.assertNotIn("chat-id", output)

    def test_configure_logging_installs_redacting_filter(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("test.configure_logging")
        logger.handlers = [handler]
        logger.propagate = False

        configured = configure_logging(
            logger_name="test.configure_logging",
            secrets=[
                "https://example.supabase.co",
                "service-role",
                "telegram-token",
                "chat-id",
                "rent-user",
                "rent-pass",
            ],
        )

        configured.warning(
            "values %s %s %s %s %s %s",
            "https://example.supabase.co",
            "service-role",
            "telegram-token",
            "chat-id",
            "rent-user",
            "rent-pass",
        )

        output = stream.getvalue()
        self.assertEqual(output.count(REDACTION_MARKER), 6)
        self.assertNotIn("https://example.supabase.co", output)
        self.assertNotIn("service-role", output)
        self.assertNotIn("telegram-token", output)
        self.assertNotIn("chat-id", output)
        self.assertNotIn("rent-user", output)
        self.assertNotIn("rent-pass", output)


if __name__ == "__main__":
    unittest.main()
