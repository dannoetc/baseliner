from __future__ import annotations

import copy
import importlib.util
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from baseliner_server.core.policy_validation import validate_and_normalize_document
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import Control, ControlSeverity, Policy, PolicyResourceControl
from baseliner_server.services.policy_dependencies import sync_policy_dependency_refs

VALID_SEVERITIES = {"critical", "high", "medium", "low"}

DEFAULT_CONTROL_SEED = [
    ("NIST-800-53", "AC-2", "Account Management", "high"),
    ("NIST-800-53", "IA-5", "Authenticator Management", "high"),
    ("NIST-800-53", "CM-6", "Configuration Settings", "medium"),
    (
        "CIS-Controls-v8",
        "1.1",
        "Establish and Maintain Detailed Enterprise Asset Inventory",
        "medium",
    ),
    ("CIS-Controls-v8", "4.1", "Establish and Maintain a Secure Configuration Process", "high"),
    ("ISO-27001", "A.5.15", "Access control", "high"),
    ("ISO-27001", "A.8.8", "Management of technical vulnerabilities", "high"),
    (
        "PCI-DSS-4.0",
        "7.2",
        "Access to system components and cardholder data is appropriately defined and assigned",
        "high",
    ),
    ("PCI-DSS-4.0", "10.2", "Audit logs are implemented", "medium"),
    ("SOC2-TSC", "A1.2", "Availability commitments are monitored", "medium"),
    ("SOC2-TSC", "CC7.2", "Anomaly detection and monitoring are performed", "high"),
]

_CURATED_STARTER_BASELINE_PACK: dict[str, Any] = {
    "name": "Baseliner Starter Pack (Curated v1)",
    "description": (
        "Curated starter baseline for Windows endpoints. Focused on firewall posture, "
        "Defender runtime protection, auditable logon events, and update-service health."
    ),
    "schema_version": "1.0",
    "is_active": True,
    "document": {
        "baseline_pack": {
            "id": "baseliner-starter-curated-v1",
            "name": "Baseliner Starter Pack (Curated v1)",
            "frameworks": ["SOC2-TSC", "NIST-800-53", "CIS-Controls-v8", "ISO-27001"],
        },
        "resources": [
            {
                "id": "windows.firewall.profile-domain",
                "type": "windows.firewall.profile",
                "profile": "domain",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    {
                        "framework": "CIS-Controls-v8",
                        "control_id": "4.1",
                        "title": "Establish and Maintain a Secure Configuration Process",
                        "severity": "high",
                    },
                    {
                        "framework": "NIST-800-53",
                        "control_id": "CM-6",
                        "title": "Configuration Settings",
                        "severity": "medium",
                    },
                ],
            },
            {
                "id": "windows.firewall.profile-private",
                "type": "windows.firewall.profile",
                "profile": "private",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    {
                        "framework": "CIS-Controls-v8",
                        "control_id": "4.1",
                        "title": "Establish and Maintain a Secure Configuration Process",
                        "severity": "high",
                    },
                    {
                        "framework": "NIST-800-53",
                        "control_id": "CM-6",
                        "title": "Configuration Settings",
                        "severity": "medium",
                    },
                ],
            },
            {
                "id": "windows.defender.preference-realtime",
                "type": "windows.defender.preference",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": [
                    {
                        "framework": "ISO-27001",
                        "control_id": "A.8.8",
                        "title": "Management of technical vulnerabilities",
                        "severity": "high",
                    },
                    {
                        "framework": "SOC2-TSC",
                        "control_id": "CC7.2",
                        "title": "Anomaly detection and monitoring are performed",
                        "severity": "high",
                    },
                ],
            },
            {
                "id": "windows.audit_policy-logon",
                "type": "windows.audit_policy",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": [
                    {
                        "framework": "PCI-DSS-4.0",
                        "control_id": "10.2",
                        "title": "Audit logs are implemented",
                        "severity": "medium",
                    },
                    {
                        "framework": "SOC2-TSC",
                        "control_id": "CC7.2",
                        "title": "Anomaly detection and monitoring are performed",
                        "severity": "high",
                    },
                ],
            },
            {
                "id": "windows.service-wuauserv",
                "type": "windows.service",
                "service_name": "wuauserv",
                "startup_type": "auto",
                "state": "running",
                "ensure": "present",
                "controls": [
                    {
                        "framework": "SOC2-TSC",
                        "control_id": "A1.2",
                        "title": "Availability commitments are monitored",
                        "severity": "medium",
                    },
                    {
                        "framework": "NIST-800-53",
                        "control_id": "CM-6",
                        "title": "Configuration Settings",
                        "severity": "medium",
                    },
                ],
            },
        ],
    },
}


