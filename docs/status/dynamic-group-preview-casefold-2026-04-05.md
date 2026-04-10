# Dynamic Group Preview Casefold Fix

- Date: `2026-04-05`
- Status: `implemented_local`
- Scope: `dynamic device group preview string matching`

## Trigger

- DB Check dynamic group preview returned zero matches for rules like:
  - `OS Name contains "windows"`
  - `Hostname contains "desktop"`

## Findings

- Preview uses the dynamic-group compiler SQL fast path when possible.
- Both the SQL compiler and Python fallback evaluator treated string rules as case-sensitive.
- Real tenant values commonly use title case or uppercase, while operator input is frequently lowercase.

## Changes

- `server/src/baseliner_server/dynamic_groups/compiler.py`
  - case-fold string comparisons before SQL `contains` / `starts_with` / `ends_with`
- `server/src/baseliner_server/dynamic_groups/evaluator.py`
  - case-fold string comparisons in Python evaluation
  - case-fold list membership checks for string `contains`
- `server/tests/test_dynamic_groups_rule_engine.py`
  - added case-insensitive evaluator regression
  - added case-insensitive preview regression for OS name and hostname

## Verification

- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q /opt/baseliner/server/tests/test_dynamic_groups_rule_engine.py`

## Remaining Step

- Roll to DB Check and verify live preview on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
