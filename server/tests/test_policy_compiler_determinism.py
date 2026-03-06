from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from baseliner_server.db.models import AssignmentMode, Device, Policy, PolicyAssignment
from baseliner_server.services.policy_compiler import compile_effective_policy


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_device(db, *, device_key: str) -> Device:
    d = Device(
        device_key=device_key,
        hostname="host-" + device_key,
        os="windows",
        os_version="10.0",
        arch="x64",
        agent_version="0.1.0-dev",
        tags={"env": "test"},
        enrolled_at=utcnow(),
        last_seen_at=utcnow(),
        auth_token_hash="testhash",
    )
    db.add(d)
    db.flush()
    return d


def _create_policy(db, *, name: str, resource_name: str) -> Policy:
    # Same resource key across policies (type + id), but with a distinguishing field ("name")
    p = Policy(
        name=name,
        description="",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "mozilla.firefox",  # ensure same resource key across policies
                    "package_id": "Mozilla.Firefox",
                    "ensure": "present",
                    "name": resource_name,  # distinguish winner
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(p)
    db.flush()
    return p


def _create_agent_settings_policy(db, *, name: str, settings: dict[str, object]) -> Policy:
    p = Policy(
        name=name,
        description="",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "baseliner.agent.settings",
                    "id": f"{name}-settings",
                    "settings": settings,
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(p)
    db.flush()
    return p


def _assign(
    db,
    *,
    device_id: uuid.UUID,
    policy_id: uuid.UUID,
    priority: int,
    created_at: datetime,
    assignment_id: uuid.UUID | None = None,
) -> PolicyAssignment:
    a = PolicyAssignment(
        id=assignment_id or uuid.uuid4(),
        device_id=device_id,
        policy_id=policy_id,
        mode=AssignmentMode.enforce,
        priority=priority,
        created_at=created_at,
    )
    db.add(a)
    db.flush()
    return a


def _compiled_first_resource_name(snap) -> str:
    doc = snap.policy or {}
    res = doc.get("resources") or []
    assert isinstance(res, list) and res, "compiled policy has no resources"
    first = res[0]
    assert isinstance(first, dict)
    return str(first.get("name") or "")


def test_compiler_priority_higher_number_wins(db):
    """Higher priority number should win (priority DESC)."""
    d = _create_device(db, device_key="D-DET-PRIO")
    p_a = _create_policy(db, name="pol-a", resource_name="FROM-A")
    p_b = _create_policy(db, name="pol-b", resource_name="FROM-B")

    t = utcnow()
    _assign(db, device_id=d.id, policy_id=p_a.id, priority=100, created_at=t)
    _assign(db, device_id=d.id, policy_id=p_b.id, priority=200, created_at=t + timedelta(seconds=1))
    db.commit()

    snap = compile_effective_policy(db, d)
    assert _compiled_first_resource_name(snap) == "FROM-B"

    compile_meta = (snap.meta or {}).get("compile") or {}
    # conflicts should include at least one entry
    conflicts = compile_meta.get("conflicts") or []
    assert isinstance(conflicts, list)
    assert len(conflicts) >= 1


def test_compiler_timestamp_tiebreaker_latest_wins(db):
    """If priorities tie, most recent timestamp wins."""
    d = _create_device(db, device_key="D-DET-CT")
    p_a = _create_policy(db, name="pol-a", resource_name="FROM-A")
    p_b = _create_policy(db, name="pol-b", resource_name="FROM-B")

    t = utcnow()
    _assign(db, device_id=d.id, policy_id=p_a.id, priority=100, created_at=t)
    _assign(db, device_id=d.id, policy_id=p_b.id, priority=100, created_at=t + timedelta(seconds=5))
    db.commit()

    snap = compile_effective_policy(db, d)
    assert _compiled_first_resource_name(snap) == "FROM-B"

    compile_meta = (snap.meta or {}).get("compile") or {}
    assigns = compile_meta.get("assignments") or []
    assert isinstance(assigns, list)
    # First assignment in compile list should be the most recent (pol-b)
    assert assigns[0].get("policy_name") in ("pol-b", "pol-b")  # tolerate exact key naming


def test_compiler_assignment_id_tiebreaker_desc(db):
    """If priority + timestamp tie, higher UUID should win for determinism."""
    d = _create_device(db, device_key="D-DET-ID")
    p_a = _create_policy(db, name="pol-a", resource_name="FROM-A")
    p_b = _create_policy(db, name="pol-b", resource_name="FROM-B")

    t = utcnow()

    low_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    high_id = uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")

    _assign(db, device_id=d.id, policy_id=p_a.id, priority=100, created_at=t, assignment_id=low_id)
    _assign(db, device_id=d.id, policy_id=p_b.id, priority=100, created_at=t, assignment_id=high_id)
    db.commit()

    snap = compile_effective_policy(db, d)
    assert _compiled_first_resource_name(snap) == "FROM-B"

    compile_meta = (snap.meta or {}).get("compile") or {}
    conflicts = compile_meta.get("conflicts") or []
    assert isinstance(conflicts, list)
    assert len(conflicts) >= 1
    # If you store a 'reason' string, this helps ensure we don't regress ordering semantics.
    # (Skip hard assertion if not present.)
    if conflicts and isinstance(conflicts[0], dict) and "reason" in conflicts[0]:
        assert "first-wins" in str(conflicts[0]["reason"]).lower()


def test_compiler_includes_drift_sweep_interval_in_agent_settings(db):
    device = _create_device(db, device_key="D-DET-SETTINGS")
    policy = _create_agent_settings_policy(
        db,
        name="agent-settings",
        settings={
            "poll_interval_seconds": 120,
            "drift_sweep_interval_seconds": 86400,
        },
    )

    _assign(
        db,
        device_id=device.id,
        policy_id=policy.id,
        priority=100,
        created_at=utcnow(),
    )
    db.commit()

    snap = compile_effective_policy(db, device)
    assert snap.meta["agent_settings"]["poll_interval_seconds"] == 120
    assert snap.meta["agent_settings"]["drift_sweep_interval_seconds"] == 86400
