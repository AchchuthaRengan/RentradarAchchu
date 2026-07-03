# architecture.md — System Architecture

## System Shape

Rental Radar is a scheduled worker system, not a web app.

```txt
GitHub Actions Scheduler
        |
        v
collect_and_telegram.py
        |
        v
Collector Registry
        |
        +-- RentRadar Collector
        +-- Facebook Manual Import Collector
        +-- Generic Manual Import Collector
        +-- NoBroker Focused Collector
        +-- Housing Fallback Collector
        +-- MagicBricks Fallback Collector
        +-- Google Indexed Daily Sweep
        |
        v
Normalizer
        |
        v
Dedupe Engine
        |
        v
Scoring Engine
        |
        v
Supabase Postgres
        |
        v
Alert Router
        |
        v
Telegram Bot
```

---

## Core Principle

Every source is messy.  
The pipeline must force every listing into one clean internal model.

No collector is allowed to directly send Telegram alerts.

Collectors only return `ListingCandidate` objects.

The central pipeline handles:

- normalization
- scoring
- persistence
- dedupe
- alert routing
- idempotency
- logging

---

## Runtime Components

### 1. GitHub Actions

Responsible for:

- scheduled execution
- manual execution
- installing Python dependencies
- installing Playwright Chromium
- injecting secrets
- uploading debug artifacts on failure

Default schedule:

```cron
7,22,37,52 * * * *
```

Daily digest schedule:

```cron
0 17 * * *
```

17:00 UTC = 22:30 IST.

---

### 2. Collector Registry

The collector registry controls which sources run and how often.

Collectors must be isolated.

If one collector fails, the job must continue with other collectors unless all collectors fail.

---

### 3. Normalizer

The normalizer converts messy raw text into structured fields:

- rent
- deposit
- BHK
- area
- society
- furnishing
- listing type
- source URL
- contact hint
- posted date if available

Missing fields must not crash the run.

---

### 4. Dedupe Engine

Dedupe happens before alerting.

Primary dedupe key:

```txt
source + source_url
```

Fallback dedupe key:

```txt
normalized_title + rent + area + society + bhk + listing_type
```

Cross-source duplicate detection should be best-effort.

---

### 5. Scoring Engine

The scorer assigns:

- numeric score
- bucket
- hard reject reason if any
- match reasons
- ask/verify prompts

Buckets:

| Bucket | Score | Telegram Behavior |
|---|---:|---|
| PERFECT | >= 92 | Instant Telegram |
| URGENT / CALL_NOW | >= 85 | Instant Telegram |
| GOOD | 70–84 | Run summary + daily digest |
| MAYBE | 50–69 | Daily digest only |
| REJECTED | < 50 | Store only |

---

### 6. Supabase Postgres

Supabase is the persistence layer.

It stores:

- listings
- source runs
- job runs
- alert events
- source quality stats

No local SQLite should be used in GitHub Actions.

---

### 7. Alert Router

The alert router decides what Telegram messages to send.

Rules:

- PERFECT: instant Telegram
- URGENT/CALL_NOW: instant Telegram
- GOOD: compact run summary + daily digest
- MAYBE: daily digest only
- REJECTED: count only

Duplicate alerts must be blocked by `alert_events`.

---

### 8. Telegramer

Telegramer only sends messages.

It must not contain business logic.

It must:

- format messages safely
- escape Markdown/HTML if needed
- obey max alerts per run
- avoid leaking secrets in logs
- handle Telegram API failures gracefully

---

## Repository Structure

```txt
rental-radar-worker/
  config/
    search_rules.json

  collectors/
    base.py
    registry.py
    rentradar.py
    facebook_manual.py
    manual_import.py
    nobroker.py
    housing.py
    magicbricks.py
    google_indexed.py

  core/
    models.py
    settings.py
    normalizer.py
    scoring.py
    dedupe.py
    db.py
    telegramer.py
    alert_router.py
    logging_config.py

  jobs/
    collect_and_telegram.py
    daily_telegram_digest.py
    test_telegram.py

  db/
    schema.sql

  imports/
    facebook_posts.txt
    manual_posts.txt

  tests/
    test_scoring.py
    test_dedupe.py
    test_manual_import.py
    test_alert_routing.py
    test_telegram_payload.py
    test_collectors_contract.py
    test_source_failure_isolation.py

  .github/
    workflows/
      collect.yml
      daily-digest.yml

  README.md
  requirements.txt
  .gitignore
```

---

## Failure Isolation

Source failure must not kill the full job.

Example:

```txt
RentRadar fails login
NoBroker still runs
Manual imports still run
Telegram receives error summary
Supabase records source_runs failure
```

Only fail the full job if:

- settings are invalid
- Supabase is unavailable
- all enabled collectors fail
- Telegram cannot send critical error messages and persistence also fails

---

## Artifacts

Playwright collectors must save debug artifacts when they fail:

```txt
artifacts/
  rentradar_login_failure.png
  rentradar_page.html
  collector_error.log
```

GitHub Actions must upload `artifacts/` on failure.
