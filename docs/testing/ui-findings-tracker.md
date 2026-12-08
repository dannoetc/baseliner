# UI Findings Tracker

## Tenant consistency review, 2026-12-08

Local Playwright captures at 1440 and 390 pixels cover sign-in, Dashboard, Devices and its inspector, Incident Center and incident records, Runs & Logs, Policies and its builder, Library, Compliance, Reports, and tenant Ops. The capture sets and route indexes are under `.artifacts/ui-audit/consistency-before/` and `.artifacts/ui-audit/consistency-after/`. The fixture capture indexes are evidence of layout coverage. Focused tests exercise Devices inspection, selection, and keyboard focus with representative data.

| Priority | Screen and state | Finding | Expected pattern and change |
| --- | --- | --- | --- |
| High | Devices list with missing evaluation | Rows could show a green 100% gauge without a score. | Use inventory health and run signals. Keep compliance evidence in the inspector. See `BUG-20261208-002`. |
| High | Devices, inspector open | The overlay blurred and disabled the list and hid filters. | Keep the desktop list interactive. On narrow screens, use the whole workspace for details and restore the originating link and list selection on close. |
| Medium | Incident Center, Runs & Logs, Reports, and Compliance | Similar panel roles used different surface and border formulas. | Use the shared title and panel surfaces. Let analytics retain the layout needed for charts and evidence. |
| Medium | Policies, default tab, and Library | Header treatments differed. Policy guidance competed with the work area. | Use the shared title treatment and put the policy workflow guide behind a disclosure. |
| Medium | Ops management views, narrow viewport | Fixed control widths and wide data tables could push content outside the page. | Let controls fit the workspace and give wide tables a local scroll region. |
| Medium | Sign-in and shared UI | The SSO button named a specific identity provider and secondary text could be hard to read. | Use a provider-neutral sign-in label, shared surfaces, and the light-theme secondary text token. |

Dashboard retains its broad posture panel and dark telemetry. Enrollment, key management, and tenant tables retain the columns operators need and scroll inside their panels on narrow screens. The mock captures do not verify signed-in dev traffic or provider integrations.

The final sweep captured all 56 route and width combinations without page exceptions or document-level horizontal overflow. The production build, bundle-size check, and four focused Playwright tests passed. The existing double-encoded command-output unit test remains tracked in `BUG-20261204-003`. Dev still serves its prior UI image pending release.

## Prior review, 2026-03-04

- Audit date: 2026-03-04 (UTC)
- Scope: `ui/`, `control-ui/`
- Release bar: balanced (medium findings allowed with workaround + dated fix)

### Open Findings

No open UI findings.

### Resolved Findings

### UIF-20260304-002

- Severity: `S3`
- Status: `resolved`
- Area: accessibility consistency
- Summary:
  - Icon-only `ActionIcon` controls missing explicit `aria-label` in core workflows.
- Resolution:
  - Added explicit labels across script library, dynamic groups, remediation builder, and policy target controls.
- Verification:
  - Build, unit tests, and e2e suites passed after patch.

### UIF-20260304-003

- Severity: `S3`
- Status: `resolved`
- Area: UI motion consistency
- Summary:
  - `transition: all` present in `DevicesPage.module.css`, violating narrow-transition best practice.
- Resolution:
  - Replaced with explicit property transition list.
- Verification:
  - `ui` build/tests/e2e pass.

### UIF-20260304-004

- Severity: `S3`
- Status: `resolved`
- Area: test reliability / cross-platform consistency
- Summary:
  - Control UI audit Playwright config used Windows-only env syntax in `webServer.command`.
- Resolution:
  - Switched to cross-platform command plus `webServer.env` injection.
- Verification:
  - `npx playwright test -c playwright.audit.config.ts` passed on Linux.

### UIF-20260304-001

- Severity: `S3`
- Status: `resolved`
- Area: frontend bundle performance
- Summary:
  - Large initial chunks in both UI apps increased first-load risk.
- Resolution:
  - Implemented route-level lazy loading for product and control-plane pages.
  - Added route-intent prefetch on sidebar focus/hover.
  - Added manual chunk strategy in both Vite configs.
  - Added CI bundle budgets (`scripts/check-frontend-bundle-size.mjs`) and wired enforcement into `.github/workflows/ci.yml`.
- Verification:
  - `ui` entry chunk reduced to ~55.4 KiB; largest chunk ~378.8 KiB.
  - `control-ui` entry chunk reduced to ~44.9 KiB; largest chunk ~322.7 KiB.
  - `node ../scripts/check-frontend-bundle-size.mjs ...` passes for both apps.
