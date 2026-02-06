from __future__ import annotations

import logging
import time

from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.feed_sync import sync_feed_once

logger = logging.getLogger(__name__)


def main() -> int:
    logger.info("baseliner feed sync worker starting")
    interval = max(30, int(settings.feed_sync_interval_seconds))
    while True:
        try:
            with SessionLocal() as db:
                sync_feed_once(db)
        except Exception:
            logger.exception("feed sync failed")
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
