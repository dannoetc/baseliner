# Windows Baseline Compliance Packs Rationale

## Why framework keys stay unchanged

Baseliner keeps the canonical framework identifiers `CIS-Controls-v8` and `NIST-800-53` for backwards compatibility across:

- existing policy metadata and baseline filtering
- compliance snapshot/export pipelines
- UI/reporting references and integrations already using these keys

The human-facing pack names/descriptions now explicitly reference the source standards basis:

- **CIS Controls v8.1**
- **NIST SP 800-53 Rev. 5**

## Why these controls were chosen

The packs prioritize enforceable Windows endpoint baseline controls that are both hardening-focused and audit-defensible:

- firewall state and default inbound blocking
- Defender runtime protection posture
- BitLocker and SMB1 reduction
- local admin drift and user-rights restrictions
- audit policy coverage for access and policy-change evidence
- update-service health and minimal software posture signals

These are broadly applicable for enterprise endpoints and avoid highly environment-specific lockdowns.

## Native-resource vs evidence-oriented checks

Most checks are native Baseliner Windows resources (`windows.firewall.*`, `windows.defender.preference`, `windows.bitlocker.volume`, `windows.feature`, `windows.registry.value`, `windows.local_group_member`, `windows.user_rights_assignment`, `windows.audit_policy`, `windows.service`, `winget.package`).

No new resource handlers are required. `script.powershell` was intentionally not used because the selected controls are directly expressible in existing native resource types.

## Audit-first rollout and evidence export intent

Each resource is explicitly mapped to framework controls (with severity, description, references, and tags) so packs support:

- baseline-pack coverage validation (`complete == true`)
- compliance snapshots with traceable control/resource linkage
- monthly exports and evidence review workflows
- phased rollout where teams can start in audit mode, then enforce when ready
