# UI Guidelines Findings

- Audit date: 2026-03-04 (UTC)
- Scope: `ui/`, `control-ui/`
- Web Interface Guidelines source: `https://raw.githubusercontent.com/vercel-labs/web-interface-guidelines/main/command.md` (fetched during audit run)

## Open Findings

No open high/medium guideline violations remain after remediation.

## Resolved During Audit

- `ui/src/pages/DevicesPage.module.css:31` replaced `transition: all` with explicit transitioned properties.
- `control-ui/playwright.audit.config.ts:14` removed Windows-only `set ... &&` command.
- `control-ui/playwright.audit.config.ts:15` added explicit `webServer.env` for `VITE_CONTROL_API_ENABLED`.
- `ui/src/pages/ScriptLibraryPage.tsx:262` added `aria-label` to pin/unpin icon action.
- `ui/src/pages/ScriptLibraryPage.tsx:350` added `aria-label` to edit draft icon action.
- `ui/src/pages/ScriptLibraryPage.tsx:355` added `aria-label` to versions icon action.
- `ui/src/pages/ScriptLibraryPage.tsx:361` added `aria-label` to upstream rebase icon action.
- `ui/src/pages/ScriptLibraryPage.tsx:381` added `aria-label` to copy script ID icon action.
- `ui/src/pages/ScriptLibraryPage.tsx:385` added `aria-label` to copy script SHA icon action.
- `ui/src/components/dynamicGroups/DynamicGroupList.tsx:216` added `aria-label` to membership view icon action.
- `ui/src/components/dynamicGroups/DynamicGroupList.tsx:227` added `aria-label` to recompute icon action.
- `ui/src/components/dynamicGroups/DynamicGroupList.tsx:239` added `aria-label` to edit icon action.
- `ui/src/components/dynamicGroups/DynamicGroupList.tsx:250` added `aria-label` to delete icon action.
- `ui/src/components/dynamicGroups/DynamicGroupList.tsx:319` added `aria-label` to Entra membership icon action.
- `ui/src/components/dynamicGroups/DynamicGroupMembershipTable.tsx:96` added `aria-label` to membership explanation icon action.
- `ui/src/components/dynamicGroups/RuleBuilder.tsx:343` added `aria-label` to remove condition icon action.
- `ui/src/components/remediation/RemediationActionBuilderModal.tsx:273` added `aria-label` to remove payload row icon action.
- `ui/src/components/remediation/RemediationActionBuilderModal.tsx:473` added `aria-label` to move action up icon action.
- `ui/src/components/remediation/RemediationActionBuilderModal.tsx:484` added `aria-label` to move action down icon action.
- `ui/src/components/remediation/RemediationActionBuilderModal.tsx:495` added `aria-label` to remove action icon action.
- `ui/src/pages/PolicyDetailPage.tsx:3039` added `aria-label` to remove target icon action.

## Validation Commands Executed

- `ui`: `npm run build`, `npm test -- --run`, `npm run test:e2e`
- `control-ui`: `npm run build`, `npm test -- --run`, `npm run test:e2e`, `npx playwright test -c playwright.audit.config.ts`

## Additional Improvements Implemented

- Route-level lazy loading and nav-intent prefetch added to `ui` and `control-ui` to reduce initial payload and improve responsiveness.
- Shared motion/easing tokens and reduced-motion-safe page/nav animations added in both global style sheets.
- Shell width and breakpoint harmonization applied between product UI and control plane.
