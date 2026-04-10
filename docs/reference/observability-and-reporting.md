# Observability and Reporting

This page covers the evidence, log, compliance, and reporting surfaces used after rollout or during incident response.

## Routes Covered

| Route | Purpose |
| --- | --- |
| `/logs` | Combined runs, log events, and audit views. |
| `/runs` | Redirects to the runs tab inside `/logs`. |
| `/compliance` | Control-level posture and exception workflow. |
| `/reports` | Operations reports, compliance posture summaries, and export artifacts. |

## Runs and Logs

`Runs & Logs` is the verification layer after any rollout, remediation, or incident action.

### Main tabs

| Tab | Purpose |
| --- | --- |
| `Runs` | Review run status, kind, time range, and per-device outcomes. |
| `All logs` | Search raw execution and platform log events. |
| `Audit` | Review actor, action, and target trail for administrative events. |

### Runs and logs dialogs

| Dialog | Purpose |
| --- | --- |
| `Run Detail` | Full run record including items, logs, and evidence. |
| `Command Execution` | Detailed command progress and output for a run or device action. |
| `Log Detail` / `Log Event` | Focused inspection of a log entry. |
| `Audit Event` | Focused inspection of a single audit record. |

![Runs and logs](../assets/screenshots/workflow-runs-and-logs.png)

## Compliance

Use Compliance when you need to answer control-level questions rather than per-run questions.

### What this page is for

- Control posture by framework and control identifier.
- Exception-aware audit snapshots.
- Control drilldown for evidence status and mapped resources.
- Current-state engine reference:
  - `docs/reference/compliance-engine-spec.md`

### Compliance dialogs

| Dialog | Purpose |
| --- | --- |
| Control drilldown modal | Shows selected control details, mapped evidence, and current posture context. |
| `Request exception` | Starts the exception request flow for a control that cannot be fully enforced. |

![Compliance posture](../assets/screenshots/workflow-compliance-control-posture.png)

## Reports

Use Reports for customer review and trend-based planning rather than single-endpoint troubleshooting.

### Built-in report families

| Report | Purpose |
| --- | --- |
| `Ops Health` | Operational summary for fleet reliability and current pressure. |
| `Software Failures` | Highlights recurring software deployment or enforcement failures. |
| `Drift Hotspots` | Shows where drift is accumulating fastest. |
| `Endpoint Instability` | Highlights devices with recurring failure or fluctuation patterns. |
| `Inventory & Coverage` | Measures fleet and baseline coverage completeness. |
| `Compliance Posture` | Summarizes framework and baseline posture at report level. |
| `Exports` | Lists generated compliance export artifacts. |

![Reports - Ops Health](../assets/screenshots/workflow-reports-ops-health.png)

![Reports - Software Failures](../assets/screenshots/workflow-reports-software-failures.png)

![Reports - Exports](../assets/screenshots/workflow-reports-exports.png)

## Recommended Operator Path

1. Use Runs & Logs to confirm what happened.
2. Use Compliance to confirm what that means for control posture.
3. Use Reports when you need tenant-level or customer-facing narrative and export artifacts.
