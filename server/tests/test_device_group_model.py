from __future__ import annotations

from sqlalchemy import select

from baseliner_server.db.models import DeviceGroup


def test_device_group_active_column_key_and_sql():
    # Column mapping should use the database column name "active"
    assert "active" in DeviceGroup.__table__.columns
    assert "is_active" not in DeviceGroup.__table__.columns

    stmt = select(DeviceGroup).where(DeviceGroup.is_active.is_(True))
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
    assert "device_groups.active" in compiled
