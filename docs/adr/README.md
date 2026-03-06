# ADR Guide

Use `docs/adr/` for architecture decision records.

Purpose:
- capture why a behavior exists
- distinguish intentional constraints from accidental bugs
- make future changes decision-consistent

## When to Add an ADR

Add an ADR when a change introduces or codifies:
- a non-obvious architecture choice
- a long-lived workflow or operational constraint
- a contract or compatibility rule
- a deliberate tradeoff with known consequences

## Naming

Format:
- `NNNN-short-kebab-title.md`

Examples:
- `0001-incident-center-reopen-semantics.md`
- `0002-control-plane-host-operating-mode.md`

## Required Sections

```md
# Title

- Status: proposed | accepted | superseded
- Date: YYYY-MM-DD
- Owners: engineering / product / ops

## Context

## Decision

## Consequences

## Alternatives Considered

## Revisit Trigger
```

## Rules

- Keep ADRs short and concrete.
- Link related bugs in `BUGS.md` when relevant.
- Link affected workflows/runbooks when operator behavior changes.
- If an ADR supersedes another, update both files.
