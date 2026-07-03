# goal.md — Rental Radar Telegram-Only Worker

## Mission

Build a portable, free-deploy, Telegram-only Rental Radar worker that finds high-quality rental leads near ITPL / Whitefield / Purple Line metro, deduplicates them, scores them strictly, and sends useful updates to Telegram.

This is not a dashboard project.  
This is not an email project.  
This is not an all-websites noise scraper.

The goal is a sharp, quality-first rental hunting pipeline that can run in any free environment, starting with GitHub Actions + Supabase + Telegram.

---

## Primary Target

Find:

- Shared/private room in fully furnished 3BHK or 4BHK
- Premium gated society or peaceful large apartment community
- Near ITPL / Whitefield / Purple Line metro
- Rent <= ₹20,000
- Deposit ideally ₹30,000–₹80,000 when known
- Metro walking distance:
  - Ideal: <= 500m
  - Maximum: <= 1km when distance can be inferred
- Peaceful, spacious, attached bathroom, balcony, cook, maid, maintenance included are bonus signals

---

## Fallback Target

Also track:

- Fully furnished 1BHK
- Rent <= ₹20,000
- Deposit ideally ₹30,000–₹80,000 when known
- Near ITPL / Whitefield / Purple Line metro
- Peaceful/spacious preferred

---

## Output Rule

All updates go to Telegram only.

No dashboard.  
No email.  
No WhatsApp.  
No Telegram spam.

Telegram must receive:

1. Instant PERFECT alerts
2. Instant URGENT / CALL_NOW alerts
3. Compact run summaries
4. Daily digest
5. Error/status alerts when a source breaks

---

## Deployment Goal

The system must run without using the user's Raspberry Pi.

Default free deployment:

- GitHub Actions scheduled worker
- Supabase Free Postgres
- Telegram Bot API
- Python 3.12
- Playwright Chromium for browser-based collectors

---

## Source Strategy

Quality-first, not all-websites-first.

### Phase 1 Sources

1. RentRadar authenticated collector
2. Facebook manual import collector
3. Generic manual import collector
4. NoBroker focused collector

### Phase 2 Sources

1. Housing focused fallback collector
2. MagicBricks focused fallback collector
3. Google indexed daily sweep

### Skip in v1

- Quikr
- SquareYards
- CommonFloor
- PropTiger
- Makaan
- PG/coliving sites
- Random aggregators
- Broker-heavy junk sources

---

## Non-Negotiable Constraints

- Do not build a dashboard.
- Do not add email.
- Do not add WhatsApp.
- Do not hardcode secrets.
- Do not commit `.env`.
- Do not print credentials, tokens, cookies, headers, or Supabase keys.
- Do not bypass CAPTCHA, MFA, bot checks, paywalls, or login restrictions.
- Do not stealth scrape Facebook private groups or Marketplace.
- Facebook v1 is manual import only.
- Store all timestamps in UTC.
- Render user-facing time in Asia/Kolkata.
- Use Supabase for persistence because GitHub runners are ephemeral.
- Use idempotent alerting through `alert_events`, not only boolean flags.

---

## Success Criteria

The system is successful when:

- It runs every 15 minutes through GitHub Actions.
- It collects RentRadar listings using valid credentials.
- It parses manual Facebook/imported posts.
- It scores listings according to strict rental rules.
- It deduplicates listings across runs and sources.
- It sends Telegram alerts only for strong leads.
- It sends a daily Telegram digest.
- It records source/job failures without breaking the whole run.
- It avoids duplicate Telegram alerts.
- It can be disabled/deleted easily after the rental search is over.
