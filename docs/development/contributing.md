# Contributing

## Basics

- Use Python 3.12 for server/agent changes.
- Keep PRs focused and include a brief test plan.
- Update the relevant doc in `docs/` whenever you add or change behavior.

## Style and tooling

- Format and lint with Ruff:

  ```bash
  ruff format .
  ruff check .
  ```

- Type-check with MyPy:

  ```bash
  mypy server/src agent/src
  ```

## Commit hygiene

- Prefer small commits with descriptive messages.
- Avoid mixing unrelated refactors with functional changes.
