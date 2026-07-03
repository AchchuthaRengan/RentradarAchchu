# agents.md — Codex Agent Roles

## Purpose

This document defines how Codex or multiple coding agents should divide work.

Each agent must work within strict boundaries.

No agent should introduce dashboard, email, WhatsApp, hidden scraping, or hardcoded secrets.

---

## Global Rules for All Agents

- Follow `goal.md` as the mission.
- Follow `architecture.md` for system shape.
- Follow `security.md` for safety rules.
- Do not add features outside scope.
- Do not hardcode secrets.
- Do not print secrets.
- Do not bypass access controls.
- Do not stealth scrape Facebook or private sources.
- Add tests for every module.
- Keep every source behind the collector interface.
- If unsure, implement the safer/smaller version.

---

## Agent 1 — Orchestrator Agent

### Responsibility

Owns repository structure and integration.

### Files

```txt
README.md
requirements.txt
.gitignore
config/search_rules.json
.github/workflows/collect.yml
.github/workflows/daily-digest.yml
```

### Tasks

- Create repo skeleton.
- Ensure file names match harness docs.
- Ensure workflows run correct jobs.
- Ensure dependencies are minimal.
- Ensure artifacts upload on failure.
- Ensure no email/dashboard files are introduced.

### Acceptance

- Full repo can install dependencies.
- GitHub Actions workflow syntax is valid.
- Manual workflow triggers exist.
- Timeout and concurrency exist.

---

## Agent 2 — Data and Persistence Agent

### Responsibility

Owns Supabase schema and DB client.

### Files

```txt
db/schema.sql
core/db.py
tests/test_dedupe.py
```

### Tasks

- Create `listings`, `job_runs`, `source_runs`, `sources`, `alert_events`.
- Implement upsert by `external_key`.
- Implement alert idempotency.
- Implement job/source run tracking.
- Implement safe error handling.

### Acceptance

- Duplicate listing does not create duplicate row.
- Duplicate alert does not send again.
- Existing listing updates `last_seen_at`.
- DB operations do not log secrets.

---

## Agent 3 — Scoring and Normalization Agent

### Responsibility

Owns parsing and scoring.

### Files

```txt
core/models.py
core/normalizer.py
core/scoring.py
core/dedupe.py
tests/test_scoring.py
tests/test_normalizer.py
```

### Tasks

- Parse rent.
- Parse deposit.
- Parse BHK.
- Detect fully furnished.
- Detect listing type.
- Detect rejection signals.
- Score and bucket listing.
- Generate reasons and ask/verify prompts.

### Acceptance

- `20k`, `19.5k`, `₹20,000`, `Rs 20000` parse correctly.
- Deposit is not confused with rent.
- Rent above ₹20k rejects.
- PG/hostel/double/triple sharing rejects.
- Missing deposit lowers score but does not crash.
- 1BHK fallback works.

---

## Agent 4 — Collector Framework Agent

### Responsibility

Owns collector interface and registry.

### Files

```txt
collectors/base.py
collectors/registry.py
tests/test_collectors_contract.py
tests/test_source_failure_isolation.py
```

### Tasks

- Define collector interface.
- Register collectors by config.
- Enforce common output contract.
- Isolate source failures.
- Return collector errors without crashing full job.

### Acceptance

- All collectors return `CollectorResult`.
- All candidates match `ListingCandidate`.
- One source failure does not kill other sources.
- Disabled sources do not run.

---

## Agent 5 — Manual/Facebook Import Agent

### Responsibility

Owns manual import sources.

### Files

```txt
collectors/facebook_manual.py
collectors/manual_import.py
imports/facebook_posts.txt
imports/manual_posts.txt
tests/test_manual_import.py
```

### Tasks

- Parse `---POST---` blocks.
- Support `source_url`.
- Support missing source URL.
- Convert text to candidates.
- Preserve raw post text.

### Acceptance

- Multiple posts parse.
- Bad blocks skip safely.
- Facebook manual source label is correct.
- No Facebook scraping is added.

---

## Agent 6 — RentRadar Collector Agent

### Responsibility

Owns authenticated RentRadar collector.

### Files

```txt
collectors/rentradar.py
```

### Tasks

- Login with valid credentials.
- Collect visible listing cards.
- Search primary and fallback targets.
- Save artifacts on failure.
- Never bypass CAPTCHA/MFA/bot checks.
- Never cache auth state in GitHub artifacts.

### Acceptance

- Login failure is diagnosable.
- Selector failure creates screenshot/HTML artifact.
- Cards convert to candidates.
- Credentials are never printed.

---

## Agent 7 — Focused Portal Collector Agent

### Responsibility

Owns NoBroker and fallback portals.

### Files

```txt
collectors/nobroker.py
collectors/housing.py
collectors/magicbricks.py
collectors/google_indexed.py
```

### Tasks

- Keep collectors focused.
- Avoid generic broad scraping.
- Return candidates or source errors.
- Run low-frequency based on config.

### Acceptance

- NoBroker targets quality filters.
- Housing/MagicBricks are fallback only.
- Google indexed runs daily.
- Source quality stats identify noisy sources.

---

## Agent 8 — Telegram Agent

### Responsibility

Owns Telegram messaging and alert routing.

### Files

```txt
core/telegramer.py
core/alert_router.py
jobs/test_telegram.py
tests/test_telegram_payload.py
tests/test_alert_routing.py
```

### Tasks

- Format messages.
- Send Telegram messages.
- Route alert levels.
- Enforce max alerts per run.
- Use `alert_events`.
- Send daily digest.
- Send run summaries and error alerts.

### Acceptance

- PERFECT sends instant Telegram.
- URGENT/CALL_NOW sends instant Telegram.
- GOOD/MAYBE do not send instant alert.
- Duplicate Telegram alerts are blocked.
- Telegram token/chat ID are never logged.

---

## Agent 9 — Job Runner Agent

### Responsibility

Owns job orchestration.

### Files

```txt
jobs/collect_and_telegram.py
jobs/daily_telegram_digest.py
```

### Tasks

- Load settings.
- Start job run.
- Run collectors.
- Normalize/score/upsert.
- Route alerts.
- Record job/source runs.
- Send compact run summary.
- Handle failure safely.

### Acceptance

- Dry run works.
- Live run works when secrets exist.
- Job records counts.
- All timestamps UTC.
- Display time Asia/Kolkata.
