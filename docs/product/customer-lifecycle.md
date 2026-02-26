# Customer Lifecycle

This is the canonical Baseliner customer workflow.

## Lifecycle stages

1. **Access instance**
   - Authenticate with OIDC or admin key.
   - Establish tenant context.
2. **Configure tenant**
   - Verify tenant identity settings and access model.
3. **Connect integrations**
   - Configure Microsoft 365 / PSA / RMM / vulnerability sources.
4. **Onboard devices**
   - Issue enrollment tokens and validate inventory reporting.
5. **Define policy intent**
   - Build policies using task templates (or advanced resource editing).
6. **Create onboarding plan**
   - Bundle policy set + target groups + rollout strategy.
7. **Assign and stage rollout**
   - Start audit-first, run canary/staged rollout, then promote.
8. **Operate and close gaps**
   - Use compliance + remediation timelines and evidence exports.
9. **Iterate**
   - Tune policies, plan sequences, and automation thresholds.

## UX contract

- Policies remain the primary state definition object.
- Onboarding plans orchestrate rollout of policy intent to targets.
- Compliance is the closure layer: measure, remediate, evidence, report.
