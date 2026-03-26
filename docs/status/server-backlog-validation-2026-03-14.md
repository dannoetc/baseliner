# Server Backlog Validation - 2026-03-14

- Component: `server worker fairness/backlog validation`
- Scope:
  - `server/tests/test_compliance_jobs_and_policy_validation.py`
  - `server/tests/test_remediation_automation.py`
  - live DB Check queue state for compliance and remediation

## Local Validation Direction

- Added repeated single-job-cycle fairness regressions for:
  - compliance jobs
  - remediation playbook runs
- The new coverage validates the backlog-drain shape we actually care about:
  - one noisy tenant holds multiple queued items
  - quieter tenants each hold one queued item
  - repeated `max_jobs=1` worker cycles still serve every quiet tenant before the noisy tenant is allowed to dominate again
- The first remediation backlog-drain run exposed one more real fairness defect:
  - across separate polling cycles, a tenant with several older queued siblings could still outrank quieter tenants even after another run from that tenant had just advanced
- Local fix:
  - remediation candidate ordering now uses tenant-level service history across polling cycles, not just per-run queued age

## Live DB Check Findings

- Namespace: `baseliner-dbcheck1771548489`
- Deployments present:
  - `baseliner-dbcheck1771548489-api`
  - `baseliner-dbcheck1771548489-ui`
  - `baseliner-dbcheck1771548489-integration-worker`
- API pod env:
  - `RUN_EMBEDDED_WORKERS=false`
