from __future__ import annotations

import argparse

import pytest
from baseliner_software_validator.cli import _parse_tenants


def _ns(urls: list[str], keys: list[str]) -> argparse.Namespace:
    return argparse.Namespace(tenant_base_url=urls, tenant_admin_key=keys)


def test_parse_tenants_one_key_reused() -> None:
    tenants = _parse_tenants(_ns(["https://a", "https://b"], ["k1"]))
    assert tenants == [("https://a", "k1"), ("https://b", "k1")]


def test_parse_tenants_parallel_lists() -> None:
    tenants = _parse_tenants(_ns(["https://a", "https://b"], ["k1", "k2"]))
    assert tenants == [("https://a", "k1"), ("https://b", "k2")]


def test_parse_tenants_invalid_count() -> None:
    with pytest.raises(ValueError):
        _parse_tenants(_ns(["https://a", "https://b"], ["k1", "k2", "k3"]))