def _frameworks_from_resources(resources: list[dict[str, Any]]) -> list[str]:
    return sorted(
        {
            str(control.get("framework")).strip()
            for resource in resources
            for control in resource.get("controls", [])
            if isinstance(control, dict) and str(control.get("framework") or "").strip()
        }
    )


def _load_generated_cis_nist_baseline_packs() -> list[dict[str, Any]]:
    # Reuse the canonical generated CIS/NIST pack definitions so DB seed stays in sync.
    script_path = (
        Path(__file__).resolve().parents[4] / "scripts" / "generate_baseline_compliance_packs.py"
    )
    if not script_path.is_file():
        return []
    try:
        spec = importlib.util.spec_from_file_location(
            "_baseliner_generated_compliance_packs",
            script_path,
        )
        if spec is None or spec.loader is None:
            return []
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return []

    raw_packs = getattr(module, "PACKS", [])
    if not isinstance(raw_packs, list):
        return []

    by_name: dict[str, dict[str, Any]] = {}
    for item in raw_packs:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        by_name[name] = item

    target_names = [
        "Baseline Pack - CIS Controls v8.1",
        "Baseline Pack - NIST 800-53 Rev. 5",
    ]
    out: list[dict[str, Any]] = []
    for name in target_names:
        pack = by_name.get(name)
        if not pack:
            continue
        resources_raw = pack.get("resources")
        if not isinstance(resources_raw, list):
            continue
        resources: list[dict[str, Any]] = [
            copy.deepcopy(r) for r in resources_raw if isinstance(r, dict)
        ]
        if not resources:
            continue

        frameworks = _frameworks_from_resources(resources)
        document: dict[str, Any] = {
            "schema_version": "1",
            "baseline_pack": {"frameworks": frameworks},
            "resources": resources,
        }
        out.append(
            {
                "name": name,
                "description": str(pack.get("description") or "").strip() or None,
                "schema_version": str(pack.get("schema_version") or "1").strip() or "1",
                "is_active": True,
                "document": document,
            }
        )
    return out


DEFAULT_BASELINE_PACKS: list[dict[str, Any]] = [
    _CURATED_STARTER_BASELINE_PACK,
    *_load_generated_cis_nist_baseline_packs(),
]


def _norm_resource_type(value: Any) -> str:
    return str(value or "").strip().lower()


def _norm_resource_id(value: Any) -> str:
    return str(value or "").strip().lower()


def normalize_control_item(item: dict[str, Any]) -> dict[str, Any] | None:
    framework = str(item.get("framework") or "").strip()
    control_id = str(item.get("control_id") or item.get("controlId") or "").strip()
    title = str(item.get("title") or "").strip()
    severity = str(item.get("severity") or "").strip().lower()
    if not framework or not control_id or not title or severity not in VALID_SEVERITIES:
        return None
    out: dict[str, Any] = {
        "framework": framework,
        "control_id": control_id,
        "title": title,
        "severity": severity,
    }
    description = item.get("description")
    if description is not None:
        out["description"] = str(description)
    references = item.get("references")
    if isinstance(references, list):
        out["references"] = [str(x) for x in references]
    tags = item.get("tags")
    if isinstance(tags, list):
        out["tags"] = [str(x) for x in tags]
    return out


