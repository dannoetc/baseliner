# Object Lifecycle Map

This page maps how core Baseliner objects interact during daily operations.

## Runtime path

1. **Policy** defines desired endpoint state.
2. **Onboarding Plan** bundles policy rollout strategy.
3. **Assignment** binds policy to device/group targets.
4. **Run** executes policy resources on endpoint.
5. **Incident** aggregates repeated failures.
6. **Remediation Action/Playbook** applies controlled recovery.
7. **Compliance Snapshot + Export** records closure evidence.

## Design intent

The lifecycle keeps intent, execution, and proof tightly linked so operators can explain not only what changed, but why and with what outcome.
