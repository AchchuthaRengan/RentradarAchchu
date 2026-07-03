import unittest

from core.settings import SettingsError, load_settings


class SettingsTests(unittest.TestCase):
    def test_dry_run_loads_without_secrets(self):
        settings = load_settings(env={}, dry_run=True)

        self.assertTrue(settings.dry_run)
        self.assertTrue(settings.rentradar_enabled)
        self.assertTrue(settings.headless)
        self.assertEqual(settings.timezone, "Asia/Kolkata")
        self.assertEqual(settings.min_urgent_score, 85)
        self.assertEqual(settings.min_perfect_score, 92)
        self.assertEqual(settings.max_telegram_alerts_per_run, 10)
        self.assertTrue(settings.send_run_summary)

    def test_live_settings_report_missing_names_only(self):
        with self.assertRaises(SettingsError) as raised:
            load_settings(env={"TELEGRAM_BOT_TOKEN": "secret-token"}, dry_run=False)

        message = str(raised.exception)
        self.assertIn("SUPABASE_URL", message)
        self.assertIn("SUPABASE_SERVICE_ROLE_KEY", message)
        self.assertIn("TELEGRAM_CHAT_ID", message)
        self.assertIn("RENTRADAR_USERNAME", message)
        self.assertIn("RENTRADAR_PASSWORD", message)
        self.assertNotIn("secret-token", message)

    def test_optional_booleans_and_integers_parse(self):
        settings = load_settings(
            env={
                "HEADLESS": "false",
                "SEND_RUN_SUMMARY": "0",
                "RENTRADAR_ENABLED": "no",
                "MIN_URGENT_SCORE": "80",
                "MIN_PERFECT_SCORE": "95",
                "MAX_TELEGRAM_ALERTS_PER_RUN": "3",
                "TIMEZONE": "UTC",
            },
            dry_run=True,
        )

        self.assertFalse(settings.headless)
        self.assertFalse(settings.send_run_summary)
        self.assertFalse(settings.rentradar_enabled)
        self.assertEqual(settings.min_urgent_score, 80)
        self.assertEqual(settings.min_perfect_score, 95)
        self.assertEqual(settings.max_telegram_alerts_per_run, 3)
        self.assertEqual(settings.timezone, "UTC")

    def test_invalid_integer_error_does_not_leak_value(self):
        with self.assertRaises(SettingsError) as raised:
            load_settings(
                env={"MIN_URGENT_SCORE": "super-secret-not-an-int"},
                dry_run=True,
            )

        message = str(raised.exception)
        self.assertIn("MIN_URGENT_SCORE must be an integer", message)
        self.assertNotIn("super-secret-not-an-int", message)

    def test_rentradar_credentials_required_only_when_enabled(self):
        live_base = {
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_SERVICE_ROLE_KEY": "service-role",
            "TELEGRAM_BOT_TOKEN": "telegram-token",
            "TELEGRAM_CHAT_ID": "chat-id",
        }

        disabled = load_settings(
            env={**live_base, "RENTRADAR_ENABLED": "false"},
            dry_run=False,
        )
        self.assertFalse(disabled.rentradar_enabled)

        with self.assertRaises(SettingsError) as raised:
            load_settings(env=live_base, dry_run=False)

        message = str(raised.exception)
        self.assertIn("RENTRADAR_USERNAME", message)
        self.assertIn("RENTRADAR_PASSWORD", message)
        self.assertNotIn("service-role", message)
        self.assertNotIn("telegram-token", message)
        self.assertNotIn("chat-id", message)

    def test_secret_values_returns_configured_values_for_redaction(self):
        settings = load_settings(
            env={
                "SUPABASE_URL": "https://example.supabase.co",
                "SUPABASE_SERVICE_ROLE_KEY": "service-role",
                "TELEGRAM_BOT_TOKEN": "telegram-token",
                "TELEGRAM_CHAT_ID": "chat-id",
                "RENTRADAR_USERNAME": "rent-user",
                "RENTRADAR_PASSWORD": "rent-pass",
            },
            dry_run=True,
        )

        self.assertEqual(
            settings.secret_values(),
            (
                "https://example.supabase.co",
                "service-role",
                "telegram-token",
                "chat-id",
                "rent-user",
                "rent-pass",
            ),
        )


if __name__ == "__main__":
    unittest.main()
