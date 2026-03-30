# Run Handoff: Update Ownership/Freshness API Enrichment

Timestamp (UTC): 2026-03-27T20:12:00Z
Prepared by: codex

## Scope

- Target area:
  - tenant update APIs and Device Detail update workflow
- Task summary:
  - move ownership and freshness semantics out of the React-only join path and into the update API contract
- Current host reality:
  - local repo/doc/code handoff only
  - no live rollout is requested in this step

## What Was Just Completed

1. Device Detail ownership/freshness hardening landed locally.
   - explicit `Show all` / `Show fewer` overflow control
   - unresolved `winget` ownership now renders `Resolving context` / `Context unavailable`
2. Local verification passed:
   - `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
   - `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`
   - `npm --prefix /opt/baseliner/ui run build`
3. Durable repo state updated:
   - `docs/status/update-management-device-detail-hardening-2026-03-27.md`
   - `docs/status/update-management-current-step-2026-03-27.md`
   - `docs/reference/update-patch-management-spec.md`
   - `BUGS.md`
   - `TODO.md`

## Remaining Problem

`BUG-20260327-005` is still open.

Today:
- `GET /api/v1/admin/updates/offers` returns raw timestamps only.
- Ownership is still resolved in `ui/src/pages/DeviceDetailPage.tsx`.
- `GET /api/v1/admin/updates/summary` has no stale-offer / stale-scan dimension.

This means:
- non-UI consumers get no ownership/freshness semantics
- future update surfaces would need to duplicate the same joins
- the UI still depends on local policy/library fetches to render higher-trust ownership state

## Required Next Step For Claude

Implement API-level update ownership and freshness enrichment.

### Primary goals

1. Enrich `GET /api/v1/admin/updates/offers`
   - add freshness fields
   - add ownership fields
   - add owning Software Library and policy references where safe

2. Enrich `GET /api/v1/admin/updates/summary`
   - add stale-offer and/or stale-scan metrics suitable for higher-level reporting

3. Update Device Detail to consume the new server contract
   - reduce or remove React-only ownership/freshness derivation
   - keep explicit degraded states only where the API contract genuinely cannot resolve ownership

## Suggested Implementation Shape

### Server

- Likely files:
  - `server/src/baseliner_server/api/v1/admin/updates.py`
  - `server/src/baseliner_server/schemas/updates.py`
  - `server/src/baseliner_server/services/updates.py`
  - possibly policy/software-library resolution helpers if shared logic is needed

- Add offer response fields along these lines:
  - `freshness_state`
  - `freshness_age_hours` or equivalent
  - `ownership_state`
  - `ownership_library_item_id`
  - `ownership_library_item_name`
  - `ownership_policy_name`
  - `ownership_policy_assignment_ids` or a simpler policy reference if full assignment detail is too heavy

- Add summary response fields along these lines:
  - `stale_offer_count`
  - `stale_device_count`
  - optionally `aging_offer_count`
  - optionally `devices_not_scanned_within_threshold`

### UI

- Likely files:
  - `ui/src/lib/adminApi.ts`
  - `ui/src/pages/DeviceDetailPage.tsx`
  - `ui/src/pages/DeviceDetailPage.test.ts`
  - `ui/e2e/device-detail.visual.spec.ts`

- Goal:
  - treat API ownership/freshness as authoritative
  - keep UI-only fallback logic minimal and explicit

## Acceptance Criteria

1. Device Detail no longer has to invent primary ownership/freshness labels in React.
2. The offers API exposes the same semantics that the UI shows operators.
3. The updates summary API exposes at least one staleness metric.
4. Existing Device Detail UX remains intact:
   - `Show all` / `Show fewer`
   - `Resolving context` / `Context unavailable` only if still needed after API enrichment
5. Docs and tests are updated.

## Required Repo Updates

- Update:
  - `BUGS.md`
    - keep `BUG-20260327-005` current
    - resolve it if the API contract fully closes the gap
- Update:
  - `TODO.md`
    - progress or close `Move update ownership and freshness enrichment into the update APIs`
- Update:
  - `docs/reference/update-patch-management-spec.md`
    - move any now-obsolete “UI-computed only” language to the new current state
- Add or update:
  - `docs/status/` snapshot for the API-enrichment step

## Verification Targets

- Server tests:
  - targeted tests for offer enrichment and summary metrics
- UI tests:
  - `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
  - `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`
  - `npm --prefix /opt/baseliner/ui run build`

If server tests are added, record the exact command used in the status note and bug ledger.

## References

- Current step snapshot:
  - `docs/status/update-management-current-step-2026-03-27.md`
- Hardening snapshot:
  - `docs/status/update-management-device-detail-hardening-2026-03-27.md`
- Refreshed plan:
  - `docs/status/update-management-plan-refresh-2026-03-27.md`
- Current spec:
  - `docs/reference/update-patch-management-spec.md`
- Open bug:
  - `BUGS.md` (`BUG-20260327-005`)
- Backlog item:
  - `TODO.md` (`Move update ownership and freshness enrichment into the update APIs`)

## Suggested Prompt For Claude

```text
Implement the next step from ops/coordination/runs/RUN-20260327-update-ownership-api-handoff.md. Move update ownership and freshness enrichment into the server contract, then update Device Detail to consume the new API fields. Use BUG-20260327-005, TODO.md, and docs/reference/update-patch-management-spec.md as source of truth. Update tests, docs/status, TODO.md, and BUGS.md as part of the work.
```
