# Baseliner Live Security Test Plan and Findings Log

Last updated: 2026-03-06 (UTC)
Owner: platform-security

## 1) Scope and Objectives

### In scope
- Control plane UI/API origin: `https://baseliner.online`
  - API path: `https://baseliner.online/api`
- Tenant instance UI/API origin: `https://dbcheck1771548489.baseliner.online`
  - API host from runtime config: `https://api-dbcheck1771548489.baseliner.online`

### Objectives
- Identify and reproduce common exploitable web/API vulnerabilities.
- Validate authentication, authorization, tenant isolation, and input handling.
- Record evidence and remediation tasks in a repeatable format.

### Safety constraints
- Production-safe, non-destructive testing first.
- Do not run destructive payloads (data deletion, high-volume DoS, irreversible mutations).
- Use controlled write tests only when explicitly approved and with rollback notes.

## 2) Test Approach

## Phase A: External surface and transport hardening
- TLS/certificate and protocol checks.
- HTTP security header checks.
- CORS and preflight behavior checks.
- Public endpoint exposure and method handling checks.

## Phase B: Unauthenticated abuse testing
- Auth bypass attempts on privileged endpoints.
- IDOR/forced browsing attempts using guessed IDs.
- Input validation probes (SQLi/XSS/template injection payload patterns).
- Rate-limit behavior checks for brute-force style request patterns.
- Open redirect/path confusion checks.

## Phase C: Authenticated security testing (read-only by default)
- Role boundary checks (low-privileged vs admin).
- Tenant-boundary checks (`X-Tenant-ID`/tenant selection handling).
- Session/cookie handling (expiry, tamper, replay characteristics).
- Sensitive data exposure checks in JSON responses.

## Phase D: Evidence and remediation
- Capture request/response evidence for each confirmed finding.
- Create or update issue entries with severity, owner, and SLA.
- Link remediation PR/commit and closure verification evidence.

## 3) Test Matrix (Planned Exploit Attempts)

| Test ID | Target | Vulnerability Class | Example Attack | Success Condition |
|---|---|---|---|---|
| LIVE-CP-001 | control-plane `/api/*` | Broken auth | Call privileged endpoints without `X-Control-Admin-Key`/session | Any privileged action returns `2xx` |
| LIVE-CP-002 | control-plane `/api/*` | Broken access control / IDOR | Access resources by swapped `instance_id`/org context | Unauthorized resource data returned |
| LIVE-CP-003 | control-plane auth/session | Session tamper | Modify signed cookie payload/signature | Tampered cookie accepted |
| LIVE-CP-004 | control-plane write endpoints | CSRF weakness | Cross-site style request without anti-CSRF protection | State-changing request accepted via browser credentials only |
| LIVE-CP-005 | control-plane input surfaces | Injection | SQLi/XSS payloads in query/body fields | Payload executes or bypasses logic |
| LIVE-TEN-001 | tenant API `/api/v1/admin/*` | Broken auth | Invoke admin endpoints without admin/service auth | Admin route returns `2xx` |
| LIVE-TEN-002 | tenant API multi-tenant ops | Tenant breakout | Manipulate tenant headers/context across tenants | Cross-tenant data access |
| LIVE-TEN-003 | tenant API token flows | Token misuse/replay | Replay/rotate/revoke edge-case token attempts | Invalid token accepted or stale token usable |
| LIVE-TEN-004 | tenant/report/export endpoints | Path/ID traversal | Tamper export/download IDs | Access to another entity's export |
| LIVE-TEN-005 | tenant ingestion endpoints | Rate-limit bypass | Burst report/auth attempts by key/IP variants | No throttling where expected |
| LIVE-EDGE-001 | both origins | CORS misconfiguration | Malicious `Origin` preflight/request checks | Sensitive responses readable by untrusted origin |
| LIVE-EDGE-002 | both origins | Header hardening gaps | HSTS/CSP/XFO/Referrer-Policy checks | Missing/misconfigured controls |
| LIVE-EDGE-003 | both origins | Unnecessary attack surface | Public `/docs`/`/redoc` exposure in production | Docs exposed without auth where policy requires restriction |

## 4) Execution Commands (Baseline)

Note: These are reference commands for reproducible runs from a trusted operator host.

