# Security Risk Register

Current known security risks and compensating controls.

## RISK-SEC-0001: Secrets in `.env`

- Status: `accepted_risk` (temporary)
- Severity: `S2`
- First recorded: `2026-02-27`
- Owner: `platform`
- Review cadence: `monthly`
- Target removal date: `before production go-live`

### Description
- Baseliner currently stores operational secrets in `.env` files for local/development workflows.

### Risk
- Secret exposure risk via workstation compromise, shell history leakage, screenshots, or accidental log output.

### Compensating Controls (current)
- `.env` is gitignored.
- CI and local harness include secret scanning.
- Security findings are tracked in `SECURITY_BUGS.md` with evidence links.
- Secret values must not be pasted into issue trackers or commit messages.

### Planned Remediation
- Migrate runtime secrets to a centralized secrets manager.
- Remove long-lived plaintext secrets from `.env` for production execution paths.
- Enforce rotation and audit logging.

### Tracking
- Linked backlog item: `TODO.md` -> `Implement centralized secrets manager before production go-live`.

