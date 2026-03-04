# SOC 2 Control Map

Baseliner security framework control mapping for automated evidence.

## Finding Type to Control Mapping

| Finding Type | Primary Controls | Evidence |
|---|---|---|
| Secret leak patterns | CC6.1, CC6.7, CC7.2 | `findings.json`, file/line, rule id |
| Dependency vulnerabilities | CC7.1, CC7.2 | vulnerability id, component, version |
| SAST code risks | CC7.2, CC8.1 | rule id, source file, message |
| Security regression test failures | CC6.3, CC7.2 | failing test command/output |
| Accepted risk records | CC3.2, CC9.2 | `SEC-*` entry with owner/expiry/approval rationale |

## Required Evidence Fields

Every security finding should include:
- stable fingerprint
- severity
- component
- source location (when available)
- SOC 2 control list
- run artifact path

Every `SEC-*` issue should include:
- owner
- SLA due
- verification steps
- residual risk statement

