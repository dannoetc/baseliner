# Control Plane UI

The Baseliner Control Plane UI provides operations/infrastructure administrators with tools to manage multi-tenant deployments, monitor health, provision resources, and maintain compliance.

The production image builds the Vite assets in a Node stage and serves only the
compiled files with nginx on port 5174. Test tooling and `node_modules` are not
present in the serving image. Local development continues to use `npm run dev`.

## Design Philosophy

**High-information-density + calm + confident.** The control plane is designed for operators who need to see a lot of data quickly, make informed decisions under pressure, and trust that the system state is transparent. The visual language prioritizes clarity over decoration: borders-only depth strategy, consistent spacing, muted technical aesthetic, and operator-centric workflows.

See [.interface-design/system.md](.interface-design/system.md) for the complete design system specification.

## Key Patterns

### Navigation Context
- Persistent left rail (252px expanded, 76px compact, 232px mobile drawer)
- Icon + label for readability, tooltip for compact mode
- Keyboard accessible with visible focus rings
- responsive across desktop/tablet/mobile

### State Handling
Use the improved state components from `src/control/components/States.tsx`:

```tsx
import { ErrorState, LoadingState, EmptyState, TableSkeleton } from '../components/States'

// Loading with skeleton
{isLoading ? <TableSkeleton rows={5} columns={4} /> : <YourTable />}

// Error with retry
{isError ? (
  <ErrorState
    title="Failed to load instances"
    message="Unable to connect to the server."
    errorCode="CONN_REFUSED"
    details={error.stack}
    onRetry={() => refetch()}
  />
) : null}

// Empty states
{isEmpty ? (
  <EmptyState
    title="No instances yet"
    message="Create your first instance to get started."
    action={<Button onClick={openCreatePanel}>Create Instance</Button>}
  />
) : null}
```

### Slide-In Panels
Replace modals for forms and multi-step flows to reduce interruption:

```tsx
import { SlidePanel } from '../components/SlidePanel'

<SlidePanel
  opened={opened}
  onClose={close}
  title="Create New Instance"
  description="Provision a new tenant instance in your selected region."
  footer={
    <Group justify="flex-end">
      <Button variant="default" onClick={close}>Cancel</Button>
      <Button onClick={handleCreate}>Create Instance</Button>
    </Group>
  }
>
  <YourFormContent />
</SlidePanel>
```

### Instance/Tenant Context
Show operators which scope they're working in:

```tsx
import { InstanceContextSelector } from '../components/ContextSelectors'

<InstanceContextSelector
  instances={mockInstances}
  onSelect={(instance) => console.log('Selected:', instance)}
/>
```

### URL State Persistence
Keep filter/search/pagination state in URL for shareability:

```tsx
import { useSearchParams } from 'react-router-dom'

const [searchParams, setSearchParams] = useSearchParams()
const search = searchParams.get('search') || ''
const status = searchParams.get('status') || 'all'

// Update URL when filters change
const handleSearchChange = (value: string) => {
  setSearchParams(prev => {
    if (value) {
      prev.set('search', value)
    } else {
      prev.delete('search')
    }
    return prev
  })
}
```

## Component Architecture

```
src/control/
├── components/
│   ├── States.tsx              # LoadingState, ErrorState, EmptyState, skeletons
│   ├── SlidePanel.tsx          # Slide-in panel primitive
│   ├── ContextSelectors.tsx    # Instance/tenant context pickers
│   ├── ControlHeader.tsx       # Global header with actions & user menu
│   ├── CompactTable.tsx        # Dense table for high data density
│   ├── PageHeader.tsx          # Page title + breadcrumb pattern
│   └── ...
├── layout/
│   └── ControlShell.tsx        # App shell with nav rail & header
├── pages/
│   ├── DashboardPage.tsx       # Fleet overview
│   ├── InstancesPage.tsx       # Instance list & provisioning
│   ├── InstanceDetailPage.tsx  # Instance drill-down
│   ├── NodesPage.tsx           # Node enrollment & health
│   └── ...
└── lib/
    └── api.ts                  # Control plane API client
```

## Design Token Usage

Always use theme tokens for consistency:

### Colors
```tsx
// Text hierarchy
c="rgba(255,255,255,0.92)"  // Primary text
c="rgba(255,255,255,0.72)"  // Secondary text
c="rgba(255,255,255,0.54)"  // Tertiary/metadata
c="rgba(255,255,255,0.38)"  // Muted/disabled

// Surfaces
backgroundColor: 'var(--mantine-color-dark-8)'  // Base canvas
backgroundColor: 'var(--mantine-color-dark-7)'  // Elevated cards/panels
backgroundColor: 'var(--mantine-color-dark-6)'  // Inputs/controls

// Borders
border: '1px solid rgba(255,255,255,0.12)'  // Standard separation
border: '1px solid rgba(255,255,255,0.20)'  // Emphasis
outline: '2px solid rgba(140,145,119,0.60)'  // Focus ring

// Semantic
color="olive"    // Success/healthy
color="orange"   // Warning/caution
color="red"      // Destructive/error
```

