# Dashboard UI Refresh

- Date: `2026-03-10 UTC`
- Scope: dashboard triage density, operational pulse visualization, and shared pill styling

## Change

- added Melissa's UX preference log in `.interface-design/melissa-notes.md`
- updated shared badge styling so pills are softer, tighter, and use a truer critical red
- tightened dashboard utility button spacing so secondary actions match the new pill density
- balanced utility-button vertical inset so top and bottom spacing read evenly
- reduced repeated Incident Center CTAs in the dashboard triage surface
- replaced the dashboard `Operational Pulse` mini-card grid with a graph-first summary surface
- added a shared pulse trend chart to the richer pulse drilldown modal

## Verification

- `cd /opt/baseliner/ui && npm test -- --run src/pages/DashboardPage.test.tsx src/components/dashboard/OperationalPulseModal.test.tsx`
- `cd /opt/baseliner/ui && npm run build`

## DB Check Rollout

- UI image: `baseliner-ui:release-ee496d1b-20260310033741`
- Deployment: `baseliner-dbcheck1771548489-ui`
- Public root: `https://dbcheck1771548489.baseliner.online/`
- Live bundle: `/assets/index-BeOeB4xR.js`

## Live Verification

- `kubectl -n baseliner-dbcheck1771548489 get deployment baseliner-dbcheck1771548489-ui -o jsonpath='{.spec.template.spec.containers[0].image}'`
- `curl -fsSL https://dbcheck1771548489.baseliner.online/`
- `curl -fsSL https://dbcheck1771548489.baseliner.online/assets/DashboardPage-D6Bf08JM.js | grep -o "Open incident center\\|Pulse pattern\\|Review\\|Operational Pulse" | sort -u`
- `curl -fsSL https://dbcheck1771548489.baseliner.online/assets/DashboardPage-D6Bf08JM.js | grep -q "Open in Incident Center"`

## DB Check Refresh

- Date: `2026-03-10 04:16 UTC`
- UI image: `baseliner-ui:release-4cc24e54-20260310041428`
- Public root: `/assets/index-zJwc1otx.js`
- Dashboard bundle: `/assets/DashboardPage-QWH1Vr9Z.js`
- Refresh scope:
  - tighter utility button sizing for `Open pulse console`, `Open incident center`, and `View all`
  - dashboard still serves the graph-first `Operational Pulse` summary
