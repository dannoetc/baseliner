# Compliance Proof Materialization

- Date: `2026-04-09 UTC`
- Scope: `DB Check compliance proof-of-control investigation, proof backfill fix, compliance-engine reference spec`

## Findings

- DB Check did not actually have zero proof artifacts.
- Live tenant state showed:
  - `76` `proof_records`
  - `0` `exposure_windows`
  - `1` completed `proof_of_control` export
- The tenant's proof history was dominated by same-run detect/remediate closures:
  - `compliant_before=false`
  - `compliant_after=true`
  - `status_detect=fail`
  - `status_remediate=ok`
  - `status_validate=ok`

## Root Cause

- Proof materialization emitted `ProofRecord(status='remediated')` for same-run closure events but only created/closed exposure windows when a prior open window already existed.
- That left tenants with valid remediated proof records but no exposure windows.
- The Compliance proof summary and the proof export CSV are window-oriented, so the surface looked empty even though proof data existed.

## Local Fix

- Updated `server/src/baseliner_server/services/proof_of_control.py` so same-run detect/remediate events synthesize a remediated exposure window.
- Added a backfill pass so already-materialized remediated proof records can create missing exposure windows on the next materialization/export call.
- Added regression coverage in `server/tests/test_compliance_reports_api.py` for:
  - fresh same-run remediation materialization
  - historical remediated-proof backfill

## Documentation

- Added current-state reference spec:
  - `docs/reference/compliance-engine-spec.md`
- Added reference link from:
  - `docs/reference/observability-and-reporting.md`
- Tracked the defect in:
  - `BUGS.md` as `BUG-20260409-001`

## Verification

- Live evidence gathered from DB Check tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Local tests:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_compliance_reports_api.py`
- Clean rollout commit and deploy:
  - committed isolated fix as `23c54ed4`
  - released to DB Check prod instance `inst-783131dc`
  - API/compliance-worker/integration-worker/remediation-worker/UI rolled to `release-23c54ed4-20260409200221`
- Live post-rollout materialization/backfill:
  - direct service materialization returned `18` NIST windows
  - direct service materialization returned `58` SOC2 windows
  - read-only DB verification showed `76` total `exposure_windows`, all `remediated`
- Live post-rollout export:
  - created proof export `c88ea819-6be7-4156-bd6d-b7fbe68ff45c`
  - export status `completed`
  - ZIP contained `proof_of_control.csv`, `proof_records.json`, and `manifest.json`
  - CSV now contains populated proof rows instead of an empty window ledger
- Passive public read verification:
  - `GET /api/v1/tenants/b1002faf-9dae-4f94-a233-e9d51224d0aa/proof-of-control/windows?...` now returns non-empty results

## Follow-on Resolution

- A second live issue was isolated after the first rollout:
  - explicit `materialize=true` requests through the public tenant API path could restart the API pod with `OOMKilled`
- The request path was still rebuilding proof inline with full-history eager loads, and pack-scoped requests were filtering `baseline_pack_id` after fetch instead of in SQL.
- Follow-up fix:
  - serialize tenant materialization to avoid duplicate concurrent rebuilds on the API pod
  - stream candidate run rows instead of loading the full history into Python lists
  - use a pack-scoped watermark so repeat materializations only scan runs newer than the latest proof record for that pack
  - apply `baseline_pack_id` filtering in SQL
- Follow-up rollout:
  - committed isolated request-path fix as `7e4485c2`
  - released to DB Check prod instance `inst-783131dc`
  - API/compliance-worker rolled to `release-7e4485c2-20260409203032`
- Live public verification after follow-up rollout:
  - public `materialize=true` calls now return `200`
  - the new API pod remained at `restartCount=0`
  - repeated public calls completed successfully in about `2.37s` and `1.16s`
- Tracked and closed in `BUGS.md` as `BUG-20260409-002`
