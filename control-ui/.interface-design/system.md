# Control Plane UI Design System

## Intent

**Who:** Senior operations/infrastructure administrators managing multi-tenant Baseliner deployments at scale. They oversee instances, nodes, databases, policies, and audit trails across customer environments. They need to monitor health, provision resources, troubleshoot incidents, and maintain compliance—often under time pressure.

**What:** Monitor cluster health, provision/deprovision instances and nodes, review audit logs, curate global policy libraries, manage user access, investigate incidents, and verify compliance posture. Critical paths: provision new tenant instances, troubleshoot failing nodes, trace audit events for security reviews.

**Feel:** High-information-density + calm + confident. Dense like a terminal or monitoring dashboard but organized with clear hierarchy. Muted, technical aesthetic that doesn't compete for attention—data is the focus. Operators need to feel in control, assured that the system state is transparent and actions are reversible/auditable.

## Domain Concepts

1. **Infrastructure oversight** — bird's-eye view of distributed compute/storage, real-time health, capacity planning  
2. **Multi-instance orchestration** — tenant isolation, per-instance configuration, provisioning workflows  
3. **Node lifecycle management** — agent enrollment, connectivity, version drift, decommissioning  
4. **Policy library curation** — canonical policy definitions, version control, inheritance patterns  
5. **Audit & compliance** — immutable event logs, query/filter/export, anomaly detection  
6. **Cluster operations** — database maintenance, backup/restore, migration coordination

## Color World

(Derived from server rooms, monitoring consoles, terminal interfaces, network operations centers)

- **Cool metallic grays** — server racks, brushed aluminum chassis, LED panel backgrounds  
- **Soft blues** — diagnostic screens, network activity indicators, cooling airflow  
- **Warm amber/orange** — warning states, console alert LEDs, critical status indicators  
- **Deep charcoal/blacks** — terminal backgrounds, low-light NOC environments  
- **Muted olive/greens** — healthy system states, logs scrolling in terminals, subdued success feedback

## Signature Element

**Side-by-side context panels with inline drill-down:** Unlike the primary app's full-page detail views, control plane uses a persistent left rail for navigation + main content area that can split into dual panes for simultaneous context (e.g., instance list + selected instance details side-by-side; node metrics + audit log side-by-side). This operator-centric pattern reduces modal interruptions and supports rapid context switching without losing navigation state.

## Rejected Defaults

1. **Generic sidebar navigation** → Persistent context rail with instance/tenant scope selector always visible  
2. **Modal-heavy actions** → Inline slide-in panels for forms, expandable review steps for destructive actions  
3. **Collapsed error states** → Rich recoverable feedback with retry, details expander, and error codes

## Visual Direction

### Depth Strategy
**Borders-only.** High-density operational tools benefit from crisp boundaries without the visual weight of shadows. Subtle border progression (standard, emphasis, focus) on a dark-tinted canvas creates structure without distraction.

