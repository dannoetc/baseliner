# Update and Patch Management Current-State Spec

Last updated: `2026-03-28`
Owner: `codex`
Status: `current_state`

## Purpose

This document compiles Baseliner's currently implemented update and patch-management model.

It is primarily a current-state spec. It describes what Baseliner does today, documents known implementation gaps, and includes a recommended next-steps section for planned expansion. Sections marked with "not yet" or "not currently" describe intentional scope limits, not bugs. The Known Implementation Gaps section documents bugs and incomplete logic found in code review.

Current state covers:

- local update orchestration on Windows endpoints
- policy-managed package lifecycle through Software Library and `winget.package`
- Microsoft 365 / Intune update-posture ingestion and insight generation

## Product Definition

Baseliner currently treats update and patch management as three related but distinct capabilities:

1. Local patch orchestration
   - Baseliner can scan and install updates directly on enrolled Windows devices using:
     - `winget`
     - Windows Update software updates
   - This is operator-driven or schedule-driven command orchestration.

2. Policy-managed application currency
   - Baseliner can enforce desired application state through policy resources, especially `winget.package` and Software Library items that compile into concrete agent resources.
   - This is desired-state management, not just one-off patching.

3. External update-posture visibility
   - Baseliner ingests Microsoft 365 / Intune Windows Update for Business posture and produces update-focused insights.
   - This is currently reporting and insight generation, not direct Intune-native update control.

## What Is In Scope Today

- Windows endpoint-local `update_scan`
- Windows endpoint-local `update_install`
- Sources:
  - `winget`
  - `windows_update`
- Windows Update classifications:
  - `security`
  - `quality`
- Reboot policy:
  - `defer`
  - `allow`
- Manual targeting scopes:
  - `tenant`
  - `group`
  - `device`
- Approval-gated scheduled installs
- Device-scoped cached update offers persisted on the server
- Update command history with derived lifecycle/failure summaries
- Device Detail update controls
- Admin maintenance / operations update controls
- Intune Windows update posture insights
- Policy-managed `winget.package` resources and Software Library items for ongoing application maintenance

## What Is Explicitly Not In Scope Yet

- Feature update orchestration
- Driver update orchestration
- Full Windows Update for Business lifecycle modeling
- Concrete install-plan approval for specific package or KB selections
- Rich reboot scheduling, notification, and post-reboot verification
- Intune-native enforcement of update rings from Baseliner policy

## Capability Model

### 1. Local Patch Orchestration

This is the `updates` command model implemented through one-off device commands.

Core behaviors:

- The server queues `DeviceCommand(type=one_off)` records with payload `source=updates` and `op` set to:
  - `update_scan`
  - `update_install`
- The agent executes those operations locally on Windows.
- Results are reported as JSON command completion payloads.
- The server parses command output and upserts detected offers into `DeviceUpdateOffer`.

Supported sources:

- `winget`
  - Used for available-upgrade discovery and bulk `upgrade --all`
- `windows_update`
  - Uses the local Windows Update COM APIs
  - Currently limited to software updates and the `security` / `quality` classification split

### 2. Policy-Managed Package Updates

This is the desired-state path, separate from the ad hoc `updates` panel.

Core behaviors:

- Policy documents support `winget.package`.
- `winget.package` resources are normalized and validated in policy documents.
- Software Library items can represent `winget` or PowerShell-backed software.
- Software Library items compile into concrete agent resources during effective-policy compilation.
- The agent's `WingetPackageHandler` performs detect, install, upgrade, uninstall, validation, and pre/post-install script handling.

This means Baseliner already has two package-maintenance modes:

- ad hoc package updating through local `update_install`
- policy-enforced package state through `winget.package` and Software Library

### 3. External Posture and Insights

Microsoft 365 ingestion currently contributes update context in two ways:

- Intune managed Windows device compliance posture can produce `software_update` insights
- Missing Windows Update for Business configuration can produce a tenant-level `software_update` insight

This posture is currently informational and triage-oriented.

## Architecture

### Server Components

Primary update-specific server modules:

- `server/src/baseliner_server/api/v1/admin/updates.py`
- `server/src/baseliner_server/schemas/updates.py`
- `server/src/baseliner_server/services/updates.py`
- `server/src/baseliner_server/services/remediation_automation.py`
- `server/src/baseliner_server/services/device_capabilities.py`
- `server/src/baseliner_server/services/integration_sync.py`

Supporting policy/package components:

- `server/src/baseliner_server/api/v1/admin/software_library.py`
- `server/src/baseliner_server/core/policy_validation.py`
- `server/src/baseliner_server/services/policy_compiler.py`

### Agent Components

Primary agent modules:

