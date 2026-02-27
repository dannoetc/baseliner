# SECURITY_BUGS

Tracked lifecycle for security findings produced by Baseliner security testing.

Purpose:
- Keep a single audit-ready record of security findings and their disposition.
- Link each finding to concrete evidence artifacts.
- Enable repeatable triage, remediation, and closure verification by agents.

## Workflow

1. Report
- Add a new entry under `Open Security Issues`.
- Use id format `SEC-YYYYMMDD-###`.
- Include evidence artifact paths from `.artifacts/security/runs/<run_id>/`.

2. Triage
- Assign severity (`S1`..`S4`), SOC 2 controls, owner, and SLA due date.
- Mark exploitability and customer impact.

3. Fix
- Record code/ops changes and linked commits/PRs.
- Link deferred work to `TODO.md` if required.

4. Verify
- Run `baseliner-security verify-close --sec-id <SEC-ID>`.
- Do not mark `resolved` until verification steps and evidence are written.

5. Close
- Move to `Resolved Security Issues`.
- Retain full context and artifact links.

## Severity

- `S1`: critical, exploitable with immediate confidentiality/integrity/availability risk
- `S2`: high risk with realistic exploit path
- `S3`: moderate risk with mitigating controls/workarounds
- `S4`: low risk or hard-to-exploit condition

## Status Values

- `reported`
- `triaged`
- `accepted_risk`
- `in_progress`
- `fixed_pending_verify`
- `resolved`
- `false_positive`

## SLA Defaults

- `S1`: triage within 24h
- `S2`: triage within 2 business days
- `S3`: triage within 5 business days
- `S4`: backlog with explicit acceptance

## Open Security Issues

### SEC-20260227-001

- Status: `accepted_risk`
- Severity: `S2`
- CWE: `CWE-798`
- SOC2 Controls: `CC6.1, CC7.2`
- First seen: `2026-02-27 00:00 UTC`
- Last updated: `2026-02-27 00:00 UTC`
- Owner: `platform`
- SLA due: `2026-03-31`
- Affected components: `deploy,server,control-plane,agent`
- Fingerprint: `risk-env-secrets-plaintext`
- Evidence run: `.artifacts/security/runs/local-smoke-3/evidence-index.json`

#### Summary
- Secrets are currently stored in `.env` files for local and some operational workflows.

#### Impact
- Elevated chance of accidental exposure via host compromise, logs, screenshots, or process dumps.
- Potential confidentiality impact if credentials are re-used across environments.

#### Reproduction
1. Inspect runtime/deploy instructions and environment loading workflows.
2. Confirm secret-bearing variables are sourced from `.env`.
3. Validate no centralized secret manager is in active use for all runtime paths.

#### Resolution
- Code changes: `pending`
- Ops changes: migrate production/runtime secrets to centralized secret manager and enforce rotation
- References: `TODO.md -> Implement centralized secrets manager before production go-live`

#### Verification
- Automated: security harness secret scan enabled in CI and local runs
- Manual: verify production deploy path no longer relies on plaintext `.env` files
- Result: `pending`

#### Residual Risk
- Accepted temporarily until secret-manager migration completion.

#### Follow-ups
- `TODO.md` hardening item: `Implement centralized secrets manager before production go-live`

Use this template:

```md
### SEC-YYYYMMDD-###

- Status: `reported`
- Severity: `S2`
- CWE: `CWE-XXX` (or `unknown`)
- SOC2 Controls: `CC6.1, CC7.2`
- First seen: `YYYY-MM-DD HH:MM UTC`
- Last updated: `YYYY-MM-DD HH:MM UTC`
- Owner: `unassigned`
- SLA due: `YYYY-MM-DD`
- Affected components: `server|agent|control-plane|ui|control-ui|deploy`
- Fingerprint: `<stable finding fingerprint>`
- Evidence run: `.artifacts/security/runs/<run_id>/evidence-index.json`

#### Summary
- `<what is wrong and why it matters>`

#### Impact
- `<customer/tenant/internal impact>`
- `<exploitability notes>`

#### Reproduction
1. `<step>`
2. `<step>`
3. `<step>`

#### Resolution
- Code changes: `<files>`
- Ops changes: `<deploy/config/rotation>`
- References: `<commit/PR>`

#### Verification
- Automated: `<tests/scans>`
- Manual: `<steps + result>`
- Result: `<pass|fail|pending>`

#### Residual Risk
- `<none|accepted risk notes + expiry>`

#### Follow-ups
- `<TODO.md item/link if deferred>`
```

## Resolved Security Issues

Move completed entries here without deleting context.
