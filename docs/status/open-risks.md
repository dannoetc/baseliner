# Open Risks

- Date: 2026-03-06 UTC
- Scope: launch hardening snapshot

## Active Risks

### Secrets still depend on plaintext env delivery

- Impact: production credential compromise or difficult emergency rotation.
- Current mitigation: `_FILE` secret support exists in app/config paths; full secret-manager rollout is still pending.
- Owner: platform

### Backup and restore path is not yet proven by drill evidence

- Impact: launch without measured RTO/RPO or validated tenant recovery sequence.
- Current mitigation: deployment and rollback scripts exist, but restore evidence is not yet stored in repo.
- Owner: platform

### Capacity limits are not yet backed by repeatable production-like load evidence

- Impact: unknown p95/p99 behavior for report ingest, exports, queue aging, and control-plane list paths under early customer load.
- Current mitigation: `scripts/http_probe.py` added for fast route baselines; deeper load/soak coverage still pending.
- Owner: engineering

### Worker fairness and queue starvation remain partially unverified

- Impact: one noisy tenant could monopolize shared worker throughput during launch.
- Current mitigation: integration sync claiming now prefers one head-of-line job per tenant, deprioritizes tenants that already hold a running sync job, and biases toward least-recently-served tenants; queue metrics exist, but live multi-tenant validation and alert-rule proof still need to be captured, and compliance/remediation workers still lack equivalent tenant-aware fairness.
- Owner: backend

### Existing tenants must roll once to pick up dedicated integration-worker deployment

- Impact: tenants provisioned before the control-plane manifest update will keep relying on manual sync fallback until their next rollout applies the new worker deployment.
- Current mitigation: manual sync self-executes inline, and control-plane refresh/provision paths now create and roll `integration-worker`.
- Owner: backend + platform

### Stub or synthetic capability surfaces can still overstate production readiness

- Impact: operators may assume production support for workflows that are still dry-run, mock, or stub-backed.
- Current mitigation: launch scope must explicitly gate non-GA integration and synthetic paths.
- Owner: product + platform

### Defender software insights still need live API and permission validation outside stub mode

- Impact: tenant app registrations may be missing the exact MDE application permissions or regional endpoint behavior needed for production sync.
- Current mitigation: tenant-side Defender software insight path is implemented and covered by local regression tests, but live tenant verification remains outstanding.
- Owner: engineering