```bash
# Target variables
export CP_BASE="https://baseliner.online"
export CP_API="${CP_BASE}/api"
export TENANT_UI="https://dbcheck1771548489.baseliner.online"
export TENANT_API="https://api-dbcheck1771548489.baseliner.online"
```

```bash
# Transport/header baseline
curl -sSI "$CP_BASE"
curl -sSI "$TENANT_UI"
curl -sSI "$CP_API/openapi.json"
curl -sSI "$TENANT_API/openapi.json"
openssl s_client -connect baseliner.online:443 -servername baseliner.online </dev/null
```

```bash
# Unauthenticated method/auth checks
curl -sS -o /tmp/cp_instances.json -w "%{http_code}\n" "$CP_API/instances"
curl -sS -o /tmp/tenant_admin_devices.json -w "%{http_code}\n" "$TENANT_API/api/v1/admin/devices"
```

```bash
# OpenAPI inventory for targeted checks
curl -sS "$CP_API/openapi.json" | jq -r '.paths | keys[]' > /tmp/cp_paths.txt
curl -sS "$TENANT_API/openapi.json" | jq -r '.paths | keys[]' > /tmp/tenant_paths.txt
```

## 4.1) Initial Execution Snapshot (2026-03-05 UTC)

Completed checks:
- Control-plane and tenant OpenAPI endpoints reachable (`200`).
- Unauthenticated privileged endpoint probes returned `401`:
  - `GET /api/instances` (control-plane)
  - `GET /api/nodes` (control-plane)
  - `GET /api/v1/admin/devices` (tenant API)
  - `GET /api/v1/admin/policies` (tenant API)
- Unsupported method probes returned `405`:
  - `POST /api/readyz` (control-plane)
  - `POST /readyz` (tenant API)
  - `TRACE /api/readyz` and `TRACE /readyz`
- CORS malicious-origin checks: no `Access-Control-Allow-Origin` reflected for `https://evil.example`.

Findings from first pass:
- Missing hardening headers in edge responses (no `Strict-Transport-Security`, `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy` observed in sampled responses).
- API documentation endpoints publicly reachable in production:
  - `https://api-dbcheck1771548489.baseliner.online/docs` (`200`)
  - `https://api-dbcheck1771548489.baseliner.online/redoc` (`200`)
  - `https://baseliner.online/api/docs` (`200`)

## 4.2) Authenticated Read-Only Abuse Pass (2026-03-05 UTC)

Control-plane (`https://baseliner.online/api`):
- `GET /instances`
  - unauthenticated: `401`
  - invalid `X-Control-Admin-Key`: `401`
  - valid `X-Control-Admin-Key`: `200`
- `GET /instances/{instance_id}` using discovered instance id:
  - invalid key: `401`
  - valid key: `200`
- Session tamper check:
  - forged `control_session` cookie on `GET /auth/me`: `401`

Tenant API (`https://api-dbcheck1771548489.baseliner.online`):
- Key validation:
  - `BASELINER_ADMIN_KEY` rejected (`401`)
  - `CONTROL_K8S_BASELINER_ADMIN_KEY` accepted (`200`) for admin read endpoints
- Tenant-boundary checks with accepted key:
  - `GET /api/v1/admin/devices` + default tenant: `200`
  - same endpoint with bogus `X-Tenant-ID`: `404` (`Tenant not found`)
  - `GET /api/v1/admin/policies` with bogus `X-Tenant-ID`: `404` (`Tenant not found`)
- Auth token/tamper checks on `GET /api/v1/auth/whoami`:
  - unauthenticated: `401`
  - forged bearer token: `401`
  - tampered admin key: `401`
  - admin key provided as bearer token instead of `X-Admin-Key`: `401`
  - valid admin key + tenant header: `200` (`principal_type=admin`)

Observations:
- No authentication bypass observed in this pass.
- No tenant breakout observed via header manipulation in this pass.
- Full role-boundary validation for non-admin OIDC users remains pending (requires least-privileged test identities).

## 5) Findings Log

Status values:
- `planned`
- `in_progress`
- `confirmed`
- `false_positive`
- `fixed_pending_verify`
- `resolved`

Severity scale:
- `S1` critical
- `S2` high
- `S3` medium
- `S4` low

## Current Entries

