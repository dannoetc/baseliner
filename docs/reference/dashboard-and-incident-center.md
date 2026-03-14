# Dashboard and Incident Center

This page documents the main triage surfaces for tenant operators.

## Routes Covered

| Route | Purpose |
| --- | --- |
| `/dashboard` | First-look health, drift, failure, and operator pressure summary. |
| `/incident-center` | Active triage and action-queue workspace for remediation decisions. |

## Dashboard

Use Dashboard at shift start, after policy rollout, and before customer review. The page is designed to answer four questions quickly:

- Are devices reporting?
- Are failures or drift increasing?
- Which systems need operator attention first?
- Should you pivot to incidents, runs, or compliance?

### What to look at

- Device and compliance summary tiles.
- Failure and drift trend cards.
- Recent run activity and quick pivots into deeper diagnostics.
- Operational pulse visualizations for short-term changes in platform pressure.

### Dashboard dialogs

| Dialog | Purpose |
| --- | --- |
| `Operational Pulse` | Explains pulse trend bands and gives a focused view of triage pressure. |
| `Run Detail` | Opens a full run record without leaving Dashboard. |

![Dashboard overview](../assets/screenshots/workflow-dashboard-overview.png)

## Incident Center

Incident Center is the action-oriented follow-up surface once Dashboard shows something needs intervention.

### Primary operator jobs

- Review active incidents and grouped findings.
- Confirm evidence before triggering remediation.
- Move from investigation to a specific action with clear scope.
- Review queued actions awaiting approval or execution.

### Major sections

- Triage view for live incident review.
- Action Queue tab for pending and recently issued remediation actions.
- Evidence and context panels that link back to policies, devices, and integrations.

### Incident Center dialogs

| Dialog | Purpose |
| --- | --- |
| `Remediation Builder` | Builds or edits a remediation action sequence tied to the selected incident or policy resource. |

![Incident center triage](../assets/screenshots/workflow-incident-center-triage.png)

![Incident center action queue](../assets/screenshots/workflow-incident-center-action-queue.png)

## Recommended Operator Path

1. Start on Dashboard and identify the highest-signal drift or failure issue.
2. Move into Incident Center to confirm scope and evidence.
3. Use the remediation builder only after you understand target, blast radius, and expected rollback path.
4. Validate the outcome in Runs & Logs, then confirm posture movement in Compliance.
