# Task Templates Wave 1 (Endpoint Hardening)

Wave 1 template families prioritize high-signal Windows hardening without overexpanding the platform.

## Families

1. **Defender Baseline**
2. **Firewall Profile + Rule Hygiene**
3. **Local Admin & Account Hardening**
4. **Windows Service Assurance**

## Authoring model

- Default authoring path: task-template forms.
- Advanced path: inspect/edit generated policy resources.
- Default execution mode: `audit`.

## Why this shape

- Aligns to common RMM compliance hardening tasks.
- Reuses existing agent resource handlers.
- Keeps customer mental model simple: choose outcome, then tune details.

## Rollout guardrails

- Start in audit mode.
- Use onboarding plans for canary/staged assignment.
- Promote to enforce only after acceptable audit signal.