- `agent/src/baseliner_agent/device_commands.py`
- `agent/src/baseliner_agent/winget.py`
- `agent/src/baseliner_agent/winget_bootstrap.py`
- `agent/src/baseliner_agent/resources/winget_package.py`

### UI Components

Primary UI modules:

- `ui/src/components/admin/UpdatesPanel.tsx`
- `ui/src/components/admin/MaintenancePanel.tsx`
- `ui/src/components/admin/OperationsPanel.tsx`
- `ui/src/components/admin/WorkflowsPanel.tsx`
- `ui/src/pages/DeviceDetailPage.tsx`

## Data Model

### Update Approval

`UpdateApproval` stores scoped approval and scheduling guardrails.

Fields/operators care about:

- scope:
  - `tenant`
  - `group`
  - `device`
- status:
  - `approved`
  - `paused`
- allowed sources
- allowed Windows classifications
- reboot policy
- `approval_required`
- reason / operator context

Effective-approval lookup is precedence-based:

- device scope first
- then group scope
- then tenant scope

### Device Update Offer

`DeviceUpdateOffer` is the persisted cache of device-level detected offers.

Each row includes:

- device id
- source
- update key
- title
- classification
- KB ids
- current version
- available version
- reboot-required flag
- status
- raw provider payload
- detection timestamps

Server behavior:

- offers are replaced per device per source when new command output arrives
- offer persistence is derived from command completion, not from a separate polling system

### Update Command History

The history model is derived from `DeviceCommand` records whose payload identifies them as update commands.

Derived fields include:

- action:
  - `scan`
  - `install`
- trigger:
  - `manual_api`
  - `automation_schedule`
- lifecycle state:
  - `queued`
  - `scanning`
  - `installing`
  - `scan_succeeded`
  - `reboot_pending`
  - `install_partial`
  - `verified`
  - `failed`
  - `canceled`
  - `expired`
- failure class:
  - `parser_failure`
  - `missing_dependency`
  - `winget_failure`
  - `windows_update_failure`
  - `execution_failure`

## API Surface

Admin update APIs:

- `GET /api/v1/admin/updates/summary`
- `GET /api/v1/admin/updates/approvals`
- `PUT /api/v1/admin/updates/approvals`
- `GET /api/v1/admin/updates/offers`
- `POST /api/v1/admin/updates/scan`
- `POST /api/v1/admin/updates/install`
- `GET /api/v1/admin/updates/history`

Manual action request shape:

- scope type and optional scope id
- sources
- Windows classifications
- reboot policy
- reason

The API queues commands only for devices that support update commands.

## Command Execution Model

### Queueing

Server-side queueing rules:

- update actions are enqueued as one-off device commands
- duplicate active commands are suppressed per device per operation
- unsupported devices are skipped instead of receiving commands
- scheduled installs are blocked unless effective approval is `approved`
- scheduled installs are also intersected with approval-allowed sources and classes

### Agent Execution

Agent behavior for `update_scan`:

- resolve requested sources and classification filters
- for `winget`:
  - detect available upgrades via the local winget path
- for `windows_update`:
  - use `Microsoft.Update.Session` and `CreateUpdateSearcher()`
  - search `IsInstalled=0 and Type='Software' and IsHidden=0`
  - classify results heuristically as `security` or `quality`
- return:
  - counts
  - offers by source
  - stdout / stderr tails
  - optional engine metadata

Agent behavior for `update_install`:

- run source-specific install logic sequentially
- `winget` path:
  - `winget upgrade --all --silent --accept-package-agreements --accept-source-agreements --disable-interactivity`
- Windows Update path:
  - build an update collection from matching search results
  - run the local Windows Update installer
- after install:
  - re-scan offers by source
  - compute installed / failed / remaining counts
  - report reboot-required and reboot-deferred state

### Progress Model

Update commands use the shared command progress model already used by other active command types.

Phases emitted include:

- `prepare`
- `execute`
- `collect`
- `upload`
- `complete`

This is best-effort progress reporting and must not break command execution if progress posts fail.

## Remediation Lifecycle

Update management has a full lifecycle that runs from initial offer detection through installation and post-install confirmation. Operators and compliance reviewers should understand how an offer moves through this lifecycle, because the current model does not guarantee a background polling loop — offer freshness is tied to when a scan command last ran.

### Lifecycle Stages

An individual update offer follows this path:

1. **Detected** — A `update_scan` command completes. The server parses output and upserts offers into `DeviceUpdateOffer`. Each offer records `detection_timestamps` and the raw provider payload.

2. **Approval gate (scheduled path only)** — Scheduled installs require an active `UpdateApproval` with status `approved` for the device's effective scope. Manual installs bypass this gate; an operator can queue `update_install` manually regardless of approval state.

3. **Install queued** — An `update_install` command is queued for the device. Lifecycle state: `queued`.

