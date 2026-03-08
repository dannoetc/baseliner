from __future__ import annotations

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Policy
from baseliner_server.services.compliance_controls import (
    baseline_pack_coverage,
    ensure_default_baseline_packs_seed,
)
from sqlalchemy import func, select

TARGET_PACKS: dict[str, str] = {
    "Baseline Pack - CIS Controls v8.1": "CIS-Controls-v8",
    "Baseline Pack - NIST 800-53 Rev. 5": "NIST-800-53",
}


def test_default_baseline_pack_seed_includes_generated_cis_and_nist(db) -> None:
    ensure_default_baseline_packs_seed(db, tenant_id=DEFAULT_TENANT_ID)
    db.flush()

    for name, expected_framework in TARGET_PACKS.items():
        policy = db.scalar(
            select(Policy).where(Policy.tenant_id == DEFAULT_TENANT_ID, Policy.name == name)
        )
        assert policy is not None
        assert policy.is_active is True
        assert isinstance(policy.document, dict)

        frameworks = (policy.document.get("baseline_pack") or {}).get("frameworks") or []
        assert frameworks == [expected_framework]

        coverage = baseline_pack_coverage(policy.document)
        assert coverage["complete"] is True
        assert coverage["unmapped_resources"] == 0
        assert int(coverage["mapped_resources"]) == int(coverage["total_resources"])
        assert 12 <= int(coverage["total_resources"]) <= 20


def test_default_baseline_pack_seed_is_idempotent_for_generated_cis_and_nist(db) -> None:
    ensure_default_baseline_packs_seed(db, tenant_id=DEFAULT_TENANT_ID)
    ensure_default_baseline_packs_seed(db, tenant_id=DEFAULT_TENANT_ID)
    db.flush()

    for name in TARGET_PACKS:
        count = int(
            db.scalar(
                select(func.count())
                .select_from(Policy)
                .where(Policy.tenant_id == DEFAULT_TENANT_ID, Policy.name == name)
            )
            or 0
        )
        assert count == 1
