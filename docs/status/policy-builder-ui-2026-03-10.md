# Policy Builder UI Refresh

- Date: `2026-03-10 UTC`
- Scope: `Add item` modal sizing and picker layout in policy builder

## Change

- constrained the software-library picker modal to the viewport instead of letting the full dialog overrun shorter screens
- replaced the oversized intro treatment with a compact summary strip and staged-count badges
- moved scrolling into the create/catalog/staged panes so the modal shell stays stable while operators browse resources
- narrowed the staged rail so the picker reads like a working dialog instead of a pseudo-fullscreen workspace
- fixed resource-selection routing so a stale `resourceId` query param no longer fights a new manual selection and lock up the editor

## Verification

- `cd /opt/baseliner/ui && npm test -- --run src/components/softwareLibrary/SoftwareLibraryPicker.test.tsx src/pages/PolicyDetailPage.test.tsx`
- `cd /opt/baseliner/ui && npm run build`

## DB Check Rollout

- Date: `2026-03-10 01:17 UTC`
- Tenant: `inst-783131dc` (`baseliner-dbcheck1771548489`)
- UI image:
  - `baseliner-ui:release-e3afc83f-20260310011531`
- Deployment:
  - `baseliner-dbcheck1771548489-ui`
- Included UI scope:
  - compact policy-builder `Add item` modal
  - normalized Device Detail `Patch posture` surface
  - merged `Recent activity` + queue posture card
- Live verification:
  - deployment updated to `baseliner-ui:release-e3afc83f-20260310011531`
  - public root serves `/assets/index-DQtbqCzE.js`
  - Device Detail route chunk serves:
    - `Command flow and live queue posture for this endpoint`
    - `Recent activity`
    - `Patch posture`
    - `Open Updates`
  - Policy Detail route chunk serves:
    - `Add item to policy`
    - `Resource library`
    - `Stage resources in batches, adjust per-item mode, then commit once`

## DB Check Refresh

- Date: `2026-03-10 04:16 UTC`
- UI image: `baseliner-ui:release-4cc24e54-20260310041428`
- Public root serves: `/assets/index-zJwc1otx.js`
- Policy Detail bundle serves: `/assets/PolicyDetailPage-LULxlSXL.js`
- Refresh scope:
  - fixed stale `resourceId` query-param selection loops when switching between policy resources
  - retained compact `Add item` modal layout and policy builder recovery actions
