# UI Requirements Matrix (Hard Audit)

- Audit date: 2026-03-04 (UTC)
- Scope: `ui/` and `control-ui/`
- Source docs:
  - `docs/ui-guidance.md`
  - `docs/product/customer-lifecycle.md`
  - `docs/product/terminology.md`
  - `control-ui/README.md`

## Matrix

| Requirement | Source | Verification Method | Status | Evidence |
| --- | --- | --- | --- | --- |
| Neutral + olive visual baseline, warning/error reserved for semantic states | `docs/ui-guidance.md` | Token and theme audit | Pass | `ui/src/theme.ts`, `control-ui/src/theme.ts` |
| Typography consistency (IBM Plex Sans/Mono) | `docs/ui-guidance.md` | Theme token review | Pass | `ui/src/theme.ts`, `control-ui/src/theme.ts` |
| Surface system consistency (`Card`/`Paper` with border rhythm) | `docs/ui-guidance.md`, `control-ui/README.md` | Visual snapshot review + component theme review | Pass | `.artifacts/ui-audit/*.png`, theme files |
| Navigation shell consistency across product and control plane | `docs/ui-guidance.md` | E2E visual regression | Pass | `ui/e2e/*.visual.spec.ts`, `control-ui/e2e/ui-audit.spec.ts` |
| Progressive disclosure for advanced content | `docs/ui-guidance.md` | Flow/page inspection | Pass | `ui/src/pages/PolicyCenterPage.tsx`, `ui/src/components/dynamicGroups/*` |
| Lifecycle flow support for policy-first onboarding model | `docs/product/customer-lifecycle.md` | Route and page map review | Pass | `ui/src/App.tsx` routes for policies/reports/incidents/devices |
| Canonical terminology (policy, onboarding plan, audit-first language) | `docs/product/terminology.md` | Copy spot-check in core flows | Pass | Policy and reports surfaces in latest visual audit captures |
| Icon-only controls include explicit `aria-label` | `control-ui/README.md` accessibility section + WIG accessibility rules | Static code scan and targeted fixes | Pass | Updated files in `ui/src/pages/ScriptLibraryPage.tsx`, `ui/src/components/dynamicGroups/*`, `ui/src/components/remediation/*`, `ui/src/pages/PolicyDetailPage.tsx` |
| Core workflows remain stable under latest main | plan objective | Build + unit + e2e for both apps | Pass | `npm run build`, `npm test -- --run`, `npm run test:e2e` (both apps) |
| Cross-platform audit runner behavior | plan objective | Playwright audit config execution on Linux | Pass | `npx playwright test -c control-ui/playwright.audit.config.ts` |

## Notes

- No lifecycle or route-level regressions were found in automated flows.
- A balanced release bar allows medium findings if workarounds and dated follow-ups are documented in `ui-findings-tracker.md`.
