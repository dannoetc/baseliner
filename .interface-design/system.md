# Baseliner Control UI Design System

Primary operator UX preference log: `.interface-design/melissa-notes.md`

## Direction and Feel
- Neutral, operational, high-signal interface for control-plane workflows.
- Retain Baseliner identity: existing olive/gray/orange/red palette, existing nav model, existing IBM Plex typography.
- Emphasize consistency over novelty: repeatable page rhythm, predictable hierarchy, compact but readable data density.
- Visual tone: calm structure, restrained emphasis, semantic color only for status/alerts/actions.

## Depth Strategy
- Primary strategy: `borders + subtle surface shifts` (no decorative or heavy shadows).
- Page canvas: quiet gray field with low-contrast atmospheric tint.
- Cards/Panels: white/near-white surfaces, consistent `1px` gray border, `md` radius.
- Insets/details: use slightly darker neutral surface (`gray.1`) inside cards for grouped metadata.
- Sticky table headers: frosted neutral overlay for scroll context, not high-contrast chrome.

## Spacing System
- Base unit: `8px`.
- Core rhythm:
  - `xs` (4-8px): micro spacing (labels/icons/row metadata).
  - `sm` (8-12px): control groups, table cell breathing room.
  - `md` (16px): card padding, section spacing.
  - `lg` (24px): major page section separation.
- Keep vertical rhythm uniform across all pages: header -> summary chips -> filters/workspace -> detail panes.

## Key Component Patterns

### Shell and Navigation
- Fixed left nav with durable dark treatment and subtle active rail.
- Keep nav item hit area and icon/text alignment consistent.
- Main content is centered in a bounded workspace with stable horizontal padding.
- Navbar copy stays utilitarian only: no marketing labels/taglines (for example, no extra "Ops" or lifecycle slogans in nav chrome).

### Page Header
- Standardized `Control Plane` eyebrow + strong title + concise muted subtitle.
- Right-side action group aligned at header baseline.

### Summary Chips
- Uniform stat cards across pages (same border, typography, spacing).
- Uppercase micro labels + bold numeric emphasis.

### Data Tables
- Shared compact table treatment:
  - sticky, tinted header
  - low-contrast row separators
  - consistent row density
  - selected row highlight via `olive.0` tint for all interactive list panes
- Use two-pane workflows for dense operational pages:
  - left: list/work area
  - right: selected item details/actions
- Interactive list rows on control-plane pages (Dashboard/Instances/Databases/Nodes) must use one consistent treatment:
  - row status badges: `variant="light"`
  - semantic colors only (`olive`, `orange`, `red`, `gray`)
  - avoid mixed filled/dark badge styles inside comparable list tables

### Device Detail Pattern
- Device Detail should keep overview high-signal and intervention-light:
  - overview carries compact status cards and posture summaries only
  - device-specific operational controls that require repeated operator input belong in their own tab, not the hero rail
- For endpoint patching:
  - overview uses a compact patch posture tile plus one supporting rail card
  - dedicated `Updates` tab owns scan/install controls, source/class filters, reboot policy, offer inventory, and recent patch activity
- Use a "lane" treatment for high-focus operational tabs:
  - one larger control surface on the left
  - a narrower right rail for posture snapshot, recent activity, and operator hints
- Distinctive accent for patch surfaces:
  - warm maintenance palette (parchment/amber/olive) rather than default neutral cards
  - still restrained: subtle radial washes, no heavy shadows, no saturated marketing gradients

### Status and Badges
- Status palette mapping:
  - healthy/synced/supported/stable -> olive
  - warning/pending/community/beta -> orange
  - critical/failed/offline -> red
  - frozen/unknown/secondary -> gray
- Avoid blue/violet drift for status unless functionally required by product semantics.
- Badge geometry should read as a pill:
  - fully rounded corners
  - compact horizontal padding
  - low-chrome, high-legibility label treatment
- Critical pills must stay visibly red, not orange-shifted.
- Repeated route CTAs in a single card should collapse to one primary action plus quieter contextual links.

### States (Loading/Empty/Error)
- State containers use same surface language as normal cards.
- Dashed/inset neutral boundaries for empty/loading.
- Error state uses red-border neutral surface; keep text compact and actionable.

### Controls
- Default controls use consistent `sm` sizing and `md` radius.
- Segmented controls use neutral track + bordered active segment.
- Actions hierarchy:
  - primary: one clear button per area
  - secondary: light/default variants
  - destructive: red light/filled only when needed

---

## BaselinerOps Marketing Site (baselinerops-site)

### Direction and Feel
- Audience-first marketing for MSP operators, not product-admin workflows.
- Dark, editorial tone with restrained olive highlights and operational language.
- Signature motif: subtle contour/baseline line atmosphere to imply drift-to-closure.

### Depth Strategy
- Primary strategy: layered surfaces + low-contrast borders.
- Avoid heavy card shadows; preserve dark-surface hierarchy via tint shifts and border opacity.
- Elevated hero uses one premium soft shadow for entry emphasis only.

### Spacing System
- Base unit: `8px`.
- Large section rhythm for storytelling:
  - `16px` local control spacing
  - `24px` card/group spacing
  - `48px+` section gaps between narrative blocks

### Key Component Patterns
- Sticky rounded top nav with compact action links and one dominant CTA path.
- Asymmetric hero with value copy left and operational signal rail right.
- Outcome metrics in high-contrast numeric cards (single accent family, no multicolor noise).
- Documentation callout band as a dedicated conversion midpoint.
- In-page lead form with:
  - required-field validation
  - first-error focus handoff
  - explicit success/error/unconfigured states
  - accessible live status messaging

### Brand and Typography Rules
- Preserve Baseliner mark and wordmark artwork; use explicit light wordmark asset on dark surfaces.
- Avoid generic default UI typography; use distinctive display type for headlines and readable body family for long-form marketing copy.
