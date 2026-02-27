from __future__ import annotations

import json

from baseliner_server.db.models import FeedChannel
from baseliner_server.feed.build_bundle import _write_bundle_files


def test_write_bundle_files_updates_latest_meta(tmp_path) -> None:
    bundle = {
        "schema_version": 1,
        "feed_revision": "draft-20260227-210930",
        "published_at": "2026-02-27T21:09:30Z",
        "channel": "stable",
        "global_scripts": [],
        "global_software": [],
        "signature": {"alg": "ed25519", "sig": "test"},
    }
    bundle_path = _write_bundle_files(
        output_dir=tmp_path,
        channel=FeedChannel.stable,
        feed_revision="draft-20260227-210930",
        bundle=bundle,
    )
    latest_json_path = tmp_path / "stable" / "latest.json"
    latest_meta_path = tmp_path / "stable" / "latest.meta"

    assert bundle_path.exists()
    assert latest_json_path.exists()
    assert latest_meta_path.exists()
    assert latest_json_path.read_text(encoding="utf-8") == bundle_path.read_text(encoding="utf-8")
    assert json.loads(latest_meta_path.read_text(encoding="utf-8")) == {
        "feed_revision": "draft-20260227-210930",
        "published_at": "2026-02-27T21:09:30Z",
        "channel": "stable",
    }