### Spacing
```tsx
gap="xs"   // 4px - micro spacing
gap="sm"   // 12px - component internal
gap="md"   // 20px - section spacing
gap="lg"   // 32px - major separation
```

### Radius
```tsx
radius="sm"  // 4px - inputs, badges
radius="md"  // 8px - cards, buttons
radius="lg"  // 12px - modals, panels
```

## Accessibility Guidelines

- **All icon-only buttons must have `aria-label`**
- **Use `aria-current="page"` on active nav items**
- **Add visible focus rings**: `outline: '2px solid rgba(140,145,119,0.60)'`
- **Status indicators must use color + icon** (not color-only)
- **Form inputs must have explicit labels** (not placeholder-only)
- **Touch targets must be ≥44×44px** on mobile

## Responsive Breakpoints

- **Desktop (1024px+)**: Expanded nav rail, full table layout, side-by-side panels
- **Tablet (768-1023px)**: Compact nav rail or drawer, full tables
- **Mobile (<768px)**: Hamburger drawer nav, card-list replaces tables, stacked views

Test responsive behavior:
```bash
# In DevTools, test at these viewport widths
- 1440px (desktop)
- 768px (tablet)
- 375px (mobile)
```

## Development

```bash
# Install dependencies
npm install

# Start dev server
npm run dev

# Run type checking
npm run typecheck

# Run tests
npm test

# Build for production
npm run build
```

## Testing Strategy

### Unit Tests (Vitest + React Testing Library)
- State components with various prop combinations
- Navigation logic and route transitions
- Filter/search interaction and URL persistence
- Context selector behavior

### Visual Regression (Playwright)
- Shell layout at desktop/tablet/mobile viewports
- Key page screenshots (dashboard, instances, nodes)
- Snapshot diffs on every PR

### Manual Checks
- Keyboard-only navigation through shell, tables, forms
- Screen reader spot-check (NVDA/JAWS) for critical flows
- Touch interaction on real iOS/Android devices

## Common Patterns

### Query State Management
```tsx
const { data, isLoading, isError, error, refetch } = useQuery({
  queryKey: ['instances'],
  queryFn: fetchInstances,
})

if (isLoading) return <TableSkeleton rows={5} columns={4} />
if (isError) return (
  <ErrorState
    message="Failed to load instances."
    details={error.message}
    onRetry={refetch}
  />
)
if (!data?.length) return (
  <EmptyState message="No instances found." />
)

return <InstanceTable data={data} />
```

### Bulk Actions
```tsx
const [selectedIds, setSelectedIds] = useState<string[]>([])

{selectedIds.length > 0 ? (
  <Group mb="md">
    <Text size="sm">{selectedIds.length} selected</Text>
    <Button size="xs" onClick={handleBulkDelete}>Delete</Button>
  </Group>
) : null}
```

### Live Region Announcements
```tsx
import { Notification } from '@mantine/core'

// After async action completes
<Notification
  role="status"
  aria-live="polite"
  title="Instance created"
  message="prod-instance-01 is now provisioning."
/>
```

## Architecture Decisions

- **Mock-first API**: Control API client has mock fallback for local dev ([lib/api.ts](src/control/lib/api.ts))
- **Borders-only depth**: No shadows; structure via subtle border progression
- **Slide-in over modal**: Less interruption for multi-step flows
- **URL state for filters**: Shareability and browser back/forward support
- **Skeleton over spinner**: Matches page layout, reduces perceived latency

## Future Enhancements

- [ ] Global search with page-aware actions (instances, nodes, policies)
- [ ] Keyboard shortcuts overlay (accessible via `?` key)
- [ ] Welcome/onboarding flow for first-use operators
- [ ] Bulk action progress indicators
- [ ] Audit export with custom date ranges
- [ ] Policy library version diff view
- [ ] Node topology visualization

## Contributing

1. Follow the design system in `.interface-design/system.md`
2. Use design tokens (no hard-coded colors/sizes)
3. Add tests for new components and flows
4. Ensure keyboard accessibility and ARIA labels
5. Test responsive behavior at all breakpoints
6. Run formatters before committing:
   ```bash
   npm run format
   ```

## Support

For questions about control plane UI patterns or design system usage, see:
- [Design System](.interface-design/system.md)
- [Main README](../README.md)
- [Architecture Docs](../docs/architecture/)