- Compliance backlog:
  - tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa` has `28 pending`
  - last observed completion: `2026-03-06 00:00:06 UTC`
- Remediation backlog:
  - `4 queued`
  - oldest queued run: `2026-03-06 07:04:49 UTC`
  - newest queued run update: `2026-03-08 22:38:14 UTC`
- Recent logs show the integration worker role starting and processing jobs, but no compliance/remediation worker role activity.

## Live DB Check Refresh

- Applied the updated local control-plane provisioning refresh directly to slug `dbcheck1771548489` using the currently deployed DB Check images:
  - `baseliner-api:release-bed40cd6-20260314034730`
  - `baseliner-ui:release-bed40cd6-20260314034730`
- Result:
  - `baseliner-dbcheck1771548489-compliance-worker` created and rolled out
  - `baseliner-dbcheck1771548489-remediation-worker` created and rolled out
  - compliance worker log:
    - `Started worker role 'compliance'`
    - `Compliance worker processed 4 job(s)` twice immediately after rollout
  - remediation worker log:
    - `Started worker role 'remediation'`
    - `Remediation automation processed schedules=0 playbook_runs=4`
- Queue snapshot immediately after rollout:
  - remediation:
    - `4 running`
    - `0 queued`
  - compliance:
    - worker activity is live; explicit backlog-age/tenant-skew validation still needs a follow-up capture window

## Result

- Live DB Check is no longer blocked on missing worker topology.
- `BUG-20260314-002` is resolved after the live refresh created and started the missing worker deployments.
- Local backlog-drain regressions are now green after the cross-cycle remediation selector fix:
  - `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_remediation_automation.py server/tests/test_compliance_jobs_and_policy_validation.py server/tests/test_integration_sync_fairness.py`
  - result: `28 passed, 1 warning`
- Post-rollout DB Check capture:
  - deployments healthy:
    - `baseliner-dbcheck1771548489-api`
    - `baseliner-dbcheck1771548489-compliance-worker`
    - `baseliner-dbcheck1771548489-integration-worker`
    - `baseliner-dbcheck1771548489-remediation-worker`
    - `baseliner-dbcheck1771548489-ui`
  - active backlog now:
    - compliance: `0` rows in `pending` / `running`
    - remediation: `0` rows in `queued` / `running` / `paused`
  - compliance completion window after worker rollout:
    - `139` jobs completed between `2026-03-14 05:13:11 UTC` and `2026-03-14 05:17:33 UTC`
  - remediation completion window after worker rollout:
    - `4` playbook runs reached `succeeded`
    - latest success update: `2026-03-14 05:16:50 UTC`
  - worker logs confirm active drain:
    - compliance worker repeatedly processed batches of `4 job(s)` until the last batch of `3`
    - remediation worker processed `playbook_runs=4` and then `playbook_runs=3` as the queue drained
- Remaining limitation:
- DB Check currently has one real tenant (`Test Tenant`), so this environment proves backlog drain and backlog-age recovery, but not cross-tenant fairness / tenant-skew behavior under concurrent noisy-vs-quiet tenant load

## Live DB Check Refresh (`baee6d55`)

- Rolled DB Check on `2026-03-14 21:37 UTC` using `scripts/release_instance_images.sh` from clean worktree commit `baee6d55`.
- Control-plane sync result:
  - environment: `prod`
  - targeted: `1`
  - updated: `1`
  - failed: `0`
  - instance: `inst-783131dc`
- Control-plane instance status after sync:
  - `syncStatus: synced`
  - `lastSyncAt: 2026-03-14T21:37:55Z`
  - recent event: `Manual sync requested (Release baee6d55 to DB Check)`
- Live deployment state after rollout:
  - `baseliner-dbcheck1771548489-api` -> `baseliner-api:release-baee6d55-20260314213441`
  - `baseliner-dbcheck1771548489-ui` -> `baseliner-ui:release-baee6d55-20260314213441`
  - `baseliner-dbcheck1771548489-integration-worker` -> `baseliner-api:release-baee6d55-20260314213441`
  - `baseliner-dbcheck1771548489-compliance-worker` -> `baseliner-api:release-baee6d55-20260314213441`
  - `baseliner-dbcheck1771548489-remediation-worker` -> `baseliner-api:release-baee6d55-20260314213441`
- Operational note:
  - the standard immutable-image release + sync path updated `api`, `ui`, and `integration-worker`
  - `compliance-worker` and `remediation-worker` had been created earlier by manual live refresh, so they still pointed at the previous `bed40cd6` image after sync and were patched manually with `kubectl set image` to bring DB Check to a uniform server build

## Live DB Check Refresh (`e072c167`)

- Rolled DB Check on `2026-03-14 21:52 UTC` for the Device Detail policy-results fix.
- Control-plane sync result:
  - targeted: `1`
  - updated: `1`
  - failed: `0`
  - instance: `inst-783131dc`
- Control-plane status after sync:
  - `syncStatus: synced`
  - `lastSyncAt: 2026-03-14T21:52:13Z`
  - recent event: `Manual sync requested (Fix Device Detail policy results after heartbeat)`
- Live deployment state immediately after sync:
  - `api` -> `baseliner-api:release-e072c167-20260314214947`
  - `ui` -> `baseliner-ui:release-e072c167-20260314214947`
  - `integration-worker` -> `baseliner-api:release-e072c167-20260314214947`
  - `compliance-worker` -> still `baseliner-api:release-baee6d55-20260314213441`
  - `remediation-worker` -> still `baseliner-api:release-baee6d55-20260314213441`
- Manual live repair was required again:
  - `kubectl set image deployment/baseliner-dbcheck1771548489-compliance-worker ...=baseliner-api:release-e072c167-20260314214947`
  - `kubectl set image deployment/baseliner-dbcheck1771548489-remediation-worker ...=baseliner-api:release-e072c167-20260314214947`
- Post-repair live deployment state:
  - all five DB Check deployments now run `release-e072c167-20260314214947`
- Readiness note:
  - the repo has the local provisioning fix for dedicated workers, but the live control-plane sync path still does not reconcile those worker deployments during a normal tenant release; this is tracked as `BUG-20260314-006`

## Live DB Check Refresh (`51782296`)

- Rolled the live control-plane stack from the updated repo state, then ran a plain DB Check release on `2026-03-14 22:19 UTC` using `scripts/release_instance_images.sh`.
- Release helper output:
  - targeted: `1`
  - updated: `0`
  - failed: `1`
  - failure reason: `feed sync failed: tenant admin request failed (POST /api/v1/admin/feed/sync-now, http 500): Internal Server Error`
- Live deployment state after that sync:
  - `api` -> `baseliner-api:release-51782296-20260314221833`
  - `ui` -> `baseliner-ui:release-51782296-20260314221833`
  - `integration-worker` -> `baseliner-api:release-51782296-20260314221833`
  - `compliance-worker` -> `baseliner-api:release-51782296-20260314221833`
  - `remediation-worker` -> `baseliner-api:release-51782296-20260314221833`
- Result:
  - `BUG-20260314-006` is resolved. A normal tenant sync now reconciles all five dedicated deployments without manual Kubernetes image patches.
- Release-path blocker found during that first rerun:
  - DB Check tenant API logged `POST /api/v1/admin/feed/sync-now -> 500`
  - stack trace root cause: `httpx.HTTPStatusError: 404 Not Found for https://feed.baseliner.online/feed/v1/stable/latest.json`
  - direct probe of that URL at `2026-03-14 22:20 UTC` also returned `404`
  - this exposed `BUG-20260314-007` and the underlying feed-path issue `BUG-20260314-008`
