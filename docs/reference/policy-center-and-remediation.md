# Policy Center and Remediation

This page documents Baseliner's policy authoring and rollout control surfaces.

## Routes Covered

| Route | Purpose |
| --- | --- |
| `/policies` | Policy Center workspace with tabs for policies, baseline packs, onboarding plans, and assignments. |
| `/policies/:policyId` | Full policy editor and target-management surface. |

## Policy Center

Policy Center is where desired state becomes executable rollout intent.

### Tabs and what they do

| Tab | Purpose |
| --- | --- |
| `Policies` | Create and manage policy definitions. |
| `Baseline Packs` | Review framework coverage, mapping readiness, and export posture. |
| `Onboarding Plans` | Stage audit-first rollout plans for new devices or cohorts. |
| `Assignments` | Verify which targets receive which policies. |

### What operators do here

- Create new policy definitions and keep inactive drafts separate from active rollout.
- Review pack-readiness warnings before promising export coverage.
- Stage onboarding in `audit` before wider enforcement.
- Confirm assignments line up with intended cohorts.

![Policy center - policies](../assets/screenshots/workflow-policy-center-policies.png)

![Policy center - baseline packs](../assets/screenshots/workflow-policy-center-baseline-packs.png)

![Policy center - onboarding plans](../assets/screenshots/workflow-policy-center-onboarding.png)

![Policy center - assignments](../assets/screenshots/workflow-policy-center-assignments.png)

## Policy Editor

The policy detail route is where operators shape actual resource behavior and target scope.

### Typical tasks

- Add or remove resources and targets.
- Reorder or duplicate resources while preserving policy intent.
- Attach software-library or script-library items.
- Define remediation behavior for likely failure states.

### Policy dialogs

| Dialog | Purpose |
| --- | --- |
| `Create policy` | Creates a new policy from the Policies tab. |
| `Delete selected policies` | Removes one or more policies from the list view. |
| `Bulk add targets` | Applies target additions to the current policy at scale. |
| `Add item to policy` | Selects a software-library item for the active policy resource. |
| `Remediation Builder` | Designs the remediation sequence for the selected policy resource. |

## Related Compliance Control

Policy Center should be treated as the authoring surface, not the final evidence surface. After rollout:

1. Validate runs and logs.
2. Confirm compliance posture movement.
3. Use exceptions only when the business case and evidence path are clear.

## Recommended Operator Path

1. Create or update policy intent.
2. Validate baseline-pack coverage.
3. Stage onboarding in audit mode.
4. Confirm assignments.
5. Tune remediation only after observing real failure behavior.
