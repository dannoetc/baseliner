from __future__ import annotations

from datetime import datetime, timedelta, timezone

from baseliner_server.core.config import settings
from baseliner_server.db.models import (
    Device,
    LogEvent,
    LogLevel,
    Run,
    RunItem,
    RunStatus,
    StepStatus,
)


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
        auth_token_hash="testhash",  # required (nullable=False)
    )
    db.add(d)
    db.flush()
    return d


def _create_run(
    db,
    *,
    device_id,
    started_at: datetime,
    ended_at: datetime | None,
    status: RunStatus,
) -> Run:
    r = Run(
        device_id=device_id,
        started_at=started_at,
        ended_at=ended_at,
        effective_policy_hash="deadbeef",
        status=status,
        agent_version="0.1.0-dev",
        policy_snapshot={"policy_id": "p1"},
        summary={"ok": 1, "failed": 0},
    )
    db.add(r)
    db.flush()
    return r


def _create_run_item(
    db,
    *,
    run_id,
    ordinal: int,
    resource_id: str,
    changed: bool = False,
    status_validate: StepStatus = StepStatus.ok,
) -> RunItem:
    item = RunItem(
        run_id=run_id,
        resource_type="script.powershell",
        resource_id=resource_id,
        name=f"Item {ordinal}",
        ordinal=ordinal,
        changed=changed,
        reboot_required=False,
        status_detect=StepStatus.ok,
        status_remediate=StepStatus.ok,
        status_validate=status_validate,
        evidence={},
        controls_json=[],
        error={"message": f"detail-{ordinal}"} if status_validate == StepStatus.fail else {},
    )
    db.add(item)
    db.flush()
    return item


def _create_log_event(
    db,
    *,
    run_id,
    ts: datetime,
    message: str,
    level: LogLevel = LogLevel.info,
) -> LogEvent:
    row = LogEvent(
        run_id=run_id,
        ts=ts,
        level=level,
        message=message,
        data={"message": message},
    )
    db.add(row)
    db.flush()
    return row


def test_runs_total_and_pagination(client, db):
    """
    Verifies:
      - total is full count (pre-pagination)
      - limit/offset works
      - items are ordered by started_at DESC
      - status is serialized as a string (enum value)
    """
    d1 = _create_device(db, device_key="D1")

    base = utcnow() - timedelta(minutes=60)
    # Create 12 runs, 1 minute apart, increasing started_at => newest is last created
    for i in range(12):
        st = base + timedelta(minutes=i)
        en = st + timedelta(seconds=10)
        status = RunStatus.succeeded if i % 2 == 0 else RunStatus.failed
        _create_run(db, device_id=d1.id, started_at=st, ended_at=en, status=status)

    db.commit()

    # Page 1
    r1 = client.get("/api/v1/admin/runs?limit=5&offset=0")
    assert r1.status_code == 200
    j1 = r1.json()

    assert j1["total"] == 12
    assert j1["limit"] == 5
    assert j1["offset"] == 0
    assert len(j1["items"]) == 5

    # Confirm ordering: started_at is descending
    started = [it["started_at"] for it in j1["items"]]
    assert started == sorted(started, reverse=True)

    # Status is serialized as string, not enum object
    for it in j1["items"]:
        assert isinstance(it["status"], (str, type(None)))
        if it["status"] is not None:
            assert it["status"] in {"succeeded", "failed", "running", "partial"}

    # Page 2 (offset)
    r2 = client.get("/api/v1/admin/runs?limit=5&offset=5")
    assert r2.status_code == 200
    j2 = r2.json()

    assert j2["total"] == 12
    assert j2["limit"] == 5
    assert j2["offset"] == 5
    assert len(j2["items"]) == 5

    # Page 3 (last page)
    r3 = client.get("/api/v1/admin/runs?limit=5&offset=10")
    assert r3.status_code == 200
    j3 = r3.json()

    assert j3["total"] == 12
    assert j3["limit"] == 5
    assert j3["offset"] == 10
    assert len(j3["items"]) == 2


def test_runs_device_id_filter(client, db):
    """
    Verifies device_id filter affects BOTH items and total.
    """
    d1 = _create_device(db, device_key="D1")
    d2 = _create_device(db, device_key="D2")

    now = utcnow()

    # d1 gets 3 runs, d2 gets 7 runs
    for i in range(3):
        st = now - timedelta(minutes=10 - i)
        _create_run(
            db,
            device_id=d1.id,
            started_at=st,
            ended_at=st + timedelta(seconds=5),
            status=RunStatus.succeeded,
        )

    for i in range(7):
        st = now - timedelta(minutes=20 - i)
        _create_run(
            db,
            device_id=d2.id,
            started_at=st,
            ended_at=st + timedelta(seconds=5),
            status=RunStatus.failed,
        )

    db.commit()

    # Filter d1
    r1 = client.get(f"/api/v1/admin/runs?device_id={d1.id}&limit=50&offset=0")
    assert r1.status_code == 200
    j1 = r1.json()
    assert j1["total"] == 3
    assert len(j1["items"]) == 3
    assert all(it["device_id"] == str(d1.id) for it in j1["items"])

    # Filter d2
    r2 = client.get(f"/api/v1/admin/runs?device_id={d2.id}&limit=50&offset=0")
    assert r2.status_code == 200
    j2 = r2.json()
    assert j2["total"] == 7
    assert len(j2["items"]) == 7
    assert all(it["device_id"] == str(d2.id) for it in j2["items"])


