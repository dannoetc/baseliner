from __future__ import annotations

from pathlib import Path

from baseliner_control_plane.seed import seed_database


def test_seed_database_is_idempotent(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'seed.db'}"

    counts_first = seed_database(database_url=database_url, reset=False)
    counts_second = seed_database(database_url=database_url, reset=False)

    assert counts_first == {"instances": 3, "nodes": 1, "provisioning_jobs": 0}
    assert counts_second == counts_first


def test_seed_database_reset_rebuilds_deterministic_fixture(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'seed-reset.db'}"

    seed_database(database_url=database_url, reset=False)
    counts = seed_database(database_url=database_url, reset=True)

    assert counts == {"instances": 3, "nodes": 1, "provisioning_jobs": 0}
