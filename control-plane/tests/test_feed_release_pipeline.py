from __future__ import annotations

from baseliner_control_plane import main as main_module
from baseliner_control_plane.main import create_revision
from baseliner_control_plane.models import (
    CreateRevisionPayload,
    FeedRevisionVerifyResult,
)


def test_feed_release_pipeline_state_returns_stage_statuses(cp_state, monkeypatch) -> None:
    draft = create_revision(
        payload=CreateRevisionPayload(
            channel="beta",
            notes="release pipeline test",
            scripts=[],
            software=[],
        ),
        state=cp_state,
    )

    def _verify(*, channel: str, revision: str, published: bool) -> FeedRevisionVerifyResult:
        return FeedRevisionVerifyResult(
            revision=revision,
            channel=channel,  # type: ignore[arg-type]
            verified=published,
            latestRevision=revision if published else None,
            latestPublishedAt="2026-02-27T22:00:00Z" if published else None,
            sha256="abc123" if published else None,
            reason=None if published else "revision is not published",
        )

    monkeypatch.setattr(cp_state, "_verify_published_revision", _verify)

    status = cp_state.release_revision(
        draft.revision,
        actor="tester@local",
        force=True,
        reason="test override",
        environment="prod",
        include_frozen=False,
    )
    assert status.revision == draft.revision
    assert status.status == "released"
    stage_keys = {stage.key for stage in status.stages}
    assert stage_keys == {"preflight", "publish", "pointer_verify", "rollout"}


def test_feed_release_routes_are_registered() -> None:
    route_paths = [route.path for route in main_module.app.routes if hasattr(route, "path")]
    assert "/feed/revisions/{revision}/verify" in route_paths
    assert "/feed/releases/{revision}/status" in route_paths
    assert "/feed/revisions/{revision}/release" in route_paths


def test_feed_release_status_and_verify_state(cp_state, monkeypatch) -> None:
    revision = "rev-2025-02-08-01"

    monkeypatch.setattr(
        cp_state,
        "verify_revision_publisher",
        lambda rev: FeedRevisionVerifyResult(
            revision=rev,
            channel="stable",
            verified=True,
            latestRevision=rev,
            latestPublishedAt="2026-02-27T22:00:00Z",
            sha256="abc123",
            reason=None,
        ),
    )
    monkeypatch.setattr(
        cp_state,
        "_verify_published_revision",
        lambda *, channel, revision, published: FeedRevisionVerifyResult(
            revision=revision,
            channel=channel,  # type: ignore[arg-type]
            verified=published,
            latestRevision=revision if published else None,
            latestPublishedAt="2026-02-27T22:00:00Z" if published else None,
            sha256="abc123" if published else None,
            reason=None if published else "revision is not published",
        ),
    )

    verify_payload = cp_state.verify_revision_publisher(revision)
    assert verify_payload.verified is True
    status_payload = cp_state.feed_release_status(
        revision,
        environment="prod",
        include_frozen=False,
    )
    assert status_payload.revision == revision
    assert len(status_payload.stages) == 4
    assert status_payload.rollout.environment == "prod"
