# Compliance UI Refresh

- Date: `2026-03-10 UTC`
- Scope: Compliance drilldown readability and policy-linkage navigation

## Change

- rebuilt the Compliance `Drilldown` modal as a readable control dossier instead of a wide dense table shell
- promoted policy linkage from static copy to actionable navigation into the selected baseline pack and mapped resource context
- added `resourceId` query-param support in Policy Detail so Compliance can deep-link into the correct mapped resource

## Verification

- `cd /opt/baseliner/ui && npm test -- --run src/pages/CompliancePage.test.tsx src/pages/PolicyDetailPage.test.tsx`
- `cd /opt/baseliner/ui && npm run build`

## DB Check Rollout

- UI image: `baseliner-ui:release-2b51dfb5-20260310013848`
- Deployment: `baseliner-dbcheck1771548489-ui`
- Public root: `https://dbcheck1771548489.baseliner.online/`
- Live bundle: `/assets/index-T1IGz6Lj.js`

## Live Verification

- `kubectl -n baseliner-dbcheck1771548489 get deployment baseliner-dbcheck1771548489-ui -o jsonpath='{.spec.template.spec.containers[0].image}'`
- `curl -fsSL https://dbcheck1771548489.baseliner.online/`
- `curl -fsSL https://dbcheck1771548489.baseliner.online/assets/CompliancePage-BGrF_O9_.js | grep -o "Device evidence\\|Policy linkage\\|Open in policy\\|Open baseline pack" | sort -u`
- `curl -fsSL https://dbcheck1771548489.baseliner.online/assets/PolicyDetailPage-D9YrZ5gd.js | grep -o "resourceId\\|Add item to policy" | sort -u`
