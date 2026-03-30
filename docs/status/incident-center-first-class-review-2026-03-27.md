# Incident Center First-Class Review

Date: `2026-03-27`
Owner: `codex`
Status: `dbcheck_deployed_verified`

## Trigger

- Operator review of DB Check Incident Center reported that the triage page had become hard to read.
- The linked screenshot showed `Action State` with `43` scoped items, including `33` `Needs Operator Action` remediation-failed cards, which stretched the page vertically and buried the selected incident evidence.

## Evidence Used

- User screenshot:
  - `.artifacts/ui-audit/incident-center-user-review-2026-03-27.jpg`
- Existing Incident Center audit captures:
  - `.artifacts/ui-audit/incident-center-command-deck.png`
  - `.artifacts/ui-audit/incident-center-queue.png`
- Current implementation:
  - `ui/src/pages/IncidentCenterPage.tsx`
  - `ui/src/pages/IncidentCenterPage.module.css`
  - `ui/src/pages/IncidentCenterPage.test.tsx`
  - `ui/e2e/incident-center.visual.spec.ts`
- Prior context:
  - `docs/status/ui-polish-2026-03-11.md`
  - `docs/status/incident-center-queue-convergence-2026-03-27.md`

## Verification Snapshot

- `npm --prefix /opt/baseliner/ui run build`
  - Result: `pass`
- `cd /opt/baseliner/ui && npx vitest run src/pages/IncidentCenterPage.test.tsx --reporter=basic`
  - Result: `pass`
- `cd /opt/baseliner/ui && npx playwright test e2e/incident-center.visual.spec.ts --config playwright.config.ts`
  - Result: `pass`
- Live Playwright capture against DB Check tenant data via local single-origin proxy harness
  - Result: `pass`
  - Key observed state: `Action State` rendered `Showing 3 of 33`

## Implementation Outcome

- `Action State` is now a bounded support rail rather than an unbounded inline queue renderer.
- High-volume groups now default to sampled inline cards with:
  - count-first bucket summaries
  - `Show more` disclosure
  - direct `Queue Console` handoff
- Non-approval triage cards were compressed to a clearer headline-plus-metadata pattern.
- Queue-stage classification is now shared between triage and `Queue Console`, reducing drift between the two surfaces.
- The checked-in Playwright spec now:
  - targets the `Queue Console` tab label
  - exercises a heavy-queue state on triage

## External Reviews

### Claude

- Review mode:
  - compact non-interactive Anthropic review using `claude --model haiku`
- Main takeaways:
  - `Action State` is behaving like a second queue application inside triage
  - the rail is vertically unbounded and breaks the intended three-column workspace
  - Queue Console is being duplicated inline, so triage is spending space on the wrong level of detail
  - queue cards lack a dominant line of text and are too dense to scan quickly

### Gemini

- Review mode:
  - compact non-interactive Google review using `gemini -m gemini-2.5-flash`
- Main takeaways:
  - the rail must become count-first and overflow-managed, not merely slightly compressed
  - central incident evidence needs to stay dominant in the first screenful even under degraded queue states
  - the interface currently creates urgency without summarizing what actually matters next
  - the triage-to-queue boundary needs to be explicit so operators know where full queue work belongs

## Live Validation Outcome

- Built the updated UI locally and served it through a temporary single-origin proxy that forwarded `/api` to the DB Check tenant API.
- Authenticated Playwright against live DB Check tenant data using the current tenant-admin key path from the running control-plane container.
- Captured live screenshots:
  - `/opt/baseliner/.artifacts/ui-audit-live/incident-center-2026-03-27/triage-live-local-proxy.png`
  - `/opt/baseliner/.artifacts/ui-audit-live/incident-center-2026-03-27/queue-live-local-proxy.png`
- Observed live state:
  - incidents in scope: `2`
  - selected incident: `DESKTOP-FTVVO4A`
  - triage `Action State`: `Showing 3 of 33`
  - queue console: empty approval lane, active queued/running lane, compressed closed-items archive
- Post-capture follow-up:
  - lifted metadata contrast for compact Action State cards and Queue Console metadata lines
  - reran build and live Playwright capture
