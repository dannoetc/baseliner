# Architecture overview

Baseliner is a “desired state” baseline system:

- Admin defines **policies** (resources to enforce or audit)
- Devices enroll and receive a compiled **effective policy**
- The agent executes resources and posts **runs/reports**

## Components

- **Server (FastAPI)**: enrollment, policy compilation, report ingestion, admin APIs
- **Agent (Windows)**: polls for policy, executes resources, reports results, produces support bundles
- **UI (React)**: browser admin UI for inventory, policies, runs, and libraries
- **DB (Postgres)**: stores devices, policies, assignments, runs, logs, audit events

## Key flows

1. **Enrollment**: admin mints an enroll token → device exchanges for a device token.
2. **Policy compile**: server merges policy assignments by priority into an effective policy.
3. **Execution**: agent runs the policy in audit or enforce mode and posts a run report.
4. **Inspection**: admin UI + API expose devices, runs, and audit logs.

## Integrations

- **Script library**: reusable PowerShell scripts stored server-side and referenced in policies.
- **Software library**: curated software items that compile into concrete resources.
- **OIDC** (optional): user auth for admin access; admin keys can be disabled when OIDC is enabled.
