# MCP Setup

Recommended MCP integrations for Baseliner so agents can stay consistent, contextualized, and grounded in live truth instead of chat memory.

## Priority Order

### 1. GitHub / Git

Use for:
- issues
- PR history
- commit provenance
- blame/history for behavior changes

Why it matters:
- Prevents re-litigating past decisions.
- Makes bug/work tracking and release provenance easier to verify.

Recommended scope:
- read access to repo, PRs, issues, checks
- write access only if you want agents to open/update issues or PR comments

## 2. Kubernetes

Use for:
- deployment image tags
- rollout status
- pod logs
- namespace inventory

Why it matters:
- Eliminates guesswork during DB Check and tenant rollout verification.
- Makes image drift and stale deployment problems visible immediately.

Recommended scope:
- read-mostly access by default
- allow patch/update only if you explicitly want agents to deploy

## 3. Read-only Postgres

Use for:
- tenant/device/run state
- incident records
- policy snapshots
- deployment/result verification

Why it matters:
- Many bugs are data-state bugs, not code bugs.
- Read-only DB access is often the fastest way to verify whether the system is wrong or the UI is filtered incorrectly.

Recommended scope:
- read-only credentials
- separate prod-like and local profiles if possible

## 4. Logs / Metrics / Traces

Use for:
- API errors
- worker failures
- rollout diagnostics
- request/response timing

Why it matters:
- Shortens incident/debug loops dramatically.
- Reduces dependence on ad hoc shell access.

## 5. Internal Docs / Search

Use for:
- ADRs
- runbooks
- workflow docs
- environment conventions

Why it matters:
- Keeps implementation aligned with documented intent.

## 6. Artifact Store

Use for:
- screenshots
- generated reports
- exported test/build outputs

Why it matters:
- Useful for UI verification and audit-heavy tasks.

## Suggested Minimal MCP Stack

If you only add a few integrations first, use this order:

1. GitHub
2. Kubernetes
3. Read-only Postgres
4. Logs

That combination covers most Baseliner debugging, release, and consistency problems.

## Operational Guidance

- Prefer read-only integrations by default.
- Add write/deploy capabilities only where you explicitly want agents to execute operational changes.
- Keep environment names, tenant IDs, and deployment targets aligned with `docs/ops/environment-map.yaml`.
- When a task uses MCP to discover a bug or verify a rollout, update `BUGS.md`, `TODO.md`, or the relevant docs so the knowledge becomes durable.

## Client Config Snippets

Copyable Codex-oriented examples live in:
- `docs/ops/mcp-client-config-examples.md`

Use that doc when wiring actual client config for:
- GitHub
- Kubernetes
- read-only Postgres
- logs
