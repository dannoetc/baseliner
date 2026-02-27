# SECURITY_TESTS

Catalog of repeatable Baseliner security tests and expected evidence output.

## Profiles

### `soc2-phase1`

Scope:
- Secrets scanning
- Dependency vulnerability scanning (Python + Node)
- Static analysis (SAST)
- Security regression tests for critical auth/access paths

Output:
- `.artifacts/security/runs/<run_id>/findings.json`
- `.artifacts/security/runs/<run_id>/summary.json`
- `.artifacts/security/runs/<run_id>/summary.md`
- `.artifacts/security/runs/<run_id>/evidence-index.json`

## Test Matrix

### Secrets
- Module: `secrets_scan`
- Goal: detect plaintext secrets and key material in repo content.
- Evidence:
  - finding fingerprint
  - matched file/line
  - pattern id

### Python Dependencies
- Module: `deps_scan_py`
- Goal: detect known CVEs in Python dependency sets.
- Evidence:
  - package name/version
  - vulnerability id
  - source requirements file

### Node Dependencies
- Module: `deps_scan_node`
- Goal: detect known CVEs in `package-lock.json` based dependency graphs.
- Evidence:
  - affected package
  - npm severity
  - lockfile path

### SAST
- Module: `sast_scan`
- Goal: detect static code patterns that map to security risk.
- Evidence:
  - rule id
  - file/line
  - message and severity

### Security Regression Tests
- Module: `security_regression_tests`
- Goal: ensure critical auth/token/access behaviors remain enforced.
- Evidence:
  - test command
  - pass/fail result
  - failure snippet when failing

## Pass/Fail Policy

Initial rollout:
- advisory mode (warn-only) for baseline establishment.

Enforcement rollout:
- fail CI on `new` or `regressed` `S1`/`S2` findings.
- fail CI on any secret leak findings.