def test_runs_status_field_is_stable_string(client, db):
    """
    Quick focused test: RunStatus enum should serialize to its .value string.
    """
    d = _create_device(db, device_key="D3")
    st = utcnow() - timedelta(minutes=1)

    _create_run(db, device_id=d.id, started_at=st, ended_at=None, status=RunStatus.running)
    db.commit()

    r = client.get("/api/v1/admin/runs?limit=10&offset=0")
    assert r.status_code == 200
    j = r.json()

    assert j["total"] == 1
    assert len(j["items"]) == 1
    assert j["items"][0]["status"] == "running"


def test_run_detail_returns_preview_metadata_and_paginated_children(client, db, monkeypatch):
    monkeypatch.setattr(settings, "run_detail_preview_items_limit", 2)
    monkeypatch.setattr(settings, "run_detail_preview_logs_limit", 3)
    monkeypatch.setattr(settings, "run_detail_items_page_limit_max", 50)
    monkeypatch.setattr(settings, "run_detail_logs_page_limit_max", 50)

    device = _create_device(db, device_key="D4")
    started_at = utcnow() - timedelta(minutes=5)
    run = _create_run(
        db,
        device_id=device.id,
        started_at=started_at,
        ended_at=started_at + timedelta(seconds=10),
        status=RunStatus.failed,
    )

    for ordinal in range(5):
        _create_run_item(
            db,
            run_id=run.id,
            ordinal=ordinal,
            resource_id=f"item-{ordinal}",
            changed=ordinal % 2 == 0,
            status_validate=StepStatus.fail if ordinal == 4 else StepStatus.ok,
        )

    for idx in range(6):
        _create_log_event(
            db,
            run_id=run.id,
            ts=started_at + timedelta(seconds=idx),
            message=f"log-message-{idx}",
            level=LogLevel.error if idx % 2 else LogLevel.info,
        )

    db.commit()

    detail = client.get(f"/api/v1/admin/runs/{run.id}")
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["items_total"] == 5
    assert payload["logs_total"] == 6
    assert payload["items_limit"] == 2
    assert payload["logs_limit"] == 3
    assert payload["items_truncated"] is True
    assert payload["logs_truncated"] is True
    assert len(payload["items"]) == 2
    assert len(payload["logs"]) == 3

    items_page = client.get(f"/api/v1/admin/runs/{run.id}/items?limit=2&offset=2")
    assert items_page.status_code == 200, items_page.text
    items_payload = items_page.json()
    assert items_payload["total"] == 5
    assert items_payload["limit"] == 2
    assert items_payload["offset"] == 2
    assert items_payload["truncated"] is True
    assert [row["resource_id"] for row in items_payload["items"]] == ["item-2", "item-3"]

    logs_page = client.get(
        f"/api/v1/admin/runs/{run.id}/logs?limit=2&offset=1&level=error&q=message"
    )
    assert logs_page.status_code == 200, logs_page.text
    logs_payload = logs_page.json()
    assert logs_payload["total"] == 3
    assert logs_payload["limit"] == 2
    assert logs_payload["offset"] == 1
    assert logs_payload["truncated"] is False
    assert [row["message"] for row in logs_payload["items"]] == ["log-message-3", "log-message-5"]


def test_run_list_and_detail_surface_drift_full_sweep_metadata(client, db):
    device = _create_device(db, device_key="D5")
    started_at = utcnow() - timedelta(minutes=15)
    run = Run(
        device_id=device.id,
        started_at=started_at,
        ended_at=started_at + timedelta(seconds=12),
        effective_policy_hash="feedface",
        status=RunStatus.succeeded,
        agent_version="0.1.0-dev",
        policy_snapshot={"policy_id": "p1"},
        summary={
            "validation_mode": "quick",
            "drift_suspected": True,
            "last_full_sweep_at": "2026-03-05T23:00:00Z",
            "observed_state_hash": "0123456789abcdef0123456789abcdef",
        },
    )
    db.add(run)
    db.commit()

    list_resp = client.get("/api/v1/admin/runs")
    assert list_resp.status_code == 200, list_resp.text
    row = next(item for item in list_resp.json()["items"] if item["id"] == str(run.id))
    assert row["validation_mode"] == "quick"
    assert row["drift_suspected"] is True
    assert row["last_full_sweep_at"].startswith("2026-03-05T23:00:00")
    assert row["last_observed_state_hash"] == "0123456789abcdef0123456789abcdef"

    detail_resp = client.get(f"/api/v1/admin/runs/{run.id}")
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["validation_mode"] == "quick"
    assert detail["drift_suspected"] is True
    assert detail["last_full_sweep_at"].startswith("2026-03-05T23:00:00")
    assert detail["last_observed_state_hash"] == "0123456789abcdef0123456789abcdef"
