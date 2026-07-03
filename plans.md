# plans.md — Implementation Plan

## Build Strategy

Build the system in small, testable phases.

Do not start by implementing every portal.

Start with the full pipeline using manual imports, then add RentRadar, then add focused portal collectors.

---

## Phase 0 — Project Skeleton

### Create

```txt
README.md
requirements.txt
.gitignore
config/search_rules.json
db/schema.sql
collectors/
core/
jobs/
tests/
.github/workflows/
imports/
```

### Acceptance

- Repo structure exists.
- `.env` and Playwright profile/cache files are ignored.
- README explains setup and secrets.
- No dashboard/email files exist.

---

## Phase 1 — Core Models and Settings

### Implement

- `core/models.py`
- `core/settings.py`
- `core/logging_config.py`

### Required models

- `ListingCandidate`
- `ScoredListing`
- `CollectorResult`
- `AlertDecision`
- `JobRun`
- `SourceRun`

### Acceptance

- Settings load from environment variables only.
- Missing required secrets fail fast with variable names only.
- No secret values are logged.
- Tests confirm safe settings behavior.

---

## Phase 2 — Database Schema and Client

### Implement

- `db/schema.sql`
- `core/db.py`

### Tables

- `listings`
- `job_runs`
- `source_runs`
- `sources`
- `alert_events`

### Acceptance

- Listings upsert by `external_key`.
- Existing listings update `last_seen_at`.
- Alert events enforce uniqueness.
- Job/source runs are recorded.
- DB errors are surfaced clearly.

---

## Phase 3 — Normalizer, Dedupe, Scoring

### Implement

- `core/normalizer.py`
- `core/dedupe.py`
- `core/scoring.py`

### Acceptance

Tests pass for:

- rent parsing
- deposit parsing
- missing deposit
- rent above ₹20k rejection
- PG/hostel rejection
- double/triple sharing rejection
- fully furnished detection
- 3/4BHK shared-room scoring
- 1BHK fallback scoring
- source URL/fingerprint stability

---

## Phase 4 — Telegram

### Implement

- `core/telegramer.py`
- `core/alert_router.py`
- `jobs/test_telegram.py`

### Acceptance

- Telegram test message works.
- PERFECT routes to instant Telegram.
- URGENT/CALL_NOW routes to instant Telegram.
- GOOD does not send instant Telegram.
- MAYBE does not send instant Telegram.
- Duplicate alert is blocked by `alert_events`.
- Telegram token/chat ID are never logged.

---

## Phase 5 — Manual Import Collectors

### Implement

- `collectors/base.py`
- `collectors/registry.py`
- `collectors/facebook_manual.py`
- `collectors/manual_import.py`

### Acceptance

- Manual import parses multiple `---POST---` blocks.
- Missing source URL does not crash.
- Manual imported post returns `ListingCandidate`.
- Bad block is skipped with warning.
- Collector contract test passes.

---

## Phase 6 — Job Orchestration

### Implement

- `jobs/collect_and_telegram.py`
- `jobs/daily_telegram_digest.py`

### Acceptance

- Job records `job_runs`.
- Each collector records `source_runs`.
- One collector failure does not stop others.
- Listings are stored before alerts.
- Alerts are idempotent.
- Run summary is sent if enabled.
- Daily digest sends top listings.
- All timestamps stored in UTC.

---

## Phase 7 — RentRadar Collector

### Implement

- `collectors/rentradar.py`

### Behavior

- Login using `RENTRADAR_USERNAME` and `RENTRADAR_PASSWORD`.
- Use `RENTRADAR_START_URL` if provided.
- Search primary 3/4BHK shared/private-room targets.
- Search fallback 1BHK fully furnished targets.
- Extract visible listing cards defensively.
- Save artifacts on layout/login failure.

### Acceptance

- Login failure records source failure.
- Selector failure creates screenshot/HTML under `artifacts/`.
- No CAPTCHA/bot-check bypass.
- No cookies/auth state saved to GitHub cache/artifacts.
- Extracted cards map to `ListingCandidate`.

---

## Phase 8 — NoBroker Focused Collector

### Implement

- `collectors/nobroker.py`

### Scope

Focused only on useful searches:

- Whitefield
- ITPL
- Pattandur Agrahara
- Nallurhalli
- Kundalahalli
- Hoodi
- Kadugodi
- fully furnished
- rent <= ₹20k where filterable
- owner/direct/bachelor-friendly where visible

### Acceptance

- Collector is low-frequency.
- It does not flood generic junk.
- It gracefully handles blocking/layout changes.
- It returns candidates or source failure, not crashes.

---

## Phase 9 — Fallback Collectors

### Implement

- `collectors/housing.py`
- `collectors/magicbricks.py`
- `collectors/google_indexed.py`

### Rules

Housing/MagicBricks are fallback, not primary.

Google indexed sweep runs daily.

### Acceptance

- Fallback collectors are lower frequency.
- They target only focused queries.
- They do not dominate the digest with junk.
- Source quality stats are recorded.

---

## Phase 10 — GitHub Actions

### Implement

- `.github/workflows/collect.yml`
- `.github/workflows/daily-digest.yml`

### collect.yml

```cron
7,22,37,52 * * * *
```

### daily-digest.yml

```cron
0 17 * * *
```

### Acceptance

- Manual `workflow_dispatch` exists.
- Concurrency prevents overlapping runs.
- Timeout prevents stuck jobs.
- Artifacts upload on failure.
- Secrets are read only from GitHub Secrets.

---

## Final Quality Gates

Before considering the implementation complete:

```txt
pytest
python jobs/test_telegram.py
python jobs/collect_and_telegram.py --dry-run
```

Must verify:

- no duplicate Telegram alerts
- no secrets in logs
- bad collector cannot break good collectors
- rent > ₹20k rejected
- PG/double sharing rejected
- manual Facebook import works
- daily digest works
- GitHub Actions workflow syntax valid
