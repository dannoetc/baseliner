# Feed Object-Storage Cutover - 2026-03-26

## Summary

- Control-plane feed revision publishing is now wired in the checked-in repo.
- `feed.baseliner.online/feed/...` now serves from `gs://baseliner_bucket-1/feed/...` through nginx.
- Live nginx/control-plane containers were rebuilt from `/opt/baseliner`, not `/tmp/baseliner-ci`.
- Control-plane feed publishing is configured to use ADC plus service-account impersonation:
  - `baseliner-feed-105@baseliner-489523.iam.gserviceaccount.com`

## Live State

- Public feed bundle path:
  - `https://feed.baseliner.online/feed/v1/stable/latest.json`
  - `https://feed.baseliner.online/feed/v1/stable/latest.meta`
- GCS origin:
  - `https://storage.googleapis.com/baseliner_bucket-1/feed/v1/stable/latest.json`
  - `https://storage.googleapis.com/baseliner_bucket-1/feed/v1/stable/latest.meta`
- nginx runtime:
  - compose source: `/opt/baseliner/...`
  - bind mount: `/opt/baseliner/feed-data -> /var/www/feed_data`
  - rendered proxy: `proxy_pass https://storage.googleapis.com/baseliner_bucket-1/feed/;`
- control-plane runtime:
  - `CONTROL_FEED_GCS_BUCKET=baseliner_bucket-1`
  - `CONTROL_FEED_GCS_PROJECT=baseliner-489523`
  - `CONTROL_FEED_GCS_IMPERSONATE_SERVICE_ACCOUNT=baseliner-feed-105@baseliner-489523.iam.gserviceaccount.com`

## Verification

- Targeted control-plane tests:
  - `ENV=test PYTHONPATH=/opt/baseliner/control-plane/src /opt/baseliner/.venv/bin/pytest -q /opt/baseliner/control-plane/tests/test_feed_export.py /opt/baseliner/control-plane/tests/test_feed_publish_guardrails.py /opt/baseliner/control-plane/tests/test_feed_release_pipeline.py /opt/baseliner/control-plane/tests/test_secret_env_loading.py /opt/baseliner/control-plane/tests/test_release_instance_images_script.py`
- Static checks:
  - `/opt/baseliner/.venv/bin/ruff check ...`
  - `python3 -m py_compile ...`
  - `git diff --check`
- Edge/runtime checks:
  - `docker exec baseliner-nginx-1 grep -n 'proxy_pass https://storage.googleapis.com/baseliner_bucket-1/feed/;' /etc/nginx/conf.d/baseliner.conf`
  - `curl -sk -D - https://feed.baseliner.online/feed/v1/stable/latest.json`
  - `curl -sk -D - https://feed.baseliner.online/feed/v1/stable/latest.meta`
  - `curl -I https://storage.googleapis.com/baseliner_bucket-1/feed/v1/stable/latest.json`
  - `curl -I https://storage.googleapis.com/baseliner_bucket-1/feed/v1/stable/latest.meta`
  - `curl -sk -D - https://baseliner.online/api/healthz`
  - `docker exec baseliner-control-plane python - <<'PY' ... load_settings() ... PY`
  - `docker exec baseliner-control-plane python - <<'PY' ... _build_gcs_credentials(...) ... PY`

## Remaining Follow-up

- `/agent/...` is still served from `/opt/baseliner/feed-data/agent`, not GCS.
- Agent artifact publishing still needs a separate migration to the object-storage-backed public origin.
