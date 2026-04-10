# Update Management Operations Cleanup 2026-04-10

## Summary

- `/ops/operations` now reads as a live intervention and software-triage surface instead of a mixed workflow-authoring page.
- `/ops/workflows` remains the durable home for recurring approvals and schedules.
- Operators can now take a detected winget-backed software offer and complete the policy-first ownership flow directly from Operations.

## Delivered

- Added `device_hostname` to admin update offers and surfaced hostname-first labels in the raw evidence table.
- Reduced noise on `/ops/operations` by removing the large coverage-metric card stack.
- Collapsed `Detected update offers` by default and bounded the evidence table with an internal scroll area.
- Added one shared ownership modal for:
  - grouped application rows
  - onboarding suggestions
  - raw winget offer rows
- The modal supports:
  - capture to Software Library
  - create a new policy
  - add the item to an existing policy

## Follow-up

- Suggestion ordering still uses the grouped-table heuristic and should later incorporate recurrence/priority signals.
- This pass intentionally does not add direct one-off package install execution for a single software title.
