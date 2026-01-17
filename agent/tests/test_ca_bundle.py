from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import ca_bundle  # noqa: E402


def test_ensure_ca_bundle_copies_and_sets_env(monkeypatch, tmp_path):
    src = tmp_path / "source.pem"
    src.write_text("ca-bundle")
    dest = tmp_path / "stable.pem"

    monkeypatch.setattr(ca_bundle, "_certifi_where", lambda: src)
    monkeypatch.setattr(ca_bundle, "_stable_ca_bundle_path", lambda: dest)
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)

    resolved = ca_bundle.ensure_ca_bundle(exit_on_failure=False)

    assert resolved == str(dest)
    assert dest.read_text() == "ca-bundle"
    assert os.environ["SSL_CERT_FILE"] == str(dest)
    assert os.environ["REQUESTS_CA_BUNDLE"] == str(dest)


def test_ensure_ca_bundle_recopies_when_missing(monkeypatch, tmp_path):
    src = tmp_path / "source.pem"
    src.write_text("ca-bundle")
    dest = tmp_path / "stable.pem"

    monkeypatch.setattr(ca_bundle, "_certifi_where", lambda: src)
    monkeypatch.setattr(ca_bundle, "_stable_ca_bundle_path", lambda: dest)

    assert ca_bundle.ensure_ca_bundle(exit_on_failure=False) == str(dest)
    dest.unlink()

    resolved = ca_bundle.ensure_ca_bundle(exit_on_failure=False)

    assert resolved == str(dest)
    assert dest.read_text() == "ca-bundle"
