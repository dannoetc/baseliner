from __future__ import annotations

from datetime import datetime, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, ensure_default_tenant
from baseliner_server.db.models import Device, DeviceGroup
from baseliner_server.db.session import SessionLocal
from baseliner_server.dynamic_groups.services import refresh_group_field_index
from baseliner_server.schemas.device_group_rules import Rule
from pydantic import TypeAdapter

RULE_ADAPTER = TypeAdapter(Rule)


def main() -> None:
    session = SessionLocal()
    try:
        ensure_default_tenant(session)
        device = session.scalar(
            session.query(Device).filter(Device.device_key == "demo-device").limit(1)
        )
        if device is None:
            device = Device(
                tenant_id=DEFAULT_TENANT_ID,
                device_key="demo-device",
                hostname="demo-host",
                os="windows",
                os_version="11.1.0",
                arch="x64",
                agent_version="1.0.0",
                tags={"env": "prod"},
                device_attributes={"device": {"type": "laptop", "manufacturer": "Acme"}},
                enrolled_at=datetime.now(timezone.utc),
                last_seen_at=datetime.now(timezone.utc),
                auth_token_hash="seed",
            )
            session.add(device)
            session.flush()

        group = session.scalar(
            session.query(DeviceGroup).filter(DeviceGroup.name == "Windows laptops").limit(1)
        )
        if group is None:
            rule = RULE_ADAPTER.validate_python(
                {
                    "op": "and",
                    "clauses": [
                        {"op": "=", "field": "os.name", "value": "windows"},
                        {"op": "=", "field": "device.type", "value": "laptop"},
                    ],
                }
            )
            group = DeviceGroup(
                tenant_id=DEFAULT_TENANT_ID,
                name="Windows laptops",
                description="Demo dynamic group",
                membership_mode="dynamic",
                expression_ast=rule.model_dump(mode="json"),
                owner="seed",
            )
            session.add(group)
            session.flush()
            refresh_group_field_index(session, group, rule)

        session.commit()
        print("Seeded demo device + dynamic group.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
