# Policy Builder UI Refresh

- Date: `2026-03-10 UTC`
- Scope: `Add item` modal sizing and picker layout in policy builder

## Change

- constrained the software-library picker modal to the viewport instead of letting the full dialog overrun shorter screens
- replaced the oversized intro treatment with a compact summary strip and staged-count badges
- moved scrolling into the create/catalog/staged panes so the modal shell stays stable while operators browse resources
- narrowed the staged rail so the picker reads like a working dialog instead of a pseudo-fullscreen workspace

## Verification

- `cd /opt/baseliner/ui && npm test -- --run src/components/softwareLibrary/SoftwareLibraryPicker.test.tsx src/pages/PolicyDetailPage.test.tsx`
- `cd /opt/baseliner/ui && npm run build`