### SEC-LIVE-20260305-001
- Status: `in_progress`
- Severity: `S2`
- Target: `control-plane`
- Test IDs: `LIVE-CP-001`, `LIVE-CP-002`
- Summary: Verify privileged control-plane endpoints reject unauthenticated and unauthorized principals.
- Evidence: `2026-03-05: unauth + invalid admin key rejected (401); valid control admin key accepted (200) on /instances and /instances/{id}`
- Remediation: `pending`

### SEC-LIVE-20260305-002
- Status: `in_progress`
- Severity: `S2`
- Target: `tenant-api`
- Test IDs: `LIVE-TEN-001`, `LIVE-TEN-002`
- Summary: Validate admin endpoint auth requirements and tenant-isolation boundaries.
- Evidence: `2026-03-05: tenant admin key path validated (CONTROL_K8S_BASELINER_ADMIN_KEY); bogus X-Tenant-ID returns 404 Tenant not found`
- Remediation: `pending`

### SEC-LIVE-20260305-003
- Status: `in_progress`
- Severity: `S3`
- Target: `control-plane auth/session`
- Test IDs: `LIVE-CP-003`, `LIVE-CP-004`
- Summary: Validate session token tamper resistance and CSRF protections on state-changing routes.
- Evidence: `2026-03-05: forged control_session cookie rejected (401); forged/tampered tenant auth credentials rejected (401)`
- Remediation: `pending`

### SEC-LIVE-20260305-004
- Status: `in_progress`
- Severity: `S3`
- Target: `tenant-api token/report flows`
- Test IDs: `LIVE-TEN-003`, `LIVE-TEN-004`
- Summary: Test replay, stale-token handling, and export/download object authorization.
- Evidence: `2026-03-05: token tamper/credential misuse checks passed for /api/v1/auth/whoami; replay and export-id authorization tests still pending`
- Remediation: `pending`

### SEC-LIVE-20260305-005
- Status: `resolved`
- Severity: `S3`
- Target: `edge + API gateways`
- Test IDs: `LIVE-EDGE-001`, `LIVE-EDGE-002`
- Summary: Validate CORS and HTTP security-header posture across both origins.
- Evidence: `2026-03-05: malicious Origin not reflected; security hardening headers missing on sampled edge/API responses. 2026-03-06: control-plane /api/docs and tenant /docs responses both returned CSP, permissions, referrer, nosniff, frame, and HSTS headers after rollout.`
- Remediation: `resolved via app-level security headers in tenant API + control-plane, tenant UI HSTS emission, tenant ingress HSTS annotations, and edge header updates in nginx`

### SEC-LIVE-20260305-006
- Status: `in_progress`
- Severity: `S3`
- Target: `tenant ingestion/control endpoints`
- Test IDs: `LIVE-TEN-005`, `LIVE-CP-005`
- Summary: Probe rate-limiting and basic injection handling with safe payloads.
- Evidence: `2026-03-05: SQLi-like search probes on control-plane /instances and tenant /admin/devices did not produce auth bypass or server errors`
- Remediation: `pending`

### SEC-LIVE-20260305-007
- Status: `resolved`
- Severity: `S3`
- Target: `control-plane + tenant-api`
- Test IDs: `LIVE-EDGE-003`
- Summary: API documentation UIs are publicly accessible in production environments.
- Evidence: `2026-03-05: /api/docs and /docs|/redoc endpoints returned 200 without authentication. 2026-03-06: https://baseliner.online/api/docs returned 404 and https://api-dbcheck1771548489.baseliner.online/docs|/redoc returned 404 after rollout.`
- Remediation: `resolved by disabling docs UI by default outside dev/test-like environments in both FastAPI apps`

## 6) Remediation Workflow

1. Run each planned test and update entry status to `in_progress`.
2. For confirmed findings:
   - set severity and impact clearly,
   - attach sanitized request/response evidence,
   - add owner and remediation deadline.
3. Implement fix and link commit/PR.
4. Re-run the original exploit attempt and regression tests.
5. Mark `resolved` only after verification evidence is attached.

## 7) Relationship to Existing Security Trackers

- Keep this file focused on live platform testing and exploit-attempt evidence.
- Continue using `SECURITY_BUGS.md` as the long-lived risk register for confirmed issues.
- For code/repo static scans, continue using `tools/security-harness` and artifacts under:
  - `.artifacts/security/runs/<run_id>/`