### Surfaces
- Base canvas: `var(--mantine-color-dark-8)` (#1B241F)  
- Elevated content (cards/panels): `var(--mantine-color-dark-7)` (#2C342F) with border `rgba(255,255,255,0.12)`  
- Inputs/controls: `var(--mantine-color-dark-6)` (#465048) inset feel  
- Dropdown/modal overlays: `var(--mantine-color-dark-6)` with border `rgba(255,255,255,0.16)`

### Borders
- Standard separation: `rgba(255,255,255,0.12)` — table cells, card outlines, section dividers  
- Emphasis: `rgba(255,255,255,0.20)` — active nav items, selected rows, focused containers  
- Focus ring: `rgba(140,145,119,0.60)` — 2px olive accent for keyboard navigation visibility

### Typography
- **Headings:** IBM Plex Sans Bold (700), tight tracking (-0.01em) for section headers and page titles  
- **Body:** IBM Plex Sans Regular (400), comfortable line-height (1.5) for descriptions and help text  
- **Labels/metadata:** IBM Plex Sans Medium (500), slightly tighter line-height (1.4) for form labels, table headers, badges  
- **Data/code:** IBM Plex Mono Regular (400), tabular-nums for metrics, logs, timestamps, IDs

### Spacing
- Base unit: 4px (Mantine default)  
- Micro (icon gaps): 4px (xs)  
- Component internal (button padding, card padding): 12px (sm)  
- Section spacing (between card groups): 20px (md)  
- Major separation (page sections): 32px (lg)

### Colors
- **Foreground (text hierarchy):**
  - Primary: `rgba(255,255,255,0.92)`  
  - Secondary: `rgba(255,255,255,0.72)`  
  - Tertiary: `rgba(255,255,255,0.54)`  
  - Muted/disabled: `rgba(255,255,255,0.38)`  
- **Semantic:**
  - Success: `#8C9177` (olive.6) — healthy nodes, successful provisions  
  - Warning: `#DE843B` (orange.5) — capacity alerts, version drift  
  - Destructive: `#D94D40` (red.5) — failed nodes, critical errors, deprovision actions  
  - Info: `#8D988F` (dark.3) — informational badges, neutral states  
- **Brand accent:** `#8C9177` (olive.6) for primary actions, links, selection states

### Border Radius
- Small (inputs, badges): `var(--mantine-radius-sm)` (4px)  
- Medium (cards, buttons): `var(--mantine-radius-md)` (8px)  
- Large (modals, slide panels): `var(--mantine-radius-lg)` (12px)

## Component Patterns

### Navigation Rail
- Persistent left sidebar (252px expanded, 76px compact, 232px mobile drawer)  
- Icon + label for expanded state, icon-only with tooltip for compact  
- Active state: background `rgba(255,255,255,0.16)`, border `rgba(255,255,255,0.26)`  
- Instance/tenant context selector pinned at top of rail (if applicable) or in header

### Header Bar
- Global search (page-aware, triggers context-specific actions)  
- Quick action buttons (provision, publish) with icon + label  
- Environment badge (Production, Staging, etc.) with semantic color  
- User menu (operator name, sign out)

### Tables (CompactTable)
- Dense row height (36-40px) for high data density  
- Alternating row background for scannability: subtle `rgba(255,255,255,0.03)` on even rows  
- Hover: `rgba(255,255,255,0.06)`  
- Selected: `rgba(140,145,119,0.12)` with left accent border  
- Status indicators: color + icon (not color-only)  
- Bulk action bar appears above table when rows selected

### State Components
- **Loading:** Skeleton placeholders matching page layout (table rows, card grids), not centered spinner  
- **Error:** Title + user-facing message + retry button + optional details expander (stack trace for operators)  
- **Empty (first-use):** Centered icon, heading, description, primary CTA ("Create your first instance")  
- **Empty (filtered):** Inline message in table/grid, "No results matching [filter]. Clear or adjust filters."

### Slide-In Panels
- Replaces modals for forms and multi-step flows  
- Slides from right edge, max-width 480px (mobile: full-width)  
- Backdrop overlay `rgba(0,0,0,0.4)` with focus trap  
- Header with title + close button, scrollable body, sticky footer with actions

### Badges & Status
- Small radius, uppercase 10px IBM Plex Sans Medium  
- Color + icon for semantic states (not color-dependent)  
- Health badges: green checkmark, yellow caution triangle, red X

### Responsive Breakpoints
- Desktop: 1024px+ (expanded nav rail, full table layout, side-by-side panels)  
- Tablet: 768-1023px (compact nav rail or drawer, full tables)  
- Mobile: <768px (hamburger drawer nav, card-list replaces tables, stacked detail views)

## Accessibility Standards

- WCAG 2.2 AA minimum (4.5:1 contrast for body text, 3:1 for large text/UI components)  
- All icon-only buttons have aria-labels and accessible tooltips  
- Keyboard navigation: visible focus rings, logical tab order, skip links  
- Screen reader: live-region announcements for async state changes, labeled form inputs  
- Touch targets: 44×44px minimum on mobile

## Testing Strategy

- Unit tests for state components, navigation logic, filter/search behavior (Vitest + React Testing Library)  
- Visual regression via Playwright screenshots (desktop/tablet/mobile viewports, key pages)  
- Keyboard-only manual pass for all critical flows  
- Screen reader spot-check (NVDA/JAWS) for shell, tables, forms
