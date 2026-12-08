# UI Guidance

This document defines the shared design language for:

- `ui/` (Baseliner product UI)
- `control-ui/` (Baseliner Ops control plane)

## Source Of Truth

- Theme tokens:
  - `ui/src/theme.ts`
  - `control-ui/src/theme.ts`
- Visual references (captured with Playwright):
  - `.artifacts/ui-audit/main-dashboard-mocked.png`
  - `.artifacts/ui-audit/main-policy-collapsed.png`
  - `.artifacts/ui-audit/main-policy-expanded.png`
  - `.artifacts/ui-audit/control-dashboard.png`
  - `.artifacts/ui-audit/control-instances.png`
  - `.artifacts/ui-audit/control-nodes.png`

## Core Language

1. Color and tone
- Default to neutral surfaces (`gray` scale) with olive as the primary accent.
- Reserve `orange` and `red` for warnings/critical states only.
- Avoid one-off tinted panels and decorative gradients unless they already exist in that page pattern.

2. Typography
- Use IBM Plex Sans and IBM Plex Mono from theme defaults.
- Keep hierarchy simple: clear page title, muted helper text, compact section labels.

3. Surface system
- Primary containers are `Paper`/`Card` with `withBorder`, `radius="md"`, subtle/no shadow.
- Use one visual rhythm: bordered cards on a quiet page background.
- Avoid introducing novel container treatments that do not appear elsewhere on the same page.

4. Layout and information flow
- Prefer two-pane workflow where relevant:
  - Left: list/composition/work area.
  - Right: details/inspector/actions.
- Keep helper or conceptual content collapsible and hidden by default.
- Put critical interaction controls near the work area, not at the bottom of long pages.

5. Components and spacing
- Reuse existing badge, tab, table, and button sizing from theme/component defaults.
- Keep spacing on an 8px rhythm (`xs/sm/md/lg`) and align section edges across cards.
- Maintain consistent row density across list pages (Instances, Nodes, Policy Builder).

## Tenant workspace reference

- Use Dashboard as the reference for visual hierarchy. Its contour accents, animated signals, and dark telemetry are reserved for posture summaries and diagnostic views.
- Use Devices as the reference for operational lists. Use the existing shell gutter, a quiet title panel with an olive edge, and one table surface with inset toolbars. Keep list controls visible in split view and put detail actions in the inspector. At narrow widths, the inspector uses the workspace and returns focus to the device link when closed.
- Use the semantic surface and border variables in `ui/src/styles/global.css` and the reusable containers in `ui/src/styles/workspaceChrome.module.css`. Standard cards, tables, dialogs, and drawers inherit the Mantine theme. Share a workspace container instead of recreating its tint or shadow per page.
- Use IBM Plex Sans for headings, labels, and controls. Use IBM Plex Mono for values such as device keys, IDs, and diagnostic readouts. Use olive for primary actions and positive status, orange for caution, and red for failures and destructive actions. Include readable labels with health and outcome colors.
- Audit the shell and sign-in, then triage and run history, configuration and library, and reporting and Ops. Capture the route at desktop and narrow widths. Include open details, selection, and loading, empty, and error states wherever they affect the workflow. Record the fixture or environment with the evidence.

## Interaction Patterns

1. Progressive disclosure
- Advanced explanation blocks should be optional (`Collapse`) with a concise summary visible by default.

2. Feedback and states
- Empty/loading/error states should use existing card tone and text style.
- Do not introduce standalone visual motifs (custom glows, neon borders, novelty shadows) for normal states.

3. Navigation consistency
- Sidebar weight, nav item size, and header controls should visually match existing Baseliner shell patterns.

## Do / Don’t

- Do: match neighboring cards before adding new visual treatment.
- Do: use calm emphasis (label + concise text + optional expand).
- Do: keep status signaling semantic and minimal.
- Don’t: add bright, isolated gradients or color systems that conflict with neutral + olive baseline.
- Don’t: create page-specific component scales when shared theme defaults already cover the need.

## PR Checklist (UI)

- Verified against both `ui` and `control-ui` theme tokens.
- Screenshots captured for changed states (collapsed + expanded where applicable).
- New panels use existing card, badge, button, and table language.
- Layout keeps work left, details right when task flow requires inspection.
