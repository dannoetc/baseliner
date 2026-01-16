# Testing

## Python (server + agent)

From repo root:

```bash
ruff format --check .
ruff check .
mypy server/src agent/src
pytest -q
```

To run only server tests:

```bash
pytest -q server/tests
```

## UI (optional)

```bash
cd ui
npm test
```
