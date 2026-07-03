# data-model.md — Data Model

## Overview

Use Supabase Postgres.

Do not use local SQLite for scheduled deployment.

All timestamps must be stored in UTC.

---

## Table: listings

Stores all normalized listings.

```sql
create table if not exists listings (
    id uuid primary key default gen_random_uuid(),

    source text not null,
    source_url text,
    external_key text not null unique,

    title text,
    description text,

    area text,
    society text,
    bhk int,
    listing_type text,

    rent int,
    deposit int,
    furnishing text,

    metro_station text,
    metro_walk_km numeric(5,2),

    posted_at timestamptz,
    contact_hint text,

    is_flatmate boolean not null default false,
    is_fully_furnished boolean not null default false,
    is_gated_society boolean not null default false,
    has_cook_keyword boolean not null default false,
    has_maid_keyword boolean not null default false,
    has_broker_keyword boolean not null default false,

    score int not null default 0,
    bucket text not null default 'MAYBE',
    alert_level text,

    match_reasons jsonb not null default '[]'::jsonb,
    reject_reasons jsonb not null default '[]'::jsonb,
    ask_prompts jsonb not null default '[]'::jsonb,
    raw_payload jsonb not null default '{}'::jsonb,

    telegram_sent boolean not null default false,
    telegram_sent_at timestamptz,
    telegram_error text,

    status text not null default 'new',
    notes text,

    first_seen_at timestamptz not null default now(),
    last_seen_at timestamptz not null default now()
);
```

### Indexes

```sql
create index if not exists ix_listings_bucket_score
on listings(bucket, score desc);

create index if not exists ix_listings_first_seen
on listings(first_seen_at desc);

create index if not exists ix_listings_last_seen
on listings(last_seen_at desc);

create index if not exists ix_listings_rent
on listings(rent);

create index if not exists ix_listings_source
on listings(source);

create index if not exists ix_listings_area
on listings(area);

create index if not exists ix_listings_alert_level
on listings(alert_level);
```

---

## Table: alert_events

Prevents duplicate Telegram alerts.

```sql
create table if not exists alert_events (
    id uuid primary key default gen_random_uuid(),

    listing_id uuid not null references listings(id) on delete cascade,

    alert_type text not null,
    channel text not null default 'telegram',
    message_hash text not null,

    sent_at timestamptz,
    attempted_at timestamptz not null default now(),
    status text not null default 'pending',
    error text,

    unique(listing_id, alert_type, channel)
);
```

### Indexes

```sql
create index if not exists ix_alert_events_listing
on alert_events(listing_id);

create index if not exists ix_alert_events_channel
on alert_events(channel);

create index if not exists ix_alert_events_status
on alert_events(status);

create index if not exists ix_alert_events_sent_at
on alert_events(sent_at desc);
```

---

## Table: job_runs

Tracks full scheduled worker runs.

```sql
create table if not exists job_runs (
    id uuid primary key default gen_random_uuid(),

    job_name text not null,
    started_at timestamptz not null default now(),
    finished_at timestamptz,

    status text not null,

    collected_count int not null default 0,
    new_count int not null default 0,
    perfect_count int not null default 0,
    urgent_count int not null default 0,
    good_count int not null default 0,
    maybe_count int not null default 0,
    rejected_count int not null default 0,
    telegram_sent_count int not null default 0,

    error_message text
);
```

---

## Table: source_runs

Tracks each collector execution.

```sql
create table if not exists source_runs (
    id uuid primary key default gen_random_uuid(),

    job_run_id uuid references job_runs(id) on delete set null,

    source_name text not null,
    started_at timestamptz not null default now(),
    finished_at timestamptz,

    status text not null,

    collected_count int not null default 0,
    new_count int not null default 0,
    perfect_count int not null default 0,
    urgent_count int not null default 0,
    good_count int not null default 0,
    maybe_count int not null default 0,
    rejected_count int not null default 0,

    error_message text
);
```

---

## Table: sources

Stores source configuration/stats.

```sql
create table if not exists sources (
    id uuid primary key default gen_random_uuid(),

    name text not null unique,
    enabled boolean not null default true,
    mode text not null,
    priority int not null default 100,
    frequency_minutes int not null default 60,

    last_success_at timestamptz,
    last_error_at timestamptz,
    last_error text,

    total_new_listings int not null default 0,
    perfect_count int not null default 0,
    urgent_count int not null default 0,
    good_count int not null default 0,
    rejected_count int not null default 0,

    useful_rate numeric(6,4) not null default 0,

    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
```

---

## Listing Status Values

```txt
new
called
visit_planned
rejected_by_user
shortlisted
finalized
expired
```

No dashboard is required, but these fields allow future manual updates if needed.

---

## Bucket Values

```txt
PERFECT
URGENT
CALL_NOW
GOOD
MAYBE
REJECTED
```

---

## Alert Types

```txt
PERFECT
URGENT
CALL_NOW
RUN_SUMMARY
DAILY_DIGEST
ERROR
```

---

## Channel Values

```txt
telegram
```

Email is intentionally excluded.

---

## External Key Strategy

Preferred:

```txt
source + canonical_source_url
```

Fallback:

```txt
source + normalized_title + rent + area + society + bhk + listing_type
```

Hash with SHA-256.

---

## Raw Payload

Store raw source-specific data in `raw_payload`.

Rules:

- Do not store secrets.
- Do not store cookies.
- Do not store auth headers.
- Avoid storing full private page HTML.
- Store only listing-specific raw data.
