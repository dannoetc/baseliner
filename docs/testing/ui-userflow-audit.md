# UI Userflow Audit

- Audit date: 2026-03-04 (UTC)
- Scope: `ui/`, `control-ui/`
- Goal: consistency and readiness for end-user testing

## Flow Results

| Flow | Expected | Observed | Status | Evidence |
| --- | --- | --- | --- | --- |
| Product shell + page routing (`dashboard`, `devices`, `policies`, `reports`, `incident-center`) | Stable route transitions and consistent shell framing | Visual regression flows passed without navigation regressions | Pass | `ui/e2e/*.visual.spec.ts` |
| Device inventory and detail navigation | Device list remains actionable and detail drill-down is stable | Device list visual and interactive checks passed | Pass | `ui/e2e/devices-list.visual.spec.ts` |
| Policy center tabs and modal flow | Policies/baseline/onboarding/assignments flow is coherent | Full policy center visual flow passed | Pass | `ui/e2e/policy-center.visual.spec.ts` |
| Incident center queue/command deck | Queue states and action surfaces remain consistent | Incident center visual flow passed | Pass | `ui/e2e/incident-center.visual.spec.ts` |
| Reports center filters and exports view | Report tabs and filtering are stable | Reports center visual flow passed | Pass | `ui/e2e/reports-center.visual.spec.ts` |
| Control plane shell + instance/node workflows | Consistent shell and detail interactions | Control-plane e2e and audit baseline passed | Pass | `control-ui/e2e/control-plane-ui.spec.ts`, `control-ui/e2e/ui-audit.spec.ts` |
| Login/auth guarded routing | Unauthorized users land in login and authenticated users proceed | Route/auth logic verified in app routing code; no e2e auth break observed | Pass | `ui/src/App.tsx`, `control-ui/src/control/ControlApp.tsx` |
| Icon-only action affordances (accessibility consistency) | Action icons have explicit labels and predictable tooltip intent | Missing labels corrected in dynamic groups, script library, remediation builder, policy targets | Pass | See `docs/testing/ui-guidelines-findings.md` resolved entries |

## Inconsistencies Found

No unresolved userflow inconsistencies remain after remediation.

## Residual Risk (Non-blocking)

- No blocking residual userflow risk identified from current automated and manual coverage.
