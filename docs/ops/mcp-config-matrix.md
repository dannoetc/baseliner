# MCP Config Matrix

Concrete MCP server recommendations for Baseliner.

Use this as the wiring plan for the first round of integrations.

## Priority 1

| Server | Access | Main Baseliner Uses | Minimum Scope | Notes |
|---|---|---|---|---|
| GitHub / Git | Read-first | Issues, PRs, commits, checks, blame | Repo read, issues read, PR read | Add write only if you want agents to update issues/PR comments |
| Kubernetes | Read-first | Rollout status, images, logs, namespaces, pod health | Read cluster state for tenant namespaces | Add patch/update only if you want agents to deploy |
| Read-only Postgres | Read-only | Devices, runs, incidents, policies, verification | Read-only credentials per env | Highest value for data-state debugging |
| Logs / Metrics | Read-first | API errors, worker failures, rollout diagnosis | Query logs and basic metrics | Prefer environment labels matching `environment-map.yaml` |

## Priority 2

| Server | Access | Main Baseliner Uses | Minimum Scope | Notes |
|---|---|---|---|---|
| Internal docs / search | Read-only | ADRs, runbooks, workflows, product intent | Docs search/read | Keeps implementation aligned with recorded decisions |
| Artifact store | Read-only | UI screenshots, exported reports, build outputs | Artifact read | Useful for UI review and audit-heavy tasks |
| External issue tracker | Read/write optional | Roadmap/support queues outside GitHub | Project-level read | Only needed if work is split across systems |

## Suggested Environment Mapping

| Environment | GitHub | Kubernetes | Postgres | Logs | Notes |
|---|---|---|---|---|---|
| Local control-plane host | Yes | Yes | Optional | Optional | Best for release and rollout work |
| DB Check / tenant validation | Yes | Yes | Yes | Yes | Best for reproducing live defects |
| CI/staging if added later | Yes | Yes | Yes | Yes | Keep names aligned with repo docs |

## Recommended Access Policy

### Default

- GitHub: read
- Kubernetes: read
- Postgres: read-only
- Logs: read

### Elevated

Use only when you explicitly want agents to execute changes:
- Kubernetes patch/update
- GitHub issue/comment write
- Control-plane release actions

## Required Context Bindings

Every MCP integration should align with:
- `docs/ops/environment-map.yaml`
- `BUGS.md`
- `TODO.md`
- `AGENTS.md`

That means:
- environment names should match repo docs
- tenant IDs should match repo docs
- rollout verification should write back to repo state when important

## Recommended First Wiring

1. GitHub
2. Kubernetes
3. Read-only Postgres
4. Logs

This is the smallest stack that materially improves:
- bug triage
- rollout verification
- cross-turn consistency
- incident debugging

## Example Usage Model

- Bug triage:
  - query issue context in GitHub
  - verify live state in Postgres
  - inspect deploy/log state in Kubernetes/logs
  - update `BUGS.md`

- Release validation:
  - verify pushed commit in GitHub
  - confirm deployment image tags in Kubernetes
  - verify target tenant behavior via API/UI
  - update `docs/status/` or `BUGS.md` if relevant

- Architecture-sensitive change:
  - search ADRs/docs
  - inspect implementation history in GitHub
  - implement
  - record new ADR if behavior becomes intentional policy
