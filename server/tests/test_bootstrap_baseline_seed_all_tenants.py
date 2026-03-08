from __future__ import annotations

from baseliner_server.core.bootstrap import ensure_bootstrap_admin_key
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Policy, Tenant
from baseliner_server.services.compliance_controls import baseline_pack_coverage
from sqlalchemy import select

TARGET_PACK_NAMES = [
    "Baseline Pack - CIS Controls v8.1",
    "Baseline Pack - NIST 800-53 Rev. 5",
]



def test_bootstrap_seeds_generated_baseline_packs_for_existing_tenants(db) -> None:
    other = Tenant(name="existing-tenant", is_active=True)
    db.add(other)
    db.flush()

    ensure_bootstrap_admin_key(db)
    db.flush()

    for tenant_id in (DEFAULT_TENANT_ID, other.id):
        for pack_name in TARGET_PACK_NAMES:
            policy = db.scalar(
                select(Policy).where(Policy.tenant_id == tenant_id, Policy.name == pack_name)
            )
            assert policy is not None
            coverage = baseline_pack_coverage(policy.document)
            assert coverage["complete"] is True
            assert coverage["unmapped_resources"] == 0
