-- Backfill tenant_id columns for local/dev SQLite usage.
-- Safe to run multiple times.

-- 1) Assign tenant_id to devices that are missing it, based on most recent assignment.
UPDATE devices
SET tenant_id = (
    SELECT pa.tenant_id
    FROM policy_assignments pa
    WHERE pa.device_id = devices.id
    ORDER BY COALESCE(pa.updated_at, pa.created_at) DESC, pa.id DESC
    LIMIT 1
)
WHERE tenant_id IS NULL
  AND EXISTS (
    SELECT 1 FROM policy_assignments pa WHERE pa.device_id = devices.id
  );

-- 2) Align device_auth_tokens.tenant_id to devices.tenant_id.
UPDATE device_auth_tokens
SET tenant_id = (
    SELECT d.tenant_id
    FROM devices d
    WHERE d.id = device_auth_tokens.device_id
)
WHERE tenant_id IS NULL
   OR tenant_id != (
        SELECT d.tenant_id
        FROM devices d
        WHERE d.id = device_auth_tokens.device_id
   );

-- 3) Align policy_assignments.tenant_id to devices.tenant_id when mismatched.
UPDATE policy_assignments
SET tenant_id = (
    SELECT d.tenant_id
    FROM devices d
    WHERE d.id = policy_assignments.device_id
)
WHERE device_id IS NOT NULL
  AND (
      tenant_id IS NULL
      OR tenant_id != (
          SELECT d.tenant_id
          FROM devices d
          WHERE d.id = policy_assignments.device_id
      )
  );
