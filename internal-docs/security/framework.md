# Security Testing Framework

Baseliner security testing is designed to be:
- actionable: findings carry remediation and owners
- reportable: artifacts and tracker entries are audit-friendly
- repeatable: deterministic CLI runs + CI workflow integration

## Core Components

- `tools/security-harness`: runner and scanners
- `SECURITY_BUGS.md`: lifecycle tracker for security findings
- `SECURITY_TESTS.md`: test catalog and profile definitions
- `.artifacts/security/runs/<run_id>/`: immutable evidence bundle

## CLI

Install:

```bash
cd tools/security-harness
python -m pip install -e .
```

Run default profile:

```bash
baseliner-security run --profile soc2-phase1
```

Create report:

```bash
baseliner-security report --run-id <run_id> --format markdown
```

Sync findings to security tracker:

```bash
baseliner-security sync-trackers --run-id <run_id>
```

Verify issue closure:

```bash
baseliner-security verify-close --sec-id SEC-YYYYMMDD-###
```

## Artifact Contract

Each run writes:
- `findings.json`: normalized findings with stable fingerprints
- `summary.json`: machine-readable counts and module outcomes
- `summary.md`: human-readable report
- `evidence-index.json`: pointers to all run outputs

## SOC 2 Alignment

Security findings must include mapped control references.
See:
- `docs/security/soc2-control-map.md`
- `docs/security/risk-register.md`

