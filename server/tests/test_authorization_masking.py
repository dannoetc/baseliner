from baseliner_server.middleware.correlation import scrub_authorization_header


def test_scrubs_authorization_header():
    masked = scrub_authorization_header(
        {
            "Authorization": "Bearer secret-token",
            "Proxy-Authorization": "Basic other-secret",
            "X-Other": "ok",
        }
    )

    assert masked["Authorization"] == "[redacted]"
    assert masked["Proxy-Authorization"] == "[redacted]"
    assert masked["X-Other"] == "ok"
    assert "secret-token" not in "".join(masked.values())
