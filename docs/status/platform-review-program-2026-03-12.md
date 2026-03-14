# Platform Review Program — 2026-03-12

- Owner: `codex`
- Mode: `launch-critical breadth-first`
- Status: `active`
- Current component packet: `server`
- Latest completed synthesis: `docs/status/review-server-2026-03-12.md`

## Objectives

- Discover real defects before launch.
- Discover improvements that materially reduce launch and scale risk.
- Make supported behavior fully documented for operators and future engineers.
- Keep the review process durable and low-token by reusing repo-backed packets and normalized outputs.

## Triad Working Model

### Codex

- Owns queue order, packet preparation, synthesis, and final roadmap.
- Decides whether an item belongs in `BUGS.md`, `TODO.md`, `docs/status/`, or `docs/adr/`.
- Produces the official component judgment and implementation batches.

### Claude

- Performs the deep implementation review for the target component.
- Focuses on code paths, tests, operator workflows, UX, and current docs.
- Returns only normalized findings, improvements, doc gaps, and test gaps.

### Gemini

- Challenges blind spots in the same packet and Claude output.
- Focuses on contradictions, undercalled severity, missing failure modes, and documentation/spec gaps.
- Should add new signal, not restate Claude.

## Review Cycle

1. Codex prepares a compact component packet in `ops/coordination/review-packets/`.
2. Claude reviews from the packet and writes normalized output using `ops/coordination/review-results/REVIEW_TEMPLATE.md`.
3. Gemini reviews the same packet plus Claude output and writes a second normalized result.
4. Codex reconciles both reviews into a component snapshot under `docs/status/` and pushes concrete follow-up into `BUGS.md`, `TODO.md`, or `docs/adr/`.

## Token Guardrails

- One packet per component. Do not re-explain repo-wide context once it is in the packet.
- Claude result cap:
  - max `10` findings
  - max `5` improvements
  - max `5` doc gaps
  - max `5` test gaps
- Gemini result cap:
  - max `8` challenge items
- Codex synthesis should merge duplicates instead of preserving parallel narratives.

## Special Review Lenses

- Every component review should explicitly check resource-intensive execution paths, not just correctness.
- For backend/runtime components, default hot spots are:
  - policy computation and invalidation
  - queue depth, fairness, and worker polling behavior
  - report/proof/materialization paths
  - repeated list/detail queries that may hide N+1 or full-scan behavior
- Every review should also flag:
  - deprecated or compatibility-only code that no longer earns its cost
  - legacy fallback paths that should be removed, gated, or documented as temporary
  - stub/synthetic/demo behavior that can overstate production readiness

## Classification Rules

- `bug`: real defect or credible breakage
- `improvement`: better architecture, UX, reliability, or operability
- `doc_gap`: supported behavior missing or misleading in docs
- `test_gap`: missing or weak verification
- `risk`: launch or scale concern not yet proven false

Severity uses the existing repo scale:
- `S1`: critical outage/data risk/security impact
- `S2`: major feature broken / no acceptable workaround
- `S3`: moderate defect with workaround
- `S4`: minor defect or low-risk polish

## Component Queue

### Wave 1 — Launch-Critical

| Order | Component | Status | Why first |
|---|---|---|---|
| 1 | `control-plane` | `reviewed_pending_docs` | provisioning, release orchestration, secrets, tenant sync, node lifecycle |
| 2 | `server` | `reviewed_pending_fix` | tenant API semantics, workers, integrations, queues, auth |
| 3 | `control-ui` | `queued` | operator workflows for release/provisioning/health |
| 4 | `ui` | `queued` | tenant-facing workflows and operator-visible truthfulness |
| 5 | `agent` | `queued` | enrollment, execution, reporting, service/runtime behavior |

### Wave 2 — Launch Enablement

| Order | Component | Status | Why second |
|---|---|---|---|
| 6 | `tools` | `queued` | security harness, instance ops, validation tools |
| 7 | `deploy + ops` | `queued` | manifests, release/recovery process, coordination mechanics |
| 8 | `docs corpus` | `queued` | architecture, product, testing, operator docs parity |

### Wave 3 — External Surfaces

| Order | Component | Status | Why last |
|---|---|---|---|
| 9 | `baselinerops-site` | `queued` | public site quality and doc/link fidelity |
| 10 | `docs-site` | `queued` | public docs publishing and completeness |

## Definition Of Done Per Component

A component is not signed off until:

- no unresolved `S1` or `S2` launch-critical issue remains without explicit acceptance
- supported operator-visible behavior is documented
- verification path is explicit:
  - local tests/builds where applicable
  - MCP/live verification where runtime state matters
- known non-GA, stub, or synthetic behavior is explicitly called out
- follow-up work is pushed into durable repo artifacts instead of chat

## Roadmap Buckets

### Must Fix Before Launch

- security and secret handling
- restore/recovery gaps
- release/provisioning correctness
- misleading or unsafe operator workflows
- launch-critical correctness defects

### Must Document Before Launch

- supported workflows
- runbooks and recovery steps
- environment assumptions
- architecture context needed to safely change the component

### Should Improve Before Scale

- performance baselines
- fairness and backlog protection
- query plan hardening
- deeper observability and diagnostics

### Post-Launch Candidates

- low-severity polish
- lower-priority UX cleanup
- non-critical surface expansion

## Immediate Next Actions

1. Live-verify the new passive proof-of-control read behavior on the `server` proof list endpoints and decide whether explicit freshness semantics are needed before launch.
2. Validate the migration-safe `server` rollout on a tenant that has not already been manually upgraded to `c2d3e4f5a6b7`.
3. Capture live backlog/latency evidence for the new `server` integration-worker fairness controls and decide whether compliance/remediation workers need the same treatment before opening the `control-ui` wave.
4. Audit and time-bound the remaining server legacy compatibility paths.
5. Close the remaining control-plane documentation follow-through from `docs/status/review-control-plane-2026-03-12.md`.
