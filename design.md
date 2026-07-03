# design.md — Functional Design

## Product Behavior

Rental Radar behaves like a strict assistant that watches rental sources and sends only useful Telegram updates.

It should not flood the user.

It should prioritize quality over quantity.

---

## User Journey

### 1. User creates required accounts/secrets

The user provides:

- RentRadar username
- RentRadar password
- Supabase URL
- Supabase service role key
- Telegram bot token
- Telegram chat ID

Optional:

- Manual Facebook post imports
- Manual WhatsApp/LinkedIn listing imports
- Custom search areas

---

### 2. Scheduled worker runs

Every 15 minutes:

1. Load settings
2. Start job run
3. Execute enabled collectors
4. Normalize candidates
5. Score candidates
6. Upsert listings
7. Route Telegram alerts
8. Save source/job stats
9. Send compact run summary if enabled

---

### 3. User receives Telegram alerts

The user receives only:

- PERFECT alerts
- URGENT / CALL_NOW alerts
- compact run summaries
- daily digest
- source failure alerts

---

## Telegram Message Design

### PERFECT Alert

```txt
🏠 PERFECT — CALL NOW

Source: RentRadar
Society: Prestige Shantiniketan
Area: ITPL / Pattandur Agrahara
Type: Private room in 3BHK
Rent: ₹19,500
Deposit: ₹60,000
Metro: ~700m
Furnished: Fully furnished
Score: 94/100

Why:
✅ Premium gated society
✅ Rent <= ₹20k
✅ Deposit in range
✅ Fully furnished
✅ Near ITPL / metro
✅ Private room signal

Ask:
1. Single occupancy?
2. Maintenance included?
3. Cook/maid available?
4. Attached bathroom?
5. Visit today?

Link:
https://...
```

### URGENT Alert

```txt
🚨 URGENT RENTAL LEAD

Source: Facebook Import
Area: Whitefield
Type: 4BHK flatmate replacement
Rent: ₹18,000
Deposit: Ask
Furnished: Fully furnished
Score: 87/100

Risk:
⚠️ Deposit missing
⚠️ Verify exact society
⚠️ Ask cook/maid

Link/Post:
https://...
```

### Run Summary

```txt
📡 Rental Radar Run

Collected: 42
New: 11
Perfect: 1
Urgent: 3
Good: 5
Maybe: 2
Rejected: 31

Top source: RentRadar
Noisy source: MagicBricks
Next run: ~15 min
```

### Daily Digest

```txt
📋 Daily Rental Radar Digest

Perfect: 3
Urgent: 8
Good: 22
Maybe: 41
Rejected: 130

Top 10:
1. Prestige Shantiniketan — ₹19.5k — 94
2. Hoodi 1BHK — ₹20k — 82
...
```

### Error Alert

```txt
⚠️ Rental Radar Source Error

Source: RentRadar
Problem: Login selector not found
Impact: Other sources continued
Action: Check GitHub debug artifact
```

---

## Alert Noise Rules

Never send every listing to Telegram.

Telegram routing:

| Listing Type | Telegram |
|---|---|
| PERFECT | Instant |
| URGENT / CALL_NOW | Instant |
| GOOD | Summary + digest |
| MAYBE | Daily digest |
| REJECTED | Count only |

---

## Manual Import Design

Manual import allows the user to paste Facebook/WhatsApp/LinkedIn/friend-shared posts without risky scraping.

### File

```txt
imports/facebook_posts.txt
```

### Format

```txt
---POST---
source_url: https://facebook.com/...
text:
Private room available in 3BHK fully furnished flat near Prestige Shantiniketan.
Rent 19k, deposit 60k. Single occupancy. Maid available. Near ITPL.
---END---
```

The manual collector must parse multiple blocks.

Missing `source_url` is allowed.

If no source URL exists, use a deterministic fingerprint from text.

---

## Source Quality Design

Each source must be measured.

Track:

- total collected
- new listings
- rejected listings
- maybe listings
- good listings
- urgent listings
- perfect listings

Calculate useful rate:

```txt
useful_rate = (PERFECT + URGENT + GOOD) / total_new_listings
```

Rules:

- If useful rate < 3% after enough samples, reduce source frequency.
- If useful rate > 10%, keep high priority.
- If a source repeatedly fails, disable it through config.

---

## Focused Source Strategy

### RentRadar

Primary source.

Use authenticated login.

Search broadly, score strictly.

### Facebook

Manual import first.

Do not stealth scrape private groups or Marketplace.

### NoBroker

Focused collector only.

Useful for owner/direct listings and fallback.

### Housing/MagicBricks

Fallback collectors only.

Useful mostly for fully furnished 1BHK or rare premium-society matches.

### Google Indexed

Daily sweep only.

Use high-intent queries.

---

## Configuration Design

The runtime config must not contain project planning text.

Use:

```txt
config/search_rules.json
```

Only include:

- target rules
- scoring rules
- source settings
- Telegram thresholds
- reject keywords
- bonus keywords

Do not load `agents.md`, `goal.md`, or planning docs as runtime config.