4. **Installing** — The agent begins the install sequence. Lifecycle state: `installing`. Step-complete progress events report activity without blocking execution.

5. **Post-install re-scan** — Immediately after install, the agent re-scans all requested sources and reports installed / failed / remaining counts alongside new offer state.

6. **Resolved state** — The command resolves to a terminal lifecycle state. For `update_scan` commands:
   - `scan_succeeded` — scan completed and offer cache updated
   - `failed` — scan could not complete; failure class recorded

   For `update_install` commands:
   - `reboot_pending` — installs applied, reboot not yet executed (reboot policy was `defer`)
   - `install_partial` — some packages installed, others failed
   - `verified` — installs applied and post-install re-scan confirms zero remaining offers for the installed sources and classifications
   - `failed` — install could not complete; failure class recorded

7. **Offer cache updated** — `DeviceUpdateOffer` rows for the device and source are replaced with the post-install re-scan result. An offer that was installed and is no longer present in the re-scan result is cleared from the persisted cache.

### Offer Freshness and Staleness

Offer data is only as fresh as the last completed scan command for that device. There is no background polling loop independent of command execution.

Implications for operators:

- A device that has not been scanned recently will show the last-known offer set, not current state.
- `detection_timestamps` in `DeviceUpdateOffer` are the source of truth for offer age.
- Operators should treat offer data as a snapshot, not a live feed.
- The preflight summary (`preflight_summary`) provides a lightweight update-count and reboot-pending signal that is refreshed independently during agent check-ins, giving a lower-cost freshness signal between full scan commands.

Offer staleness is now computed server-side for cached offers and surfaced through both `GET /api/v1/admin/updates/offers` and `GET /api/v1/admin/updates/summary`. The current contract exposes:

- per-offer `freshness_state`
- per-offer `freshness_age_hours`
- fleet-summary `stale_offer_count`
- fleet-summary `stale_device_count`
- fleet-summary `aging_offer_count`

The model is still coarse. Baseliner does not yet expose configurable SLA windows, age distributions, or a reporting surface that treats freshness as first-class compliance evidence.

### Scan Cadence and Scheduling

Because offer freshness depends on scan command execution, the scan schedule is the primary mechanism for keeping patch posture current. Baseliner's automation schedule system supports `update_scan` and `update_install` payloads on configurable recurrences.

Recommended operational patterns:

| Goal | Recommended approach |
|------|----------------------|
| Daily patch visibility without overhead | Schedule `update_scan` nightly across the tenant |
| Weekly automated patching | Schedule `update_install` weekly; approval required for this to execute |
| Compliance evidence at a fixed cadence | Schedule `update_scan` on a fixed schedule so detection timestamps align with your reporting window |
| Targeted endpoint refresh | Queue manual `update_scan` from the device detail or admin update panel |

Key scheduling constraints:

- Scheduled `update_install` is blocked unless the effective `UpdateApproval` for the device is `approved`.
- Audit windows can suppress scheduled execution without canceling the approval.
- Manual `update_install` is still allowed even when scheduled installs are paused, so operators retain emergency override capability.
- Scan and install commands have per-device duplicate suppression — a device cannot accumulate parallel commands for the same operation.

The agent's `preflight_summary` is refreshed on each agent check-in and contributes a lightweight Windows Update count and reboot-pending signal. This is not a replacement for a full scan, but it means Device Detail can surface update posture even before the next scheduled scan runs.

## Compliance and Audit Context

Baseliner's update management is designed to generate durable, auditable evidence of patch posture — not only to apply updates, but to demonstrate that updates were detected, approved, applied, and confirmed.

### Evidence Generated

Every update operation produces audit-traceable records:

| Evidence | Source |
|----------|--------|
| Detected offers with timestamps | `DeviceUpdateOffer` — detection_timestamps per device per source |
| Approval decisions with scope and reason | `UpdateApproval` — scope, status, reason, allowed sources and classifications |
| Install command audit trail | `DeviceCommand` — trigger (manual or scheduled), queued time, completion time |
| Lifecycle outcomes | Update command history — lifecycle state, failure class, installed/failed/remaining counts |
| Post-install confirmation | Re-scan output embedded in command completion payload |
| Agent-reported reboot state | Reboot-required and reboot-deferred flags per command |

### Compliance Use Cases Supported Today

- **Demonstrating patch detection cadence**: Scan command history with timestamps shows when devices were last assessed for available updates. Combined with scheduled scan automation, operators can demonstrate consistent detection at a defined frequency.

- **Demonstrating patch approval workflow**: `UpdateApproval` records with scope, status, and operator reason provide an auditable record of who approved what, at what scope, and when. Approval is required for automated install — this is not optional for scheduled paths.