- Rollout gate result:
  - Claude round 2: `acceptable_to_rollout`
  - Gemini round 2: `acceptable_to_rollout`

## DB Check Rollout

- Commit released:
  - `ee835f9d` (`Refine Incident Center queue triage workflow`)
- Immutable tags:
  - `baseliner-api:release-ee835f9d-20260327181236`
  - `baseliner-ui:release-ee835f9d-20260327181236`
- Release path:
  - initial host-side run failed at k3s image import because this shell lacked access to `/run/k3s/containerd/containerd.sock`
  - reran the same release with `sudo`, `--skip-build`, and the same immutable tag suffix
  - control-plane sync result: `failed: 0`, `updatedInstanceIds: ["inst-783131dc"]`
- Deployment verification:
  - `sudo kubectl -n baseliner-dbcheck1771548489 get deployment ...` shows both `api` and `ui` on `release-ee835f9d-20260327181236`
  - `sudo kubectl -n baseliner-dbcheck1771548489 rollout status deployment/baseliner-dbcheck1771548489-ui --timeout=180s` -> `success`
  - `sudo kubectl -n baseliner-dbcheck1771548489 rollout status deployment/baseliner-dbcheck1771548489-api --timeout=180s` -> `success`
  - live Playwright against the deployed tenant UI rendered:
    - `Action State` -> `Showing 3 of 33`
    - `Queue Console` tab present and functional
  - live rollout screenshots:
    - `/opt/baseliner/.artifacts/ui-audit-live/incident-center-2026-03-27/triage-live-dbcheck-after-rollout.png`
    - `/opt/baseliner/.artifacts/ui-audit-live/incident-center-2026-03-27/queue-live-dbcheck-after-rollout.png`
- Known non-blocking warning:
  - control-plane instance detail reported `syncStatus: synced`, but the latest sync event still includes the pre-existing feed-sync warning:
    - `POST /api/v1/admin/feed/sync-now -> http 500`
  - this warning did not block the image rollout or the live Incident Center verification

## Copy Cleanup Follow-up

- Clarified operator-facing copy on the triage and queue surfaces without changing workflow logic.
- Updated labels/text:
  - `Latest Proof Record` -> `Active Exposure Proof`
  - empty proof state now distinguishes `No active exposure` from `No proof records are available for this device yet.`
  - `Next Actions` guidance now uses direct operator language instead of shorthand
  - queue helper text now explains approval, running, and closed lanes in literal terms

## Accepted Direction

- Treat `Action State` as a bounded support rail, not a full queue inspector.
- Keep queue awareness in triage through:
  - status counts
  - a small sampled inline list
  - a direct handoff into `Queue Console` for full inspection
- Restore evidence-first reading order:
  - selected incident
  - proof/evidence
  - next action
  - queue pressure
- Compress queue-card typography so each card has:
  - one clear headline
  - one supporting metadata line
  - one status treatment
- Update visual verification so the heavy-queue case is regression-covered.

## Implemented Files

- `ui/src/pages/IncidentCenterPage.tsx`
- `ui/src/pages/IncidentCenterPage.module.css`
- `ui/src/pages/IncidentCenterPage.test.tsx`
- `ui/e2e/incident-center.visual.spec.ts`

## Artifacts

- Task manifest:
  - `ops/coordination/tasks/2026-03-27-incident-center-first-class-review.yaml`
- Packet:
  - `ops/coordination/review-packets/2026-03-27-incident-center-first-class-review.json`
- Reviews:
  - `ops/coordination/review-results/2026-03-27-incident-center-first-class-claude-round1.json`
  - `ops/coordination/review-results/2026-03-27-incident-center-first-class-gemini-round1.json`
  - `ops/coordination/review-results/2026-03-27-incident-center-live-validation-claude-round2.json`
  - `ops/coordination/review-results/2026-03-27-incident-center-live-validation-gemini-round2.json`
- Synthesis:
  - `ops/coordination/review-results/2026-03-27-incident-center-first-class-synthesis.json`
  - `ops/coordination/review-results/2026-03-27-incident-center-live-validation-synthesis.json`