- Control-plane fix and live retest:
  - patched control-plane sync semantics so tenant feed refresh failures stay visible as warnings instead of failing the whole rollout
  - rolled the patched control-plane live
  - reran `scripts/release_instance_images.sh` on `2026-03-14 22:27 UTC`
  - helper output:
    - targeted: `1`
    - updated: `1`
    - failed: `0`
  - live deployment state after rerun:
    - `api` -> `baseliner-api:release-51782296-20260314222647`
    - `ui` -> `baseliner-ui:release-51782296-20260314222647`
    - `integration-worker` -> `baseliner-api:release-51782296-20260314222647`
    - `compliance-worker` -> `baseliner-api:release-51782296-20260314222647`
    - `remediation-worker` -> `baseliner-api:release-51782296-20260314222647`
  - `BUG-20260314-007` is resolved
- Readiness note:
  - deployment reconciliation is now correct, and release automation no longer false-fails when tenant feed refresh warns
  - the remaining open issue is `BUG-20260314-008`: the public feed host is serving `/opt/baseliner/feed-data`, but that directory currently contains only `agent/latest` and `keys/`; there is no `stable/latest.json` or `beta/latest.json`
  - control-plane still lists published feed revisions, so the current publish path is updating database state without exporting the signed bundle artifacts that nginx serves
  - tenant feed refresh remains stale until the publish/export path writes `latest.json` and `latest.meta` into `feed-data`

## Agent Feed Publish (`0.18.3`)

- On `2026-03-15 17:00 UTC`, public agent feed URLs returned nginx `404` even though `/opt/baseliner/feed-data/agent/latest` still contained the agent payload.
- Live container inspection showed `baseliner-nginx-1` was serving an empty `/var/www/feed_data` tree until payloads were written into `/tmp/baseliner-ci/feed-data/agent/latest`.
- Published agent `0.18.3` into the currently mounted feed path with `scripts/agent/prepare-agent-release.sh`.
- Public verification after publish:
  - `https://feed.baseliner.online/agent/latest/Update-BaselinerAgent.ps1` -> `200`
  - `https://feed.baseliner.online/agent/latest/manifest.txt` -> `200`
  - first two bytes of `baseliner-agent.exe` -> `4d5a`
- Operational note:
  - this restores the public agent feed, but the live nginx feed mount is currently pointed at the clean-worktree feed-data path; this is tracked as `BUG-20260315-001`

## DB Check Feed + Agent Catch-Up (`2026-03-15`)

- Tenant feed state before repair:
  - `last_applied_revision: draft-20260227-210930`
  - `last_error: 404 Not Found for https://feed.baseliner.online/feed/v1/stable/latest.json`
- Built a fresh signed stable bundle from the DB Check API pod’s current global library state and published it into the live public path:
  - `/tmp/baseliner-ci/feed-data/feed/v1/stable/manual-20260315-1710.json`
  - `/tmp/baseliner-ci/feed-data/feed/v1/stable/latest.json`
  - `/tmp/baseliner-ci/feed-data/feed/v1/stable/latest.meta`
