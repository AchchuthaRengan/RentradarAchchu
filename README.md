# Rental Radar Worker

Telegram-only rental lead worker for ITPL / Whitefield / Purple Line rental hunting.

This is a scheduled Python worker, not a dashboard. It collects selected quality-first sources, normalizes and scores listings, deduplicates them in Supabase, and sends useful Telegram updates only.

## What It Does

- Runs every 15 minutes from GitHub Actions.
- Stores listings, job runs, source runs, and alert events in Supabase Postgres.
- Sends Telegram alerts only for `PERFECT`, `URGENT`, and `CALL_NOW`.
- Sends compact run summaries and a daily digest.
- Uses `alert_events` for duplicate-alert prevention.
- Keeps Facebook v1 manual-only through copied post text.

## What It Does Not Do

- No dashboard.
- No email.
- No WhatsApp.
- No Raspberry Pi dependency.
- No SQLite runtime DB.
- No stealth Facebook scraping.
- No CAPTCHA, MFA, bot-check, paywall, or access-control bypass.
- No proxy rotation or bot-evasion behavior.

## Required GitHub Secrets

Add these in GitHub repository settings:

```txt
SUPABASE_URL
SUPABASE_SERVICE_ROLE_KEY
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
RENTRADAR_USERNAME
RENTRADAR_PASSWORD
```

Optional repository variables:

```txt
RENTRADAR_ENABLED=true
RENTRADAR_START_URL=https://...
HEADLESS=true
TIMEZONE=Asia/Kolkata
MIN_URGENT_SCORE=85
MIN_PERFECT_SCORE=92
MAX_TELEGRAM_ALERTS_PER_RUN=10
SEND_RUN_SUMMARY=true
```

## Supabase Setup

1. Create a Supabase project.
2. Open the SQL editor.
3. Run [db/schema.sql](db/schema.sql).
4. Add `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` as GitHub Secrets.

The service role key is for the private worker only. There is no frontend.

## Manual Imports

Paste copied posts into:

```txt
imports/facebook_posts.txt
imports/manual_posts.txt
```

Format:

```txt
---POST---
source_url: https://example.com/post
text:
Private room available in fully furnished 3BHK near Whitefield.
Rent 19k, deposit 60k.
---END---
```

Missing `source_url` is allowed.

## Local Validation

```txt
python -m unittest discover -s tests
python jobs/collect_and_telegram.py --dry-run
python jobs/daily_telegram_digest.py --dry-run
```

To test Telegram with real secrets:

```txt
python jobs/test_telegram.py
```

## Source Config

Runtime source rules live in [config/search_rules.json](config/search_rules.json).

Frequent sources:

- RentRadar
- Facebook manual import
- Generic manual import
- NoBroker focused

Fallback sources are registered but disabled by default:

- Housing
- MagicBricks
- Google indexed daily sweep

Enable fallback sources deliberately in config so noisy sources do not dominate Telegram.
Sources with `frequency_minutes` greater than 15 are gated by UTC time in 15-minute windows, so focused and fallback sources do not run on every scheduled collection.

## GitHub Actions

- Collection schedule: `7,22,37,52 * * * *`
- Daily digest schedule: `0 17 * * *`
- `0 17 * * *` UTC is 22:30 IST.

Workflows include manual dispatch, concurrency, timeout, Python 3.12 setup, and failure artifact upload.

## Decommission

When the rental search is over:

1. Disable GitHub Actions workflows.
2. Delete GitHub Secrets.
3. Delete or archive Supabase data.
4. Revoke the Telegram bot if no longer needed.
5. Change the RentRadar password if desired.
