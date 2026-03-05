# leads-worker

Small integration service for marketing lead capture on `baselinerops.com`.

## Endpoint

- `POST /api/leads`
- `GET /healthz`
- `GET /api/leads/{leadId}/status?token=...`

## Behavior

- Validates incoming payload.
- Validates phone number.
- Applies per-IP rate limiting.
- Ignores honeypot (`website`) spam submissions.
- Optionally verifies Cloudflare Turnstile captcha.
- Stores every accepted submission in `/data/leads.ndjson`.
- Stores per-lead workflow state in `/data/leads-state.json`.
- Optionally writes each lead to Microsoft Lists (SharePoint) via Microsoft Graph.
- Posts Teams Adaptive Cards with status controls.
- Polls for unacknowledged leads and posts reminder cards until acknowledged.

## Microsoft 365 Graph setup

Set these environment variables to enable Graph writes:

- `LEAD_WORKER_M365_TENANT_ID`
- `LEAD_WORKER_M365_CLIENT_ID`
- `LEAD_WORKER_M365_CLIENT_SECRET`
- `LEAD_WORKER_M365_SITE_ID`
- `LEAD_WORKER_M365_LIST_ID`
- Optional phone field mapping:
  - `LEAD_WORKER_M365_PHONE_FIELD_NAME` (for example `Phone`)

Expected list column internal names:

- `Title`
- `WorkEmail`
- `Phone` (only when `LEAD_WORKER_M365_PHONE_FIELD_NAME` is set to this internal name)
- `Company`
- `FleetSize`
- `Message`
- `Source`
- `SubmittedAtUtc`

## Teams status controls

The worker posts Adaptive Cards with action links that hit:

- `GET /api/leads/{leadId}/status?token=...&set=acknowledged`
- `GET /api/leads/{leadId}/status?token=...&set=qualified`
- `GET /api/leads/{leadId}/status?token=...&set=disqualified`
- `GET /api/leads/{leadId}/status?token=...&set=won`
- `GET /api/leads/{leadId}/status?token=...&set=lost`

Set `LEAD_WORKER_PUBLIC_BASE_URL` to the externally reachable site URL used in cards.

## Reminder polling

- `LEAD_WORKER_REMINDERS_ENABLED=true|false`
- `LEAD_WORKER_REMINDER_INTERVAL_MINUTES=120`
- `LEAD_WORKER_REMINDER_MAX_COUNT=6`
- `LEAD_WORKER_REMINDER_POLL_SECONDS=60`

Reminders are sent only while status is `new`.

## Turnstile captcha

Backend verification:

- `LEAD_WORKER_TURNSTILE_SECRET_KEY=<secret>`
- `LEAD_WORKER_TURNSTILE_EXPECTED_HOSTNAME=baselinerops.com`
- `LEAD_WORKER_TURNSTILE_SITEVERIFY_URL=https://challenges.cloudflare.com/turnstile/v0/siteverify`

Frontend build-time site key:

- `VITE_LEAD_FORM_TURNSTILE_SITE_KEY=<site-key>`