- Public verification:
  - `https://feed.baseliner.online/feed/v1/stable/latest.json` -> `200`
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta` -> `200`
  - `latest.meta.feed_revision` -> `manual-20260315-1710`
- Tenant feed sync:
  - `POST /api/v1/admin/feed/sync-now` returned `applied: true`
  - `GET /api/v1/admin/feed/status` now shows:
    - `last_applied_revision: manual-20260315-1710`
    - `last_error: null`
- Tenant agent release state:
  - created active release `0.18.3`
  - deactivated prior active release `0.15.0`
  - `GET /api/v1/admin/agent-releases` now shows only `0.18.3` as active
- Readiness note:
  - DB Check now sees a current valid feed bundle and the latest agent release
  - the underlying feed publish/export bug remains open because this repair was a manual bundle export, not a fixed control-plane publish path

## Live DB Check Refresh (`95f78eb5`)

- Pushed `main` commit `95f78eb5` (`Unify operator response loop surfaces`) and attempted a standard DB Check rollout on `2026-03-15 23:09 UTC`.
- Release script outcome:
  - image build completed locally
  - immutable tags created:
    - `baseliner-api:release-95f78eb5-20260315230548`
    - `baseliner-ui:release-95f78eb5-20260315230548`
  - image import into k3s succeeded only when rerun under `sudo`
  - rollout defaults updated successfully
  - final `POST /instances/sync` returned `500`
- Live control-plane failure:
  - `docker logs baseliner-control-plane` shows:
    - `PermissionError: [Errno 13] Permission denied: '/etc/rancher/k3s/k3s.yaml'`
  - failing path:
    - `trigger_environment_sync(...)`
    - `_apply_sync_request(...)`
    - `_refresh_instance_images(...)`
    - `refresh_instance_release(...)`
    - `_rewrite_kubeconfig_server(...)`
- Manual live recovery:
  - patched these deployments directly with `kubectl set image`:
    - `baseliner-dbcheck1771548489-api`
    - `baseliner-dbcheck1771548489-ui`
    - `baseliner-dbcheck1771548489-agent-rollout-worker`
    - `baseliner-dbcheck1771548489-compliance-worker`
    - `baseliner-dbcheck1771548489-integration-worker`
    - `baseliner-dbcheck1771548489-remediation-worker`
- Final live state after manual rollout:
  - all six deployments are `ready 1/1`
  - `api` image -> `baseliner-api:release-95f78eb5-20260315230548`
  - `ui` image -> `baseliner-ui:release-95f78eb5-20260315230548`
  - public checks:
    - `https://dbcheck1771548489.baseliner.online/` -> `HTTP 200`
    - `https://api-dbcheck1771548489.baseliner.online/healthz` -> `{"status":"ok"}`
- Tracking:
  - live control-plane sync failure is now `BUG-20260315-002`
  - DB Check itself is updated successfully despite the broken sync path, via manual Kubernetes reconciliation

## Live Control-Plane Sync Recovery (`2026-03-16`)

- Reproduced the root cause directly inside `baseliner-control-plane`:
  - container runs as `uid/gid 10001`
  - bind-mounted `/etc/rancher/k3s/k3s.yaml` was `600 root:root`
  - in-container read failed with `PermissionError: [Errno 13] Permission denied`
- Live fix:
  - changed the host kubeconfig to `640 root:baseliner`
  - verified the running control-plane container could read `/etc/rancher/k3s/k3s.yaml`
- Live verification:
  - `POST https://baseliner.online/api/instances/sync`
  - payload targeted only `inst-783131dc`
  - response:
    - `updated: 1`
    - `failed: 0`
    - `updatedInstanceIds: ["inst-783131dc"]`
- Repo hardening landed alongside the live fix:
  - `docker-compose.yml` now mounts `${CONTROL_K8S_KUBECONFIG}` and `${CONTROL_NODE_KUBECONFIG}` instead of hardcoding `/etc/rancher/k3s/k3s.yaml`
  - control-plane docs now state that the configured kubeconfig path must be readable by container `uid/gid 10001`, or point at a readable shadow copy

## Release/Feed Hardening Follow-Up (`2026-03-26`)

- `scripts/release_instance_images.sh` now fails closed when:
  - control-plane rollout update returns non-2xx
  - control-plane environment sync returns non-2xx
  - control-plane sync returns `failed > 0`
- Added regression coverage in `control-plane/tests/test_release_instance_images_script.py` for:
  - HTTP error from control-plane curl path
  - `failed: 1` sync payload despite HTTP `200`
- Live feed status on `2026-03-26 16:15 UTC`:
  - `https://feed.baseliner.online/feed/v1/stable/latest.json` -> `200`
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta` -> `200`
  - `feed_revision=draft-20260315-210224`
- Remaining live ops gap:
  - `baseliner-nginx-1` is still mounted from `/tmp/baseliner-ci/feed-data`
  - compose labels confirm the running stack mixes `/opt/baseliner/*.yml` with `/tmp/baseliner-ci/*.yml`
  - repo hardening now makes nginx use `BASELINER_FEED_DATA_ROOT` instead of relative `./feed-data`, but the live stack still needs a controlled restart onto the canonical host path
