from baseliner_server.middleware.correlation import scrub_authorization_header


def test_scrubs_authorization_header():
    masked = scrub_authorization_header(
        {
            "Authorization": "Bearer secret-token",
            "Proxy-Authorization": "Basic other-secret",
            "X-Api-Key": "sk_testkey",
            "X-Admin-Key": "admin-secret",
            "X-Tenant-ID": "tenant-secret",
            "X-Other": "ok",
        }
    )

    assert masked["Authorization"] == "[redacted]"
    assert masked["Proxy-Authorization"] == "[redacted]"
    assert masked["X-Api-Key"] == "[redacted]"
    assert masked["X-Admin-Key"] == "[redacted]"
    assert masked["X-Tenant-ID"] == "[redacted]"
    assert masked["X-Other"] == "ok"
    masked_values = "".join(masked.values())
    assert "secret-token" not in masked_values
    assert "other-secret" not in masked_values
    assert "sk_testkey" not in masked_values
    assert "admin-secret" not in masked_values
    assert "tenant-secret" not in masked_values
