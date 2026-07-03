import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from core.config import ConfigError, collector_configs_from_rules, load_search_rules
from core.settings import Settings
from jobs.collect_and_telegram import runtime_collector_configs


class OperationsFilesTests(unittest.TestCase):
    def test_search_rules_json_is_runtime_only_and_valid(self):
        rules = load_search_rules("config/search_rules.json")

        self.assertIn("sources", rules)
        self.assertIn("target", rules)
        self.assertIn("telegram", rules)
        self.assertNotIn("agents.md", json.dumps(rules))
        self.assertNotIn("goal.md", json.dumps(rules))
        self.assertNotIn("dashboard", json.dumps(rules).lower())
        self.assertNotIn("whatsapp", json.dumps(rules).lower())
        self.assertNotIn("email", json.dumps(rules).lower())

    def test_collector_configs_from_rules_preserves_source_modes(self):
        rules = load_search_rules("config/search_rules.json")
        configs = collector_configs_from_rules(rules, headless=True)
        by_name = {config.name: config for config in configs}

        self.assertTrue(by_name["manual_import"].enabled)
        self.assertTrue(by_name["facebook_manual"].enabled)
        self.assertTrue(by_name["rentradar"].enabled)
        self.assertTrue(by_name["nobroker"].enabled)
        self.assertFalse(by_name["housing"].enabled)
        self.assertFalse(by_name["magicbricks"].enabled)
        self.assertFalse(by_name["google_indexed"].enabled)
        self.assertEqual(by_name["google_indexed"].frequency_minutes, 1440)

    def test_runtime_collector_configs_disable_browser_sources_for_dry_run(self):
        settings = Settings(
            supabase_url=None,
            supabase_service_role_key=None,
            telegram_bot_token=None,
            telegram_chat_id=None,
            rentradar_username=None,
            rentradar_password=None,
            dry_run=True,
        )

        configs = runtime_collector_configs(settings)
        enabled_names = [config.name for config in configs if config.enabled]

        self.assertEqual(enabled_names, ["manual_import", "facebook_manual"])

    def test_runtime_collector_configs_enforce_source_frequency(self):
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role",
            telegram_bot_token="telegram-token",
            telegram_chat_id="chat-id",
            rentradar_username="rent-user",
            rentradar_password="rent-pass",
            rentradar_start_url="https://rentradar.example",
            dry_run=False,
        )

        hourly_due = runtime_collector_configs(
            settings,
            now_utc=datetime(2026, 7, 3, 10, 7, tzinfo=timezone.utc),
        )
        hourly_not_due = runtime_collector_configs(
            settings,
            now_utc=datetime(2026, 7, 3, 10, 22, tzinfo=timezone.utc),
        )

        self.assertIn("nobroker", [config.name for config in hourly_due if config.enabled])
        self.assertNotIn("nobroker", [config.name for config in hourly_not_due if config.enabled])
        self.assertIn("manual_import", [config.name for config in hourly_not_due if config.enabled])
        self.assertIn("facebook_manual", [config.name for config in hourly_not_due if config.enabled])
        self.assertIn("rentradar", [config.name for config in hourly_not_due if config.enabled])

    def test_invalid_config_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "bad.json"
            path.write_text("[]", encoding="utf-8")

            with self.assertRaises(ConfigError):
                load_search_rules(path)

    def test_collect_workflow_has_required_operations_guardrails(self):
        workflow = Path(".github/workflows/collect.yml").read_text(encoding="utf-8")

        self.assertIn('cron: "7,22,37,52 * * * *"', workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("concurrency:", workflow)
        self.assertIn("timeout-minutes: 20", workflow)
        self.assertIn('python-version: "3.12"', workflow)
        self.assertIn("python -m playwright install --with-deps chromium", workflow)
        self.assertIn("python jobs/collect_and_telegram.py", workflow)
        self.assertIn("actions/upload-artifact@v4", workflow)
        self.assertIn("SUPABASE_SERVICE_ROLE_KEY: ${{ secrets.SUPABASE_SERVICE_ROLE_KEY }}", workflow)
        self.assertNotIn("printenv", workflow)
        self.assertNotIn("set |", workflow)

    def test_daily_digest_workflow_has_required_operations_guardrails(self):
        workflow = Path(".github/workflows/daily-digest.yml").read_text(encoding="utf-8")

        self.assertIn('cron: "0 17 * * *"', workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("concurrency:", workflow)
        self.assertIn("timeout-minutes: 10", workflow)
        self.assertIn('python-version: "3.12"', workflow)
        self.assertIn("python jobs/daily_telegram_digest.py", workflow)
        self.assertIn("RENTRADAR_ENABLED: \"false\"", workflow)
        self.assertIn("actions/upload-artifact@v4", workflow)
        self.assertNotIn("printenv", workflow)
        self.assertNotIn("python -m playwright install", workflow)

    def test_gitignore_blocks_secret_and_browser_state_files(self):
        gitignore = Path(".gitignore").read_text(encoding="utf-8")

        self.assertIn(".env", gitignore)
        self.assertIn("auth-state*.json", gitignore)
        self.assertIn("storage-state*.json", gitignore)
        self.assertIn("browser-profile/", gitignore)
        self.assertIn("artifacts/", gitignore)


if __name__ == "__main__":
    unittest.main()
