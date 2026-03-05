# Deprecations Ledger

This file tracks deprecations that impact user-facing behavior or public/internal interfaces.

## Entry format

- Date
- Owner
- Deprecated surface
- Reason
- Replacement
- Migration notes
- Removal target
- Code references

---

## 2026-03-05 - Dashboard triage divergence retired

- Date: 2026-03-05
- Owner: Platform UI
- Deprecated surface: Dashboard triage detail behavior based on dashboard-only triage model
- Reason: Dashboard triage state could diverge from Incident Center (different endpoint/model semantics), causing contradictory incident status and detail rendering.
- Replacement: Incident Center is the canonical triage surface; dashboard triage now deep-links into `/incident-center` with explicit query context.
- Migration notes:
  - Use `buildIncidentCenterHref(...)` for any new dashboard->incident links.
  - Parse route state via `parseIncidentCenterQueryState(...)` in Incident Center.
  - Avoid introducing new incident workflow actions outside Incident Center.
- Removal target: Remove legacy dashboard triage endpoint/model after all consumers are deleted and server compatibility window closes.
- Code references:
  - `ui/src/pages/DashboardPage.tsx`
  - `ui/src/pages/IncidentCenterPage.tsx`
  - `ui/src/pages/incidentCenterQueryState.ts`
  - `ui/src/lib/api.ts` (`getDashboardTriage`, `updateDashboardTriageIncident`)

