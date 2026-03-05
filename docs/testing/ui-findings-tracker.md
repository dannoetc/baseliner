# UI Findings Tracker

- Audit date: 2026-03-04 (UTC)
- Scope: `ui/`, `control-ui/`
- Release bar: balanced (medium findings allowed with workaround + dated fix)

## Open Findings

No open UI findings.

## Resolved Findings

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
