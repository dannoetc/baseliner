from __future__ import annotations

import argparse
import os

from sqlalchemy import func, select

from .data import ControlPlaneState
from .db import ControlPlaneDatabase, CPInstance, CPNode, CPProvisioningJob
from .provisioning import ProvisioningExecutor


def seed_database(database_url: str, reset: bool) -> dict[str, int]:
    db = ControlPlaneDatabase(database_url)
    db.create_schema()
    if reset:
        db.clear_control_plane_data()

    state = ControlPlaneState(db=db, provisioning=ProvisioningExecutor.default())
    state.seed_if_empty()

    with db.session() as session:
        return {
            "instances": session.scalar(select(func.count()).select_from(CPInstance)) or 0,
            "nodes": session.scalar(select(func.count()).select_from(CPNode)) or 0,
            "provisioning_jobs": session.scalar(select(func.count()).select_from(CPProvisioningJob))
            or 0,
        }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Seed Baseliner control-plane data.")
    parser.add_argument(
        "--database-url",
        default=os.getenv("CONTROL_DATABASE_URL", "sqlite:///./control-plane.db"),
        help="SQLAlchemy database URL (defaults to CONTROL_DATABASE_URL).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear existing cp_* tables before seeding deterministic fixtures.",
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    counts = seed_database(database_url=args.database_url, reset=args.reset)
    print(
        "seed complete:"
        f" instances={counts['instances']}"
        f" nodes={counts['nodes']}"
        f" provisioning_jobs={counts['provisioning_jobs']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
