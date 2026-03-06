from baseliner_server.api.v1.admin import devices


def test_admin_devices_module_imports() -> None:
    assert devices is not None
