# Status Snapshots

Use `docs/status/` for lightweight current-state notes that should survive beyond chat history.

Good examples:
- `current-focus.md`
- `open-risks.md`
- `recent-rollouts.md`

Purpose:
- preserve active context between sessions
- reduce repeated rediscovery work
- keep important state in the repo instead of only in chat

## What Belongs Here

- active engineering focus
- unresolved risks
- rollout notes that are still operationally relevant
- temporary constraints or exceptions

## What Does Not Belong Here

- permanent design decisions: use `docs/adr/`
- defect history: use `BUGS.md`
- long-term product documentation: use `docs/` workflow/product sections

## Suggested File Shapes

### `current-focus.md`

- current priority areas
- work in progress
- blocked items

### `open-risks.md`

- risk
- impact
- mitigation
- owner

### `recent-rollouts.md`

- date/time
- target environment or instance
- commit/image tag
- verification result

## Rule

If future work depends on remembering current operational context, write it here rather than leaving it only in chat.
