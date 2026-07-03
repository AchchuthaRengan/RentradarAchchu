# skills.md — Required Implementation Skills

## Skill 1 — Defensive Web Collection

Collectors must assume websites change.

Required behaviors:

- Use explicit timeouts.
- Use stable selectors where possible.
- Fall back to visible text extraction when safe.
- Save screenshot and HTML on selector failure.
- Return source failure instead of crashing the whole job.
- Never bypass CAPTCHA, MFA, bot checks, or access controls.

---

## Skill 2 — Browser Automation with Playwright

Use Playwright Chromium for authenticated/JS-heavy sources.

Rules:

- Run headless in GitHub Actions.
- Allow local headed mode through `HEADLESS=false`.
- Do not save auth cookies to GitHub cache/artifacts.
- Do not log full page content if it may contain private data.
- Save debug artifacts only on failure.

---

## Skill 3 — Text Normalization

Listings are messy.

The normalizer must parse:

- rent
- deposit
- BHK
- area
- society
- furnishing
- listing type
- private/shared room signals
- rejection signals
- bonus signals

Examples:

```txt
19.5k → 19500
₹20,000 → 20000
Rs 60,000 deposit → deposit, not rent
3 bhk → bhk = 3
fully furnished → is_fully_furnished = true
```

---

## Skill 4 — Scoring and Ranking

The scorer must be strict.

Hard rejects override all bonuses.

Hard rejects:

- rent > ₹20,000
- PG
- hostel
- double sharing
- triple sharing
- unfurnished
- semi furnished
- token before visit
- deposit before visit
- sale/resale

Soft bonuses:

- premium society
- metro <= 500m
- private room
- attached bathroom
- balcony
- cook keyword
- maid keyword
- peaceful/spacious
- maintenance included

---

## Skill 5 — Idempotent Alerts

Telegram alerts must never duplicate across runs.

Use `alert_events`.

Do not rely only on:

```txt
telegram_sent = true
```

Required unique key:

```txt
listing_id + alert_type + channel
```

---

## Skill 6 — Supabase Persistence

Use Supabase Postgres.

Do not use local SQLite for scheduled GitHub runs.

Required DB behaviors:

- upsert listings
- update `last_seen_at`
- store source runs
- store job runs
- store alert events
- query top daily digest listings
- query source quality stats

---

## Skill 7 — Telegram Messaging

Telegram messages must be compact and useful.

Rules:

- PERFECT/URGENT alerts include call checklist.
- Summaries must be short.
- Daily digest must rank top listings.
- Do not send every listing.
- Escape formatting safely.
- Cap messages per run.

---

## Skill 8 — GitHub Actions Operations

Required workflow features:

- scheduled runs
- manual trigger
- concurrency group
- timeout
- Python setup
- Playwright install
- secret environment variables
- artifact upload on failure

---

## Skill 9 — Secret Hygiene

Never expose:

- RentRadar username/password
- Telegram bot token
- Telegram chat ID
- Supabase service role key
- cookies
- auth headers
- raw request headers

Logs must redact secrets.

---

## Skill 10 — Testing

Minimum tests:

- scoring
- normalization
- dedupe
- alert routing
- Telegram payload formatting
- manual import parsing
- collector contract
- source failure isolation

Tests should not hit live websites.
