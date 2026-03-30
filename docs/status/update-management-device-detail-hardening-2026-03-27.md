# Update Management Device Detail Hardening

Date: `2026-03-27`
Owner: `codex`
Status: `local_verified`

## Trigger

- Execute the first follow-up from the refreshed update-management plan:
  - harden the shipped Device Detail ownership/freshness slice before moving the semantics into the API contract

## Problem

- The update-offer table was still effectively bounded to 8 visible rows.
- Unresolved `winget` ownership context could collapse toward `Ad hoc`, which weakened trust in the first ownership slice.

## Implementation Outcome

- Device Detail `Updates` now exposes an explicit `Show all` / `Show fewer` control for cached offers.
- The table header/footer now makes it clear whether the operator is seeing a subset or the full cached set.
- `winget` offers no longer collapse unresolved ownership into `Ad hoc` while Software Library context is missing:
  - loading state renders `Resolving context`
  - failed/degraded state renders `Context unavailable`
- The patch snapshot rail now calls out unresolved ownership context when present.

## Files

- `ui/src/pages/DeviceDetailPage.tsx`
- `ui/src/pages/DeviceDetailPage.module.css`
- `ui/src/pages/DeviceDetailPage.test.ts`
- `ui/e2e/device-detail.visual.spec.ts`
- `BUGS.md`
- `TODO.md`
- `docs/reference/update-patch-management-spec.md`

## Verification Snapshot

- `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
  - Result: `pass`
- `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`
  - Result: `pass`
- `npm --prefix /opt/baseliner/ui run build`
  - Result: `pass`

## Follow-up Position

- `BUG-20260327-004` is resolved.
- `BUG-20260327-005` remains open because ownership/freshness are still UI-computed rather than server-enriched.
- The next implementation step is API-level ownership/freshness enrichment.
