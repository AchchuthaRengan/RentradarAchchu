# security.md — Security and Safety Rules

## Core Security Position

This project handles personal login credentials, Telegram credentials, and rental listing data.

Treat it as private automation.

Do not turn it into a public app.

---

## Secrets

Required secrets:

```txt
RENTRADAR_USERNAME
RENTRADAR_PASSWORD
SUPABASE_URL
SUPABASE_SERVICE_ROLE_KEY
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
```

Optional:

```txt
RENTRADAR_START_URL
HEADLESS
TIMEZONE
MIN_URGENT_SCORE
MIN_PERFECT_SCORE
MAX_TELEGRAM_ALERTS_PER_RUN
SEND_RUN_SUMMARY
```

---

## Secret Rules

Never commit:

- `.env`
- credentials
- cookies
- Playwright auth state
- browser profiles
- screenshots containing private account info unless needed as GitHub artifact
- Supabase service role key
- Telegram token

Never print:

- RentRadar password
- RentRadar username
- Telegram bot token
- Telegram chat ID
- Supabase service role key
- cookies
- auth headers
- raw request headers
- page content that may expose private account details

---

## GitHub Actions Security

Use GitHub repository secrets only.

Workflow must not echo secrets.

Avoid commands like:

```bash
env
printenv
set
```

Do not upload `.env`.

Do not cache Playwright browser profiles.

Do not upload auth state artifacts.

---

## Supabase Security

Use service role key only inside GitHub Actions/backend worker.

Do not expose service role key in any frontend.

There is no frontend.

Use Row Level Security if you later add public access.

For this worker-only version, restrict DB access to secrets.

---

## Telegram Security

Telegram messages may contain rental links and contact hints.

Do not include sensitive credentials.

Do not send full private page dumps.

Do not log Telegram API responses if they include chat metadata beyond what is needed.

Use `alert_events` to prevent duplicate message storms.

---

## RentRadar Security

Allowed:

- Login using user's valid credentials.
- Collect visible listing cards.
- Use authenticated session within the run.

Not allowed:

- bypass CAPTCHA
- bypass MFA
- bypass bot checks
- bypass paywall/access rules
- scrape hidden APIs through reverse-engineered private endpoints unless clearly permitted
- cache session cookies in GitHub artifacts
- share credentials in logs

If login fails due to bot/security check:

- stop RentRadar collector
- record source failure
- continue other sources
- send Telegram error summary
- do not attempt bypass

---

## Facebook Safety

Facebook v1 is manual import only.

Allowed:

- user copies post text/link
- system parses imported text
- system scores imported text

Not allowed:

- stealth scraping private Facebook groups
- automating Marketplace login/feed scraping
- bypassing restrictions
- collecting private group data at scale

Future safer options:

- ingest Facebook notification emails if user receives them
- manual export/import
- browser-assisted local review only with explicit user action

---

## Portal Safety

For NoBroker/Housing/MagicBricks:

- Use low-frequency focused collection.
- Respect blocking and rate limits.
- If blocked, stop collector and mark source error.
- Do not rotate proxies.
- Do not evade bot detection.
- Do not overwhelm sites.

---

## Data Minimization

Store only what is needed:

- listing title
- description/snippet
- rent
- deposit
- area
- society
- source URL
- score
- reasons
- status

Avoid storing:

- full HTML pages
- cookies
- account data
- unrelated private content
- screenshots unless needed for debugging

---

## Logging Rules

Logs should include:

- source name
- count collected
- count new
- count alerted
- error category
- artifact path

Logs should not include:

- secrets
- cookies
- headers
- raw credentials
- full private pages

---

## Alert Safety

Hard-coded Telegram cap:

```txt
MAX_TELEGRAM_ALERTS_PER_RUN
```

Default:

```txt
10
```

If more listings qualify:

- send top-ranked listings
- include overflow count in run summary
- include overflow in daily digest

---

## Failure Mode

If a collector fails:

- record `source_runs.status = failed`
- record sanitized error
- continue other collectors

If all collectors fail:

- record `job_runs.status = failed`
- send Telegram error if possible

If Telegram fails:

- record alert event failure
- do not retry infinitely
- next run may retry unsent alerts based on `alert_events.status`

---

## Dependency Hygiene

Use minimal dependencies.

Suggested:

```txt
playwright
requests
beautifulsoup4
pydantic
python-dotenv
supabase
pytest
pytest-asyncio
rapidfuzz
```

Pin versions if stability becomes an issue.

---

## Decommission Plan

When the rental search is over:

1. Disable GitHub Actions workflows.
2. Delete GitHub Secrets.
3. Delete Supabase project or tables.
4. Revoke Telegram bot if not needed.
5. Change RentRadar password if desired.
6. Archive/delete repo.

Temporary automation must be easy to kill.
