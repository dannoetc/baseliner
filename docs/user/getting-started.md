# Quickstart

This workflow takes a new operator from sign-in to first controlled rollout, then points to the reference pages for deeper product coverage.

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

## 6) Confirm administrative controls before production use

- Open `Ops > Access` and verify member access, admin keys, service keys, and tenant OIDC posture.
- Open `Ops > Enrollment` and create or validate at least one enrollment token workflow.
- Open `Ops > Integrations` if your rollout depends on Entra, ticketing, or security provider ingest.

## Read Next

- [Day-1 Setup Checklist](day-1-setup.md)
- [Devices and Enrollment Reference](../reference/devices-and-enrollment.md)
- [Policy Center and Remediation Reference](../reference/policy-center-and-remediation.md)
- [Observability and Reporting Reference](../reference/observability-and-reporting.md)
