## Entra Group Sync Status

- Date: `2026-03-10`
- Tenant: `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Instance: `dbcheck1771548489`

### What Changed

- Disabled Microsoft 365 integration stub mode by default in the server runtime.
- Rolled DB Check to `baseliner-api:release-90adc563-20260310053000` and `baseliner-ui:release-90adc563-20260310053000`.
- Updated the groups UI to request inactive Entra groups so sync regressions stay visible.
- Hardened encrypted integration-secret handling so encrypted values no longer fall through as raw ciphertext.
- Added integration secret health reporting, key metadata, fail-fast sync blocking, and a rotate-secrets endpoint for admin recovery workflows.

### Current Live State

- The original Entra group misclassification bug was caused by stub inventory being used in DB Check.
- After the stub-mode fix, real Microsoft 365 sync exposed a second live blocker:
  - the tenant's stored `client_secret` is encrypted
  - the runtime does not have the original matching integration-secret Fernet key
- Result: Microsoft 365 sync cannot currently refresh live Entra groups for the tenant.
- After the secret-hardening slice rolls, DB Check should surface that state explicitly as:
  - `secret_health = missing_key` when no runtime key material exists
  - `secret_health = undecryptable_secret` when runtime key material exists but does not match the stored secret
- Local secret faults should no longer enqueue retry loops.

### Validation Evidence

- Live DB Check test path:
  - `POST /api/v1/admin/integrations/connections/microsoft365/sync`
  - `POST /api/v1/admin/integrations/connections/microsoft365/test`
- Database evidence:
  - `tenant_integration_connections.secrets_enc.client_secret` is stored as a Fernet token (`gAAAAA...`)
- Runtime evidence:
  - no available runtime secret material on this host successfully decrypts the stored Microsoft 365 `client_secret`

### Next Action

- Re-save the Microsoft 365 `client_secret` for the tenant integration, or restore the original integration encryption key.
- If the original key material is recovered, use `POST /api/v1/admin/integrations/connections/microsoft365/rotate-secrets` to re-encrypt under the current `INTEGRATION_SECRET_KEY`.
- Then rerun the Microsoft 365 sync and verify:
  - Entra groups are active
  - memberships are matched
  - `DEV_WINDOWS_ALL` shows current device membership again
