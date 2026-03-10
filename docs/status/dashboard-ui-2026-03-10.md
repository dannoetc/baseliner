# Dashboard UI Refresh

- Date: `2026-03-10 UTC`
- Scope: dashboard triage density, operational pulse visualization, and shared pill styling

## Change

- added Melissa's UX preference log in `.interface-design/melissa-notes.md`
- updated shared badge styling so pills are softer, tighter, and use a truer critical red
- reduced repeated Incident Center CTAs in the dashboard triage surface
- replaced the dashboard `Operational Pulse` mini-card grid with a graph-first summary surface
- added a shared pulse trend chart to the richer pulse drilldown modal

## Verification

- `cd /opt/baseliner/ui && npm test -- --run src/pages/DashboardPage.test.tsx src/components/dashboard/OperationalPulseModal.test.tsx`
- `cd /opt/baseliner/ui && npm run build`
