from __future__ import annotations

import pytest
from baseliner_server.core.config import settings
from baseliner_server.services.worker_runtime import build_workers, normalize_worker_selection


def test_normalize_worker_selection_deduplicates_preserving_order():
    assert normalize_worker_selection("webhook,compliance,webhook") == ["webhook", "compliance"]


def test_normalize_worker_selection_rejects_unknown_worker():
    with pytest.raises(ValueError, match="Unknown worker role"):
        normalize_worker_selection("webhook,nope")


def test_build_workers_skips_disabled_roles(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "webhook_worker_enabled", False)
    workers = build_workers(selected="webhook,compliance")

    assert [name for name, _worker in workers] == ["compliance"]