- **Demonstrating patch application and outcome**: Install command history with lifecycle states (`verified`, `install_partial`, `reboot_pending`, `failed`) provides per-device, per-run evidence of what was applied and whether it succeeded.

- **Distinguishing security from quality updates (Windows Update only)**: Windows Update classification (`security` vs `quality`) is propagated through offers, approvals, and command history for WU-sourced patches. Note: winget offers always carry `classification = "software"` — the security/quality split does not apply to winget-sourced packages. See implementation gaps.

- **Intune posture correlation**: For tenants with Microsoft 365 integration, Baseliner ingests Intune Windows Update for Business posture and surfaces compliance-relevant insights for devices with non-compliant posture or missing WUfB configuration.

### Current Compliance Gaps

The following are known limitations relative to a complete audit-ready patch management program:

- **Offer age is still coarse**: Per-offer freshness labels and summary stale/aging counts now exist in the offers API and summary panel, but Baseliner still does not surface configurable scan-SLA treatment or richer fleet-wide freshness reporting.
- **No patch compliance rate metrics**: The summary panel shows offer counts, not a percentage-patched-within-SLA or fleet-wide compliance rate.
- **No per-package or per-KB approval**: Approval is broad-scope (source + classification), not tied to specific package IDs or KB numbers. Operators cannot approve KB1234 while deferring KB5678.
- **No post-reboot verification**: `reboot_pending` is reported, but Baseliner does not currently re-verify after reboot to confirm the deferred reboot was completed and the install is now confirmed.
- **`security` / `quality` classification is unreliable for winget offers**: The agent always stores `classification = "software"` for winget-sourced offers. Only Windows Update offers receive the security/quality split. This means any approval or compliance logic that filters by classification has no effect on the winget install path. See implementation gaps below.

## Operator Surfaces

### Admin Updates / Operations Surfaces

The admin maintenance / operations surfaces currently provide:

- summary counters
- source/classification defaults
- reboot policy selection
- scoped manual scan/install queueing
- grouped application review on both `UpdatesPanel` and the routed `OperationsPanel`
- detected-offer browsing with ownership/freshness treatment
- update command history

### Maintenance / Workflow Scheduling

