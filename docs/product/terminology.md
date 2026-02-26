# Terminology

Canonical Baseliner terms for customer-facing UX and docs.

## Core objects

- **Policy**: desired endpoint state definition.
- **Task Template**: guided configuration pattern that materializes policy resources.
- **Onboarding Plan**: rollout bundle that maps policy intent to target groups and rollout strategy.
- **Assignment**: binding of policy to a device/group target with mode + priority.
- **Remediation Timeline**: ordered record of automatic recovery attempts and outcomes.
- **Evidence**: run-level and control-level proof for audit/compliance closure.

## Preferred language

- Use **onboarding plan** for staged rollout.
- Use **policy** for desired state.
- Use **audit-first** and **promote to enforce** for safe rollout language.

## Avoid in customer UX

- “Deployment” as the primary noun for policy rollout.
- Raw resource jargon in first-pass workflows unless advanced mode is explicitly enabled.
