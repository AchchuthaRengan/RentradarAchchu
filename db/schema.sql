create extension if not exists pgcrypto;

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
    last_seen_at timestamptz not null default now(),

    constraint chk_listings_bucket check (
        bucket in ('PERFECT', 'URGENT', 'CALL_NOW', 'GOOD', 'MAYBE', 'REJECTED')
    ),
    constraint chk_listings_status check (
        status in (
            'new',
            'called',
            'visit_planned',
            'rejected_by_user',
            'shortlisted',
            'finalized',
            'expired'
        )
    )
);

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

    unique(listing_id, alert_type, channel),

    constraint chk_alert_events_channel check (channel = 'telegram'),
    constraint chk_alert_events_type check (
        alert_type in ('PERFECT', 'URGENT', 'CALL_NOW', 'RUN_SUMMARY', 'DAILY_DIGEST', 'ERROR')
    ),
    constraint chk_alert_events_status check (
        status in ('pending', 'sent', 'failed', 'skipped')
    )
);

create index if not exists ix_alert_events_listing
on alert_events(listing_id);

create index if not exists ix_alert_events_channel
on alert_events(channel);

create index if not exists ix_alert_events_status
on alert_events(status);

create index if not exists ix_alert_events_sent_at
on alert_events(sent_at desc);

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

    error_message text,

    constraint chk_job_runs_status check (
        status in ('started', 'success', 'failed', 'partial', 'skipped')
    )
);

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

    error_message text,

    constraint chk_source_runs_status check (
        status in ('started', 'success', 'failed', 'partial', 'skipped')
    )
);

create index if not exists ix_source_runs_job_run_id
on source_runs(job_run_id);

create index if not exists ix_source_runs_source_name
on source_runs(source_name);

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
    maybe_count int not null default 0,
    rejected_count int not null default 0,

    useful_rate numeric(6,4) not null default 0,

    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create or replace function record_source_stats(
    p_name text,
    p_mode text,
    p_enabled boolean,
    p_frequency_minutes int,
    p_new_count int,
    p_perfect_count int,
    p_urgent_count int,
    p_good_count int,
    p_maybe_count int,
    p_rejected_count int,
    p_status text,
    p_error text default null
)
returns sources
language plpgsql
as $$
declare
    updated_source sources;
    new_total int;
    new_perfect int;
    new_urgent int;
    new_good int;
    new_maybe int;
    new_rejected int;
    calculated_useful_rate numeric(6,4);
    adjusted_priority int;
    adjusted_frequency int;
begin
    insert into sources (
        name,
        enabled,
        mode,
        priority,
        frequency_minutes
    )
    values (
        p_name,
        p_enabled,
        p_mode,
        100,
        p_frequency_minutes
    )
    on conflict (name) do update set
        enabled = excluded.enabled,
        mode = excluded.mode,
        frequency_minutes = excluded.frequency_minutes,
        updated_at = now();

    select
        total_new_listings + greatest(p_new_count, 0),
        perfect_count + greatest(p_perfect_count, 0),
        urgent_count + greatest(p_urgent_count, 0),
        good_count + greatest(p_good_count, 0),
        maybe_count + greatest(p_maybe_count, 0),
        rejected_count + greatest(p_rejected_count, 0)
    into
        new_total,
        new_perfect,
        new_urgent,
        new_good,
        new_maybe,
        new_rejected
    from sources
    where name = p_name;

    if new_total > 0 then
        calculated_useful_rate = round(((new_perfect + new_urgent + new_good)::numeric / new_total), 4);
    else
        calculated_useful_rate = 0;
    end if;

    adjusted_priority = case
        when new_total >= 50 and calculated_useful_rate < 0.0300 then 300
        when new_total >= 20 and calculated_useful_rate > 0.1000 then 50
        else 100
    end;

    adjusted_frequency = case
        when new_total >= 50 and calculated_useful_rate < 0.0300 then greatest(p_frequency_minutes, 240)
        else p_frequency_minutes
    end;

    update sources
    set
        enabled = p_enabled,
        mode = p_mode,
        priority = adjusted_priority,
        frequency_minutes = adjusted_frequency,
        last_success_at = case when p_status = 'success' then now() else last_success_at end,
        last_error_at = case when p_status = 'failed' then now() else last_error_at end,
        last_error = case when p_error is not null then p_error else last_error end,
        total_new_listings = new_total,
        perfect_count = new_perfect,
        urgent_count = new_urgent,
        good_count = new_good,
        maybe_count = new_maybe,
        rejected_count = new_rejected,
        useful_rate = calculated_useful_rate,
        updated_at = now()
    where name = p_name
    returning * into updated_source;

    return updated_source;
end;
$$;
