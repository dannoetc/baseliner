# Operations

Docs for deploying and operating Baseliner.

## Guides

- **TLS with nginx + certbot overlay**: `nginx-certbot.md`
- **Troubleshooting**: `troubleshooting.md`
- **Runbook**: `runbook.md`
- **Database operations** (backups, migrations, downgrade policy): `database.md`
- **Customer instance lifecycle + sync**: `instance-ops.md`
- **Agent binary publish + tenant release registration**: `agent-release-publish.md`
- **Control-plane smoke validation**: `control-plane-smoke.md`
- **Software validation contract (GLOBAL library)**: `software-validation-spec.md`
- **Phase 1 software validation catalog (GLOBAL library)**: `software-validation-catalog-phase1.md`
- **Script validation contract (GLOBAL library)**: `script-validation-spec.md`
- **Phase 1 script validation catalog (GLOBAL library)**: `script-validation-catalog-phase1.md`
- **TeamViewer uninstall script (PS 5.1)**: `teamviewer-uninstall-script.md`
- **Workflow automation + self-healing playbooks**: `remediation-automation.md`

## Notes

- The nginx overlay can terminate TLS for both **UI** and **API** hostnames.
- App-layer rate limiting is enabled by default; nginx rate limiting is optional and
  configured via environment variables in the overlay.
- Standard instance rollout path uses `scripts/release_instance_images.sh` to:
  1. build API/UI images
  2. tag/import immutable release images
  3. update control-plane rollout defaults
  4. trigger environment sync
