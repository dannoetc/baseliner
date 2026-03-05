# Policy Rollout Workflow

Baseliner rollout should be audit-first, then enforce with evidence.

## 1) Define policy intent

Start in **Policy Center** and confirm policy resources reflect desired endpoint state.

![Policy center - policies](../assets/screenshots/workflow-policy-center-policies.png)

## 2) Validate baseline pack readiness

Review control coverage and readiness before broad assignment.

![Policy center - baseline packs](../assets/screenshots/workflow-policy-center-baseline-packs.png)

## 3) Configure onboarding plan

Create rollout plan with canary/staged strategy and keep mode in `audit`.

![Policy center - onboarding plans](../assets/screenshots/workflow-policy-center-onboarding.png)

## 4) Apply assignments with priority

Apply scoped assignments and verify precedence is intentional.

![Policy center - assignments](../assets/screenshots/workflow-policy-center-assignments.png)

## 5) Observe and promote

- Validate failures are understood and non-recurring.
- Promote to `enforce` only when audit outcomes match expected blast radius.

Related: [Compliance and Evidence Workflow](compliance-and-evidence.md)
