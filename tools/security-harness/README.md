# Baseliner Security Harness

Actionable, reportable, repeatable security testing for Baseliner.

## Install

```bash
cd tools/security-harness
python -m pip install -e .
```

## Commands

Run profile:

```bash
baseliner-security run --profile soc2-phase1
```

Generate report:

```bash
baseliner-security report --run-id <run_id> --format markdown
```

Sync tracker entries:

```bash
baseliner-security sync-trackers --run-id <run_id>
```

Verify closure:

```bash
baseliner-security verify-close --sec-id SEC-YYYYMMDD-###
```

## Output

Runs write to:

` .artifacts/security/runs/<run_id>/ `

Files:
- `findings.json`
- `summary.json`
- `summary.md`
- `evidence-index.json`

