# MCP Client Config Examples

Practical Codex client snippets for Baseliner MCP wiring.

Use these examples as starting points. Keep the server inventory and naming aligned with:
- `docs/ops/environment-map.yaml`
- `docs/ops/mcp-config-matrix.md`

## Scope

These examples assume:
- Codex CLI / Codex local client
- MCP servers exposed over streaming HTTP
- read-first access by default

Recommended server names:
- `github`
- `kubernetes`
- `postgres_ro`
- `logs`

## Codex CLI Commands

Use the Codex CLI to add remote MCP servers:

```bash
codex mcp add github --url https://mcp-github.baseliner.internal/mcp
codex mcp add kubernetes --url https://mcp-k8s.baseliner.internal/mcp
codex mcp add postgres_ro --url https://mcp-postgres-ro.baseliner.internal/mcp
codex mcp add logs --url https://mcp-logs.baseliner.internal/mcp
```

Use these names consistently so prompts and runbooks can refer to the same server inventory.

## Codex `config.toml`

Equivalent direct entries for `~/.codex/config.toml`:

```toml
[mcp_servers.github]
url = "https://mcp-github.baseliner.internal/mcp"

[mcp_servers.kubernetes]
url = "https://mcp-k8s.baseliner.internal/mcp"

[mcp_servers.postgres_ro]
url = "https://mcp-postgres-ro.baseliner.internal/mcp"

[mcp_servers.logs]
url = "https://mcp-logs.baseliner.internal/mcp"
```

## Claude Code Project Config

Use project-scoped config so the repo carries the same MCP inventory for every Claude Code user.

Root `.mcp.json`:

```json
{
  "mcpServers": {
    "github": {
      "type": "http",
      "url": "${BASELINER_MCP_GITHUB_URL:-https://mcp-github.baseliner.internal/mcp}"
    },
    "kubernetes": {
      "type": "http",
      "url": "${BASELINER_MCP_KUBERNETES_URL:-https://mcp-k8s.baseliner.internal/mcp}"
    },
    "postgres_ro": {
      "type": "http",
      "url": "${BASELINER_MCP_POSTGRES_RO_URL:-https://mcp-postgres-ro.baseliner.internal/mcp}"
    },
    "logs": {
      "type": "http",
      "url": "${BASELINER_MCP_LOGS_URL:-https://mcp-logs.baseliner.internal/mcp}"
    }
  }
}
```

Shared `.claude/settings.json`:

```json
{
  "enabledMcpjsonServers": [
    "github",
    "kubernetes",
    "postgres_ro",
    "logs"
  ]
}
```

Notes:
- This keeps the shared server names aligned with `AGENTS.md` and `docs/ops/environment-map.yaml`.
- The `${VAR:-default}` pattern lets operators override endpoints locally without forking repo config.
- If authentication headers are needed later, add them in `.mcp.json` or a local Claude config override rather than renaming servers.

## Baseliner Naming Guidance

Use stable names across all clients and docs:

```text
github
kubernetes
postgres_ro
logs
```

Avoid aliases like `gh-prod`, `k8s-main`, or `dbcheck-db` unless you are intentionally modeling multiple separate servers. Stable names make instructions in `AGENTS.md`, `BUGS.md`, and runbooks reusable.

## Recommended Initial Layout

Minimal setup for this repo:

```toml
[mcp_servers.github]
url = "https://mcp-github.baseliner.internal/mcp"

[mcp_servers.kubernetes]
url = "https://mcp-k8s.baseliner.internal/mcp"

[mcp_servers.postgres_ro]
url = "https://mcp-postgres-ro.baseliner.internal/mcp"

[mcp_servers.logs]
url = "https://mcp-logs.baseliner.internal/mcp"
```

That stack is enough for most:
- bug triage
- rollout verification
- incident debugging
- “why is prod behaving differently?” work

## Environment Binding

Keep environment and tenant context outside the server names and inside:
- MCP server-side auth/routing
- query parameters or tool inputs
- `docs/ops/environment-map.yaml`

Good:
- one `kubernetes` server, then target namespace `baseliner-dbcheck1771548489`
- one `postgres_ro` server, then query tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`

Bad:
- separate ad hoc names for every instance unless there is a real permission boundary

## Access Guidance

Default recommended posture:
- `github`: read
- `kubernetes`: read
- `postgres_ro`: read-only
- `logs`: read

Only add mutation/deploy capability if you explicitly want agents to:
- patch deployments
- enqueue releases
- write issue comments

## Rollout Example

Suggested Baseliner flow once these servers exist:

1. Use `github` to verify the target commit/PR.
2. Use `kubernetes` to verify deployment image tags and rollout status.
3. Use `postgres_ro` to confirm the tenant/device/run/incident state matches expectations.
4. Use `logs` to inspect API or worker failures if the live behavior still disagrees.
5. Write durable findings back to `BUGS.md`, `TODO.md`, or `docs/status/`.

## Notes

- These examples intentionally use remote MCP URLs because that is the documented Codex config shape.
- If you later standardize on stdio-launched MCP servers, add a follow-up appendix with the exact invocation syntax used in your environment rather than mixing multiple patterns here.
