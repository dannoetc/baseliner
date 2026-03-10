# CLAUDE.md

Working instructions for Claude Code in `/opt/baseliner`.

## Start Here

- `AGENTS.md` is canonical. If this file and `AGENTS.md` conflict, follow `AGENTS.md`.
- For any non-trivial task, read these first:
  - `AGENTS.md`
  - `BUGS.md`
  - `TODO.md`
  - `docs/ops/environment-map.yaml`
  - relevant files in `docs/status/`
  - relevant ADRs, workflow docs, and operational docs

## Repo Map

- `server/`: tenant API, migrations, background services
- `ui/`: tenant UI
- `control-plane/`: control-plane API/services
- `control-ui/`: control-plane UI
- `agent/`: endpoint agent
- `docs/`: durable product, workflow, ops, and ADR documentation
- `internal-docs/`: deeper internal reference and operational notes

## Required Working Rules

- Document every discovered, reproduced, or credibly reported bug in `BUGS.md` in the same task.
- Bug-fix work is not complete until `BUGS.md` includes status, symptoms, reproduction, evidence, impact, root cause, resolution, and verification.
- Operator-visible behavior changes must update docs and tests.
- Regression fixes should add a regression test when feasible.
- If future work depends on current operational context, write it to `docs/status/` instead of leaving it only in chat.
- Keep environment names, tenant IDs, and rollout targets aligned with `docs/ops/environment-map.yaml`.

## MCP

Project MCP servers are defined in `.mcp.json` and approved in `.claude/settings.json`.

Configured server names:
- `github`
- `kubernetes`
- `postgres_ro`
- `logs`

Use MCP before inference when a task depends on:
- git history, PR context, or issue history
- deployment state, namespaces, rollout status, or pod logs
- live tenant or control-plane database state
- API, worker, or rollout failures

If repo docs and live state disagree, prefer live MCP evidence for current-state questions, then write durable findings back into the repo.

## Baseliner Environment Context

- This machine is a control-plane host, not a default tenant runtime.
- Primary validation instance:
  - instance: `dbcheck1771548489`
  - instance_id: `inst-783131dc`
  - namespace: `baseliner-dbcheck1771548489`
  - tenant_id: `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Control-plane API base: `https://baseliner.online/api`

Use `docs/ops/environment-map.yaml` as the source of truth if any of the above changes.

## Useful References

- workflow appendix: `docs/ops/repo-workflow.md`
- MCP setup: `docs/ops/mcp-setup.md`
- MCP client examples: `docs/ops/mcp-client-config-examples.md`
- MCP config matrix: `docs/ops/mcp-config-matrix.md`
- status snapshot guide: `docs/status/README.md`

## Execution Notes

- Prefer small, reviewable changes.
- Reuse existing patterns before introducing new ones.
- When live verification matters, use the configured MCP stack instead of relying on stale chat context.
