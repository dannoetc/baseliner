# ruff: noqa: I001
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rich.console import Console  # noqa: E402
from baseliner_admin.render import render_device_group_memberships  # noqa: E402


def test_render_device_group_memberships_table():
    console = Console(record=True, width=200)
    payload = [
        {"device_id": "1111-2222", "device_key": "KEY1", "created_at": "2026-01-01T00:00:00Z"},
        {"device_id": "3333-4444", "device_key": "KEY2", "created_at": "2026-01-02T00:00:00Z"},
    ]

    render_device_group_memberships(console, payload)

    output = console.export_text()
    assert "device_id" in output
    assert "device_key" in output
    assert "created_at" in output
    assert "1111-2222" in output
    assert "3333-4444" in output