def extract_policy_resource_controls(document: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(document, dict):
        return []
    resources = document.get("resources")
    if not isinstance(resources, list):
        return []
    out: list[dict[str, Any]] = []
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        resource_type = _norm_resource_type(resource.get("type"))
        resource_id = _norm_resource_id(resource.get("id") or resource.get("resource_id"))
        if not resource_type or not resource_id:
            continue
        controls = resource.get("controls")
        if not isinstance(controls, list):
            continue
        norm_controls = [
            x for x in (normalize_control_item(c) for c in controls if isinstance(c, dict)) if x
        ]
        if not norm_controls:
            continue
        out.append(
            {
                "resource_type": resource_type,
                "resource_id": resource_id,
                "controls": norm_controls,
            }
        )
    return out


def baseline_pack_coverage(document: dict[str, Any] | None) -> dict[str, int | bool]:
    if not isinstance(document, dict):
        return {
            "total_resources": 0,
            "mapped_resources": 0,
            "unmapped_resources": 0,
            "complete": True,
        }
    resources = document.get("resources")
    if not isinstance(resources, list):
        return {
            "total_resources": 0,
            "mapped_resources": 0,
            "unmapped_resources": 0,
            "complete": True,
        }

    total_resources = 0
    mapped_resources = 0
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        resource_type = _norm_resource_type(resource.get("type"))
        resource_id = _norm_resource_id(resource.get("id") or resource.get("resource_id"))
        if not resource_type or not resource_id:
            continue
        total_resources += 1
        controls = resource.get("controls")
        if not isinstance(controls, list):
            continue
        normalized_controls = [
            item
            for item in (
                normalize_control_item(control) for control in controls if isinstance(control, dict)
            )
            if item
        ]
        if normalized_controls:
            mapped_resources += 1

    unmapped_resources = max(0, total_resources - mapped_resources)
    return {
        "total_resources": total_resources,
        "mapped_resources": mapped_resources,
        "unmapped_resources": unmapped_resources,
        "complete": unmapped_resources == 0,
    }


def sync_policy_resource_controls(
    db: Session, *, tenant_id: uuid.UUID, policy_id: uuid.UUID, document: dict[str, Any] | None
) -> None:
    rows = extract_policy_resource_controls(document)
    db.execute(
        delete(PolicyResourceControl).where(
            PolicyResourceControl.tenant_id == tenant_id,
            PolicyResourceControl.policy_id == policy_id,
        )
    )
    if not rows:
        return

    control_pk_by_key: dict[tuple[str, str], uuid.UUID] = {}
    for row in rows:
        for c in row["controls"]:
            key = (c["framework"], c["control_id"])
            if key in control_pk_by_key:
                continue
            existing = db.scalar(
                select(Control).where(
                    Control.tenant_id == tenant_id,
                    Control.framework == c["framework"],
                    Control.control_id == c["control_id"],
                )
            )
            if existing is None:
                existing = Control(
                    tenant_id=tenant_id,
                    framework=c["framework"],
                    control_id=c["control_id"],
                    title=c["title"],
                    severity=ControlSeverity(c["severity"]),
                    description=c.get("description"),
                    references=c.get("references") or [],
                    tags=c.get("tags") or [],
                )
                db.add(existing)
                db.flush()
            else:
                existing.title = c["title"]
                existing.severity = ControlSeverity(c["severity"])
                if c.get("description") is not None:
                    existing.description = c.get("description")
                if c.get("references") is not None:
                    existing.references = c.get("references") or []
                if c.get("tags") is not None:
                    existing.tags = c.get("tags") or []
                db.add(existing)
            control_pk_by_key[key] = existing.id

    for row in rows:
        for c in row["controls"]:
            db.add(
                PolicyResourceControl(
                    tenant_id=tenant_id,
                    policy_id=policy_id,
                    resource_type=row["resource_type"],
                    resource_id=row["resource_id"],
                    control_pk=control_pk_by_key[(c["framework"], c["control_id"])],
                )
            )


def lookup_controls_from_mappings(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    policy_id: uuid.UUID,
    resource_type: str,
    resource_id: str,
) -> list[dict[str, Any]]:
    stmt = (
        select(Control)
        .join(PolicyResourceControl, PolicyResourceControl.control_pk == Control.id)
        .where(
            PolicyResourceControl.tenant_id == tenant_id,
            PolicyResourceControl.policy_id == policy_id,
            PolicyResourceControl.resource_type == _norm_resource_type(resource_type),
            PolicyResourceControl.resource_id == _norm_resource_id(resource_id),
        )
        .order_by(Control.framework.asc(), Control.control_id.asc())
    )
    rows = list(db.scalars(stmt).all())
    return [
        {
            "framework": c.framework,
            "control_id": c.control_id,
            "title": c.title,
            "severity": getattr(c.severity, "value", str(c.severity)),
            "description": c.description,
            "references": c.references or [],
            "tags": c.tags or [],
        }
        for c in rows
    ]


def lookup_controls_from_policy_snapshot(
    policy_snapshot: dict[str, Any] | None, *, resource_type: str, resource_id: str
) -> list[dict[str, Any]]:
    if not isinstance(policy_snapshot, dict):
        return []
    target_type = _norm_resource_type(resource_type)
    target_id = _norm_resource_id(resource_id)
    document = policy_snapshot.get("document")
    resources: list[Any] = []
    if isinstance(document, dict) and isinstance(document.get("resources"), list):
        resources = document.get("resources") or []
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        rtype = _norm_resource_type(resource.get("type"))
        rid = _norm_resource_id(resource.get("id") or resource.get("resource_id"))
        if rtype != target_type or rid != target_id:
            continue
        controls = resource.get("controls")
        if not isinstance(controls, list):
            return []
        return [
            x for x in (normalize_control_item(c) for c in controls if isinstance(c, dict)) if x
        ]
    return []


def resolve_run_item_controls(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    policy_id: uuid.UUID | None,
    policy_snapshot: dict[str, Any] | None,
    resource_type: str,
    resource_id: str,
    reported_controls: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if isinstance(reported_controls, list):
        normalized = [
            x
            for x in (normalize_control_item(c) for c in reported_controls if isinstance(c, dict))
            if x
        ]
        if normalized:
            return normalized

    snap_controls = lookup_controls_from_policy_snapshot(
        policy_snapshot, resource_type=resource_type, resource_id=resource_id
    )
    if snap_controls:
        return snap_controls

    if policy_id is not None:
        mapped = lookup_controls_from_mappings(
            db,
            tenant_id=tenant_id,
            policy_id=policy_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        if mapped:
            return mapped
    return []


def ensure_default_controls_seed(db: Session, *, tenant_id: uuid.UUID) -> None:
    for framework, control_id, title, severity in DEFAULT_CONTROL_SEED:
        existing = db.scalar(
            select(Control).where(
                Control.tenant_id == tenant_id,
                Control.framework == framework,
                Control.control_id == control_id,
            )
        )
        if existing is None:
            db.add(
                Control(
                    tenant_id=tenant_id,
                    framework=framework,
                    control_id=control_id,
                    title=title,
                    severity=ControlSeverity(severity),
                )
            )


def ensure_default_baseline_packs_seed(db: Session, *, tenant_id: uuid.UUID) -> None:
    for pack in DEFAULT_BASELINE_PACKS:
        policy_name = str(pack.get("name") or "").strip()
        if not policy_name:
            continue
        existing = db.scalar(
            select(Policy).where(Policy.tenant_id == tenant_id, Policy.name == policy_name)
        )
        if existing is not None:
            continue
        raw_document = pack.get("document")
        normalized_document = validate_and_normalize_document(raw_document)
        policy = Policy(
            tenant_id=tenant_id,
            name=policy_name,
            description=str(pack.get("description") or "").strip() or None,
            schema_version=str(pack.get("schema_version") or "1.0").strip() or "1.0",
            document=normalized_document,
            is_active=bool(pack.get("is_active", True)),
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(policy)
        db.flush()
        sync_policy_resource_controls(
            db,
            tenant_id=tenant_id,
            policy_id=policy.id,
            document=normalized_document,
        )
        sync_policy_dependency_refs(
            db,
            tenant_id=tenant_id,
            policy_id=policy.id,
            document=normalized_document,
        )
