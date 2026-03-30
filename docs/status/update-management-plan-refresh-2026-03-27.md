# Update Management Plan Refresh

Date: `2026-03-27`
Owner: `codex`
Status: `documented`

## Trigger

- Re-review the updated update/patch-management spec after shipping the first Device Detail ownership/freshness slice.
- Regenerate the execution plan based on the current implementation and the newly documented implementation gaps.

## Current Position

- Phase 1 is **partially implemented**:
  - Device Detail `Updates` now shows first-pass ownership and freshness for cached offers.
- The current slice is not yet a durable product-wide model because:
  - the table is hard-truncated at 8 rows with no overflow control
  - freshness and ownership are still computed in the React page
  - installed-software inventory still lacks the same ownership treatment

## Reviewed Open Issues Most Relevant To Current Work

- `BUG-20260327-004`
  - Device Detail offer table is hard-truncated at 8 rows with no pagination or load-more path.
- `BUG-20260327-005`
  - ownership/freshness are UI-computed only and do not yet exist in the update API contract.

## Regenerated Plan

1. Harden the shipped Device Detail slice.
   - Fix the 8-row truncation.
   - Keep summary counts and inspectable rows aligned.
   - Make degraded ownership-context states explicit instead of collapsing toward `ad hoc`.

2. Move freshness/ownership into the update APIs.
   - Enrich offers with freshness and ownership fields.
   - Enrich summary with stale-offer / stale-scan metrics.
   - Return owning Software Library / policy references where safe.

3. Extend the same model into installed-software inventory.
   - Apply the same ownership states.
   - Make inventory and update rows point to the same ownership vocabulary.

4. Only then build the app-centric workflow.
   - Combine installed state, updates, and ownership once the shared contract is stable.

5. After ownership/freshness are trustworthy, resume lifecycle closure work.
   - concrete install approvals
   - reboot verification/orchestration
   - broader WUfB scope

## Repo Updates

- Spec updated:
  - `docs/reference/update-patch-management-spec.md`
- Bugs recorded:
  - `BUG-20260327-004`
  - `BUG-20260327-005`
- Backlog refined:
  - `TODO.md` now has separate items for:
    - hardening the device-level ownership/freshness UX
    - moving ownership/freshness enrichment into the update APIs

## Notes

- This plan intentionally continues the ownership/freshness thread before returning to reboot/lifecycle closure.
- That is sequencing, not reprioritization of the overall patch-management program.
