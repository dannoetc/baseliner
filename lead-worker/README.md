# leads-worker

Small integration service for marketing lead capture on `baselinerops.com`.

## Endpoint

- `POST /api/leads`
- `GET /healthz`

## Behavior

- Validates incoming payload.
- Applies per-IP rate limiting.
- Ignores honeypot (`website`) spam submissions.
- Stores every accepted submission in `/data/leads.ndjson`.
- Optionally writes each lead to Microsoft Lists (SharePoint) via Microsoft Graph.
- Optionally posts a Teams webhook alert.

## Microsoft 365 Graph setup

Set these environment variables to enable Graph writes:

- `LEAD_WORKER_M365_TENANT_ID`
- `LEAD_WORKER_M365_CLIENT_ID`
- `LEAD_WORKER_M365_CLIENT_SECRET`
- `LEAD_WORKER_M365_SITE_ID`
- `LEAD_WORKER_M365_LIST_ID`

Expected list column internal names:

- `Title`
- `WorkEmail`
- `Company`
- `FleetSize`
- `Message`
- `Source`
- `SubmittedAtUtc`
