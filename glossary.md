# glossary.md — Glossary

## Rental Radar

The full automation system that collects, scores, deduplicates, stores, and alerts rental leads.

---

## ListingCandidate

A normalized candidate returned by any collector before scoring.

It represents a raw rental lead in a common structure.

---

## ScoredListing

A listing after normalization and scoring.

Contains:

- score
- bucket
- match reasons
- rejection reasons
- ask/verify prompts
- alert level

---

## Collector

A source-specific module that gathers rental leads.

Examples:

- RentRadar collector
- Facebook manual import collector
- NoBroker collector

Collectors must not send alerts.

---

## Collector Registry

A central registry that decides which collectors are enabled and when they run.

---

## Normalizer

The component that turns messy text into structured fields.

---

## Dedupe Engine

The component that prevents duplicate listings and duplicate alerts.

---

## Scoring Engine

The component that ranks listings according to the user's rental preferences.

---

## PERFECT

Highest alert class.

Usually score >= 92.

Sends instant Telegram.

---

## URGENT / CALL_NOW

Strong listing worth calling quickly.

Usually score >= 85.

Sends instant Telegram.

---

## GOOD

Worth reviewing, but not urgent.

Score 70–84.

Appears in summaries/digest.

---

## MAYBE

Potentially useful, but incomplete or weaker.

Score 50–69.

Appears in daily digest only.

---

## REJECTED

Not worth action.

Score < 50 or hard reject triggered.

Stored only for stats/debugging.

---

## Hard Reject

A rule that immediately disqualifies a listing.

Examples:

- rent above ₹20,000
- PG
- hostel
- double sharing
- triple sharing
- unfurnished

---

## Bonus Signal

A feature that improves score but is not mandatory.

Examples:

- cook
- maid
- balcony
- attached bathroom
- premium society
- peaceful
- metro <= 500m

---

## Manual Import

A safe way to feed copied Facebook/WhatsApp/LinkedIn posts into the system.

---

## Alert Event

A database record proving an alert was sent or attempted.

Used to prevent duplicate Telegram alerts.

---

## Source Quality Score

A metric that measures how useful a source is.

```txt
useful_rate = (PERFECT + URGENT + GOOD) / total_new_listings
```

---

## Source Run

A record of one collector execution.

Tracks:

- source name
- start time
- finish time
- status
- collected count
- new count
- error message

---

## Job Run

A record of one scheduled worker execution.

Tracks the whole pipeline run.

---

## Artifact

A debug file uploaded by GitHub Actions when a Playwright collector fails.

Examples:

- screenshot
- HTML snapshot
- log file
