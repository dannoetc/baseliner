# AGENTS.md

Canonical repo instructions for Baseliner agents and contributors.

This file is the uppercase repo entrypoint for automated agents. Use it first. `agents.md` is a compatibility pointer only and must not carry separate instructions.

## Operating Model

Baseliner works best when repo context is durable, machine-readable, and updated as part of the work.

Required context artifacts:
- `BUGS.md`: canonical defect ledger
- `TODO.md`: current work queue
- `docs/ops/environment-map.yaml`: environment and tenant source of truth
- `docs/adr/`: architecture decision records
- `docs/status/`: lightweight operational snapshots
- `docs/runbooks/` or equivalent workflow docs: release/recovery procedures

## Required Bug Documentation Rule

- When a bug is discovered, reproduced, or credibly reported during work, document it in `BUGS.md` in the same task.
- If the bug is fixed, update the entry with:
  - status
  - symptoms
  - reproduction
  - evidence
  - impact
  - root cause
  - resolution
  - verification
- If the bug is not fixed, leave it tracked in `Open Bugs` with the current status and next-step context.
- Bug-fix work is not complete until `BUGS.md` is updated.

## Required Repo Hygiene

- Operator-visible behavior changes must update docs and tests.
- Regression fixes must add a regression test when feasible.
- New environment assumptions or rollout steps must update `docs/ops/environment-map.yaml` or the relevant workflow/runbook.
- Meaningful architectural decisions must be captured in `docs/adr/`.
- Ongoing operational state that future work depends on should be written to `docs/status/` instead of left only in chat.

## MCP Priority

When MCP servers are available, prefer live sources of truth over inference. Highest-value integrations for this repo:
- GitHub/git history
- Kubernetes/deploy state
- Read-only Postgres or equivalent data access
- Logs/metrics/traces
- Internal docs/search
- Artifact store for screenshots/build outputs

If a task depends on live tenant state, deployment state, or production-like verification, use those integrations rather than relying on stale assumptions.

## Canonical References

- Workflow appendix: `docs/ops/repo-workflow.md`
- Environment map: `docs/ops/environment-map.yaml`
- MCP setup guidance: `docs/ops/mcp-setup.md`
- MCP config matrix: `docs/ops/mcp-config-matrix.md`
- MCP client snippets: `docs/ops/mcp-client-config-examples.md`
- ADR guide: `docs/adr/README.md`
- Status snapshots: `docs/status/README.md`
