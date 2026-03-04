# Quickstart

This workflow takes a new operator from login to first controlled rollout.

## 1) Validate tenant and telemetry

- Open Dashboard.
- Confirm tenant context is correct.
- Verify devices, failures, and compliance counters are loading.

![Dashboard overview](../assets/screenshots/workflow-dashboard-overview.png)

## 2) Verify policy baseline posture

- Open Policy Center.
- Review active policies and baseline pack readiness.

![Policy center - policies](../assets/screenshots/workflow-policy-center-policies.png)

## 3) Stage an audit-first rollout

- Create or review onboarding plan.
- Keep mode in `audit`.
- Scope assignments to pilot groups first.

![Policy center - onboarding plans](../assets/screenshots/workflow-policy-center-onboarding.png)

## 4) Validate execution outcomes

- Review Runs and Logs.
- Confirm expected changes and isolate recurring failures.

![Runs and logs](../assets/screenshots/workflow-runs-and-logs.png)

## 5) Confirm control-level recovery

- Open Compliance and verify posture movement.
- Promote to enforce only after stable audit outcomes.

![Compliance control posture](../assets/screenshots/workflow-compliance-control-posture.png)
