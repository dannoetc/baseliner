# Multi-Agent Coordination Ledger

This directory is the shared source of truth for cross-host Codex operations.

## Objectives

- Prevent concurrent mutating actions on the same host.
- Make handoffs explicit between the primary and secondary agents.
- Preserve an audit trail for lock ownership and run outcomes.

## Ownership model

- `10.0.0.2` (`control-plane-primary`): control-plane authority.
- `172.234.239.26` (`worker-secondary`): worker/runtime authority.

Mutation ownership is defined in `hosts.yaml`.

## Layout

- `hosts.yaml`: host role, owning agent, and allowed mutation classes.
- `locks/`: active host lock files (`<host>.lock.json`) and release history.
- `runs/`: run journals and handoff notes.

## Hard lock workflow

Acquire lock before any mutating operation:

```bash
scripts/ops/agent-lock.sh acquire \
  --host worker-secondary \
  --agent codex-worker \
  --task "nginx update"
```

Refresh lock while work is active:

```bash
scripts/ops/agent-lock.sh heartbeat \
  --host worker-secondary \
  --agent codex-worker
```

Release lock after verification:

```bash
scripts/ops/agent-lock.sh release \
  --host worker-secondary \
  --agent codex-worker
```

Force release only for stale sessions:

```bash
scripts/ops/agent-lock.sh force-release \
  --host worker-secondary \
  --by codex-primary \
  --reason "stale lock after session termination"
```

## Required preflight gate

Before any mutating task on a host:

```bash
scripts/ops/preflight-node.sh --expect-role <worker|control-plane>
```

The preflight script validates role guardrails, runtime constraints, and role-based env wiring.

## Run journals

Create one run journal per coordinated change using `runs/RUN_TEMPLATE.md`.
Minimum required sections:

- scope and host target
- lock owner + run id
- commands executed
- verification checks
- rollback notes