Automation schedules support `update_scan` and `update_install` with configurable sources, Windows classifications, and reboot policy. For scheduling constraints and recommended cadence patterns, see [Scan Cadence and Scheduling](#scan-cadence-and-scheduling) in the Remediation Lifecycle section.

### Device Detail

Device Detail currently exposes update management in two places:

1. Overview
   - compact `Patch posture`
   - offer count and reboot summary
   - quick handoff into the Updates tab

2. Dedicated `Updates` tab
   - source selection
   - Windows classification selection
   - reboot policy
   - freeform reason
   - buttons for:
     - `Scan updates`
     - `Queue install`
     - `Refresh inventory context`
   - detected offer table
   - recent update activity

The device view is intentionally scoped to a single endpoint and cached offer state.

As of `2026-03-27`, Device Detail also carries the first implemented slice of the ownership/freshness plan:

- cached update offers are labeled as `Fresh`, `Aging`, or `Stale` based on detection timestamp
- `winget` offers are labeled as:
  - `Managed by policy`
  - `Library managed`
  - `Ad hoc`
- `windows_update` offers remain explicitly separate from application ownership semantics
- installed-software inventory on the same page now uses the same application ownership vocabulary by joining preflight software names against Software Library items and policy-managed `winget.package` ids
- managed rows now link directly into the owning Software Library item, and policy-managed rows link into Policy Detail when compiled policy metadata can safely identify the winning source resource
- the updates rail summarizes policy-managed count, library-only count, and stale-offer count

This is a device-scoped operator aid, not yet a fully shared application-ownership model across the product.

## Preflight and Inventory Context

`preflight_summary` contributes update context even outside direct update commands.

Current preflight output includes:

- `winget` availability and bootstrap guidance
- `windows_update` scan status
- available Windows Update count
- reboot-pending state

This is why Device Detail can show patch posture even before a new install command is run.

## Policy-Managed Package Maintenance

This is the desired-state side of patch management.

Current capabilities:

- policy documents accept `winget.package`
- the validator enforces package id and `ensure` semantics
- compiler de-dupes `winget.package` resources by catalog identity when possible
- Software Library supports `winget` items and PowerShell-backed items
- `winget` Software Library items can reference pre-install and post-install PowerShell scripts
- compiled software resources are executed by the agent's `WingetPackageHandler`

Operationally, this means Baseliner already supports:

- one-off package updating
- package rollout through policy assignment
- staged version movement through Software Library publishing

## Inventory Integration and Application Ownership

Update management is only fully useful if application inventory, update offers, and policy ownership converge into one operator model. Baseliner already has the raw ingredients for this:

- installed-software inventory from `preflight_summary`
- detected offers from `DeviceUpdateOffer`
- Software Library definitions for managed applications
- policy compilation and assignment for `winget.package` and software-library-backed resources

What is still missing is a single ownership treatment that tells the operator whether a specific application is:

- unmanaged inventory
- being patched ad hoc only
- represented in Software Library but not actively enforced
- actively managed by policy

### Current Inventory and Ownership Gaps

- **App-centric workflow is still incomplete at fleet scope**: Baseliner now has unified application workflows on Device Detail and on the admin operations route, but only Device Detail can join installed inventory, offers, and policy compilation context on one page.
- **Ownership is still only partially surfaced**: Device Detail and the admin maintenance `Updates` surface now expose ownership labels on cached offers, but broader reporting surfaces still do not, and fleet inventory still lacks a first-class ownership contract.
- **Drill-through is richer on Device Detail than elsewhere**: Device Detail can open both Software Library and, when possible, Policy Detail. The broader admin operations surface currently preserves Software Library drill-through only.
- **No managed/unmanaged coverage treatment**: Operators cannot quickly distinguish which important applications are under Baseliner policy management and which are only showing up as raw inventory or patch offers.
- **Inventory informs context, not control**: Inventory data is present, but it does not yet govern grouping, ownership, or conversion into policy-managed software workflows.
- **Bounded list-management is not yet product-wide**: Device Detail and the admin maintenance `Updates` surface now use explicit disclosure for application/offer-heavy views, but broader reporting surfaces still do not carry the same treatment.

## Intune / Microsoft 365 Update Posture

Current Microsoft 365 update integration is posture-oriented.

Implemented behaviors:

- ingest Intune managed devices
- ingest Intune Windows Update for Business configuration presence
- generate update-focused insights when:
  - a Windows device reports non-compliant or conflicting update posture
  - no Windows Update for Business configuration is observed

Current behavior does not yet include:

- modeling update rings as first-class Baseliner policies
- direct orchestration of Intune update actions
- full WUfB lifecycle and approval workflows

## Guardrails

Current guardrails include:

- capability-aware command queueing
- duplicate active update-command suppression
- approval gating for scheduled installs
- source/classification intersection between schedules and approvals
- reboot policy carried through command payloads
- persisted device-offer cache for operator review instead of ephemeral-only command output
- derived lifecycle/failure summaries so operators do not need to parse raw logs for common states

## Current Constraints

### Scope

- Windows Update coverage is limited to software updates, not the full Windows servicing surface.
- Windows Update classification is currently reduced to `security` vs `quality` — feature updates and drivers are out of scope.
- Device-side execution depends on agents that support the update command set (capability flag or version fallback).

### Approval and Control

- Install approval is broad-scope (source + classification), not a concrete package or KB approval.
- Reboot handling is limited to `defer` vs `allow` — no reboot scheduling, user notification, or post-reboot verification.
- Manual update installs are still allowed even if scheduled installs are paused.
- Intune update reporting is posture/configuration-oriented and is not a direct control path.

### Freshness and Observability

- Offer persistence is derived from command completion only — there is no background polling loop that refreshes offer state independently of scan commands.
- Offer staleness is now surfaced on Device Detail cached offers, but not yet as a shared fleet-wide SLA/compliance signal.
- The preflight summary (`preflight_summary`) provides a lightweight Windows Update count and reboot-pending signal on agent check-in, but this is not a substitute for a full scan.
- There is no fleet-wide patch age or SLA-tracking metric — the summary panel shows offer counts, not time-since-detected or compliance rates.

### Third-Party Package Management

- `winget upgrade --all` applies all available winget upgrades as a bulk operation — there is no per-package selection, test window, or differential approval within a single install command.
- Package-level or KB-level approval is not yet implemented; approval grants a source and classification, not a specific update.
- The transition from ad hoc `update_install` to policy-managed `winget.package` state (the desired-state path) is not automatically suggested — operators must recognize the pattern and move software into Software Library manually.
- Device Detail now exposes a first ownership pass on both detected offers and installed-software inventory, and those states now drill into Library/Policy Detail.
- The routed admin operations surface now exposes grouped application ownership/freshness for fleet offer review, but it is still offer-backed rather than a true fleet inventory join.

## Recommended Mental Model

Use these terms consistently:

- `Updates`
  - local scan/install orchestration on enrolled Windows devices
- `Patch posture`
  - cached device-level offer and reboot state surfaced in UI
- `Software Library / winget.package`
  - desired-state application lifecycle management
- `Intune update posture`
  - externally ingested reporting and insight generation

Do not collapse these into one feature in product or engineering discussions. They are connected, but they are not the same control path.

## Known Implementation Gaps

These are bugs and gaps identified from code review of the actual implementation. They are distinct from the product-level constraints above, which describe intentional scope limits.

### Winget install ignores classification filters

`agent/src/baseliner_agent/device_commands.py` runs `winget upgrade --all` unconditionally when `update_install` includes the winget source. The `windows_classifications` filter from the approval and command payload has no effect on the winget path — it only filters Windows Update operations. An operator who approves `security` only and queues an install still gets every available winget upgrade applied.

Related: winget offer records are stored with `classification = "software"` hardcoded, not `security` or `quality`. This means the security/quality split in offers, approvals, and history is meaningless for all winget-sourced packages.

**Files**: `agent/src/baseliner_agent/device_commands.py` (winget install block, offer construction)

### Windows Update security classification uses keyword matching

Windows Update offers are classified as `security` or `quality` based on whether the category name or title contains the string `"security"` (case-insensitive). A WU update titled "Microsoft Security Essentials" would classify as security. A CVE fix with a generic title would not. This is the only mechanism — there is no use of `MsrcSeverity` or update category GUIDs for classification.

**File**: `agent/src/baseliner_agent/device_commands.py` (WU offer construction)

### Windows Update offers have null version fields

`current_version` and `available_version` are stored as `null` for all Windows Update offers. The Windows Update COM API does not surface package versions in the same way winget does. These fields render as empty in the offer table. Any compliance output that relies on version evidence for WU patches will be missing that data.

**File**: `agent/src/baseliner_agent/device_commands.py` (WU offer construction)

### Winget reboot detection is always false

Winget offer records always set `reboot_required = false`. The winget install exit codes `3010` and `1641` are checked to set a command-level reboot flag, but individual offer rows in the post-install re-scan are still stored with `reboot_required = false`. The reboot signal exists at the command level but not at the per-offer level for winget.

**File**: `agent/src/baseliner_agent/device_commands.py` (winget offer construction, post-install re-scan)

### Offer table uses disclosure, not pagination

Device Detail now exposes overflow through an explicit `Show all` / `Show fewer` control, so operators can inspect the full cached-offer set from the page. This resolves the earlier hidden 8-row truncation problem, but there is still no pagination or server-driven windowing for larger offer sets.

**Files**: `ui/src/pages/DeviceDetailPage.tsx`; `ui/e2e/device-detail.visual.spec.ts`

### Application workflow uses disclosure, not pagination

Device Detail now applies the same bounded-list pattern to the `Applications` table that it already uses for cached offers. Operators can expand into the full application set when needed, but there is still no pagination or server-driven windowing for larger inventories.

**Files**: `ui/src/pages/DeviceDetailPage.tsx`; `docs/status/update-management-app-workflow-2026-03-27.md`

### Installed-software ownership is still UI-side and name-based

Update offers now carry server-enriched freshness and ownership fields, but installed-software inventory still has no server-backed ownership contract. `preflight_summary.installed_software.items[]` does not include a stable package identifier, so Device Detail currently resolves ownership by normalized software name against Software Library items and then checks whether the matched library item is already policy-managed.

Consequences:
- inventory ownership can miss alias cases such as `Firefox` vs `Mozilla Firefox`
- direct drill-through depends on UI-side joins and can only link to the policy page when compiled metadata cannot safely map back to a source `resource_id`
- non-Device Detail consumers of inventory data do not receive the same ownership treatment unless they reimplement the same name-based join

**Files**: `ui/src/components/library/PreflightReportViewer.tsx`; `ui/src/pages/DeviceDetailPage.tsx`

### Summary freshness metrics are coarse

`GET /api/v1/admin/updates/summary` now includes `stale_offer_count`, `stale_device_count`, and `aging_offer_count`, but there is still no configurable SLA window, no patch-age distribution beyond the fixed fresh/aging/stale buckets, and no reporting surface that treats those metrics as first-class compliance evidence.

**Files**: `server/src/baseliner_server/services/updates.py`; `server/src/baseliner_server/api/v1/admin/updates.py`

## Open Follow-Ups Already Tracked

Tracked next expansions already exist in `TODO.md`. Below is the compliance-oriented framing for the gaps documented in this spec:

| Gap | Tracked follow-up |
|-----|-------------------|
| Per-package / per-KB approval | concrete install-plan confirmation for packages/KBs |
| Offer staleness surfacing | clearer stale-vs-cleared-vs-partial offer reconciliation beyond the current Device Detail slice |
| Post-reboot verification | richer reboot orchestration and post-reboot verification |
| SLA / patch-age metrics | (not yet formally tracked; follows from compliance reporting work) |
| Fleet patch compliance rate | (not yet formally tracked; follows from compliance reporting work) |
| Inventory-integrated ownership model | inventory integration and explicit `managed by policy` application state |
| Policy-managed third-party software | update-to-policy suggestions for managed WinGet software |
| WUfB lifecycle modeling | deeper Intune correlation; deciding whether update rings become first-class policy objects |
| Feature and driver update coverage | feature update support; driver update support |

## Recommended Next Steps

The current model is credible enough to operate, but the next work should strengthen freshness, ownership, and lifecycle closure before expanding into broader Windows servicing scope.

### Immediate execution order

The next sequence should follow the shape of the implementation we actually have now, not the shape of the original zero-state plan:

1. **Harden the shipped Device Detail slice**
   - status: completed on `2026-03-27`
   - the update-offer table now has explicit overflow disclosure
   - unresolved winget offers now render `Resolving context` / `Context unavailable` instead of collapsing into `Ad hoc`

2. **Move ownership and freshness into the server contract**
   - status: completed on `2026-03-27`
   - `GET /api/v1/admin/updates/offers` now returns freshness and ownership fields
   - `GET /api/v1/admin/updates/summary` now returns stale-offer / stale-scan metrics
   - Device Detail consumes the server contract first and only falls back to local derivation when needed

3. **Extend the ownership model into inventory**
   - status: completed on `2026-03-27` for Device Detail
   - installed-software inventory now uses the same `Managed by policy` / `Library managed` / `Ad hoc` vocabulary
   - this is still name-based and device-local, but Device Detail now includes direct Library/Policy drill-through where safe

4. **Only then broaden the application workflow**
   - status: in progress on `2026-03-28`
   - `Phase 2a` first broadened the app-centric workflow into the admin maintenance `Updates` panel
   - route-alignment review then confirmed that `/ops/operations` is the actual live surface, so the same workflow now also exists in `OperationsPanel`
   - the next step is DB Check validation of the routed `/ops/operations` surface, followed by `Phase 2b` coverage/onboarding sharpening

5. **After that, return to lifecycle closure and broader scope**
   - package-specific approval, reboot verification, and broader WUfB coverage remain important, but they should build on a trustworthy ownership/freshness model rather than bypass it

This order is specific to the current ownership/freshness track. It does not invalidate the broader need for reboot closure and install specificity; it simply reflects the most coherent continuation of the work already in flight.

### Phase 1: Make ownership and freshness explicit

Goal:

- remove hidden operator reasoning about whether a patch signal is current and whether an application is governed by Baseliner

Current status:

- **Partially implemented**
- Completed slice:
  - Device Detail `Updates` now shows offer freshness and first-pass ownership labels by joining cached offers, effective policy `winget.package` resources, and Software Library metadata.
  - update APIs now carry freshness/ownership semantics and coarse stale metrics for non-UI consumers.
  - Device Detail `Inventory` now uses the same ownership vocabulary for installed-software rows.
  - Device Detail managed rows now drill into Software Library and, when possible, into the owning policy resource/page.
- Remaining phase work:
  - generalize freshness beyond one device surface into broader reporting/compliance treatment

Work:

- define a canonical application ownership model:
  - `unmanaged`
  - `ad hoc updates`
  - `library managed`
  - `managed by policy`
- add matching rules that connect:
  - installed-software inventory
  - detected update offers
  - Software Library items
  - effective policy resources / assignments
- surface offer age and stale-scan state in the UI
- add explicit `managed by policy` treatment on installed-software and update-offer rows
- add direct links from an app or offer to its owning Software Library item and policy assignment when ownership exists

Success criteria:

- operators can tell at a glance whether a given application is current enough to trust and whether it is under policy control

### Phase 2: Build an application-centric workflow

Goal:

- stop forcing operators to jump between separate inventory, update, and policy surfaces to understand one application

Current status:

- **Device-scoped slice live-validated; routed operations expansion live-validated**
- Device Detail `Updates` now includes an `Applications` table that joins:
  - installed-software inventory
  - cached winget update offers
  - ownership state
  - maintenance intent
- Live DB Check validation on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` confirmed:
  - a smaller device (`DESKTOP-B0L3E30`) reads cleanly with `63 apps`, `4 with updates`, and `4 managed`
  - a heavier device (`DESKTOP-FTVVO4A`) now shows the bounded application pattern as intended:
    - `Showing the first 12 of 209 applications`
    - `Show all 209`
- The row model and the default list-management pattern are now verified on live tenant data.
- The admin maintenance `Updates` surface now also includes an `Applications needing attention` table that groups loaded `winget` offers by application, ownership, freshness, and next step before dropping into raw offer rows.
- Route review found that the live page is `/ops/operations`, so `ui/src/components/admin/OperationsPanel.tsx` now carries the same grouped application workflow and raw-offer enrichment.
- Live DB Check validation on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` confirmed that the grouped workflow reads correctly with real data, but also showed that operators still needed a faster coverage read than row-by-row table scanning.
- `OperationsPanel` now includes a coverage summary alert and shorter ownership / next-step copy to reduce repeated reading on the routed surface.
- DB Check rollout and live validation passed for that sharpening slice on `2026-03-28` against tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
- DB Check rollout and live validation also passed for the stronger coverage-metrics slice on `2026-03-30` against tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
- Current live tenant read on `/ops/operations` shows:
  - `0%` policy managed (`0/7 apps`)
  - `100%` library backed (`7/7 apps`)
  - `0%` ad hoc exposure (`0/7 apps`)
- The next execution step is improving suggestion priority rules now that broader coverage metrics are in place on the routed operations surface.

Work:

- create an application-centric view that combines:
  - installed state
  - available updates
  - ownership state
  - rollout intent
- surface managed/unmanaged coverage so teams can see which important applications are only raw inventory versus actively governed
- make inventory context actionable in update flows instead of purely informational

Success criteria:

- an operator reviewing an application can answer:
  - is it installed?
  - does it need updates?
  - who owns it?
  - how is it supposed to be maintained?

### Planned Phase 2b Sharpening

Once the routed operations slice is live-validated, the next implementation slice is:

- target: `ui/src/components/admin/OperationsPanel.tsx` and related broader reporting surfaces
- shape:
  - clarify managed/unmanaged coverage so operators can tell what share of recurring software is already governed
  - add onboarding cues for recurring `Ad hoc` applications
  - decide whether the broader fleet surfaces need pagination or server-side windowing beyond disclosure-only overflow
  - extend the application-centric treatment into broader reporting surfaces where it materially improves operator decisions

The expansion-first slice exists now. The next value is in sharpening how operators interpret and convert that broader view.

Current `Phase 2b` status:

- routed coverage framing is implemented and live-validated
- onboarding suggestions for current `Ad hoc` applications are now implemented on `ui/src/components/admin/OperationsPanel.tsx` and live-validated on DB Check
- stronger coverage metrics are now implemented on `ui/src/components/admin/OperationsPanel.tsx` and live-validated on DB Check
- the next approved execution order is improving suggestion priority rules

### Phase 3: Close the install lifecycle

Goal:

- upgrade the patch workflow from broad-scope execution to auditable, closed-loop change control

Work:

- add concrete install-plan confirmation for specific package / KB selections
- add richer reboot orchestration beyond `defer` / `allow`
- add post-reboot verification so `reboot_pending` can resolve into a confirmed terminal state
- improve reconciliation so operators can distinguish:
  - cleared
  - stale
  - partial
  - blocked
  outcomes more directly

Success criteria:

- Baseliner can show not only that installs were attempted, but that they were concretely approved, applied, and verified to completion

### Phase 4: Turn recurring patch work into desired-state management

Goal:

- use repeated patch activity as a path into durable policy ownership

Work:

- recommend Software Library / policy onboarding when the same application is repeatedly patched ad hoc
- expose unmanaged recurring update targets as candidates for policy management
- add direct creation paths from update/inventory views into Software Library and policy flows

Success criteria:

- repeated manual patch work becomes visible as an opportunity to move software into governed desired state

### Phase 5: Expand platform scope only after the core loop is trustworthy

Goal:

- broaden coverage without weakening the operator trust model

Work:

- extend from quality/security patching into:
  - feature updates
  - driver updates
  - fuller WUfB lifecycle coverage
- decide whether Intune update rings remain an external reporting overlay or become first-class Baseliner policy objects

Success criteria:

- broader update coverage ships on top of a model that already has clear ownership, freshness, approval specificity, and reboot closure

## Primary Source Map

Canonical current-state sources used for this spec:

- `docs/status/update-management-v1.md`
- `server/src/baseliner_server/api/v1/admin/updates.py`
- `server/src/baseliner_server/schemas/updates.py`
- `server/src/baseliner_server/services/updates.py`
- `server/src/baseliner_server/services/remediation_automation.py`
- `server/src/baseliner_server/services/device_capabilities.py`
- `server/src/baseliner_server/services/integration_sync.py`
- `server/src/baseliner_server/api/v1/admin/software_library.py`
- `server/src/baseliner_server/core/policy_validation.py`
- `server/src/baseliner_server/services/policy_compiler.py`
- `agent/src/baseliner_agent/device_commands.py`
- `agent/src/baseliner_agent/resources/winget_package.py`
- `ui/src/components/admin/UpdatesPanel.tsx`
- `ui/src/components/admin/MaintenancePanel.tsx`
- `ui/src/pages/DeviceDetailPage.tsx`
- `TODO.md`
