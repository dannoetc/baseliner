# Day-1 Setup Checklist

## Access and tenancy

- [ ] Confirm operator access model (SSO and break-glass).
- [ ] Confirm tenant context switching works for intended roles.
- [ ] Confirm incident escalation owner per tenant.
- [ ] Confirm tenant membership and role mappings in `Ops > Access`.
- [ ] Confirm at least one admin key and one service key issuance flow.

## Device onboarding

- [ ] Validate at least one workstation and one server are reporting.
- [ ] Confirm devices are visible with recent telemetry.
- [ ] Confirm target groups map to rollout strategy.
- [ ] Validate enrollment token creation, TTL, and revocation flow.
- [ ] Validate dynamic grouping strategy for at least one rollout cohort.

## Rollout controls

- [ ] Baseline policy set defined.
- [ ] Onboarding plan created in `audit` mode.
- [ ] Canary or staged assignment scope applied.
- [ ] Remediation builder reviewed for at least one likely failure mode.

## Operations and closure

- [ ] Incident Center triage feed active.
- [ ] Action queue approval path tested.
- [ ] Report export path tested.
- [ ] Compliance exception request path understood before enforcement cutover.

## Library and automation

- [ ] Software definitions versioned and published.
- [ ] Script definitions versioned and published.
- [ ] At least one remediation playbook binding validated.
- [ ] Update automation schedule reviewed in `Ops > Workflows`.
- [ ] At least one detected software offer reviewed in `Ops > Operations` and either captured to Software Library or attached to policy.

## Integrations and governance

- [ ] Provider credentials validated in `Ops > Integrations`.
- [ ] At least one manual sync completed for each required provider.
- [ ] Ticket creation or downstream remediation workflow tested if used.
- [ ] Audit search confirms that admin actions are recorded.
