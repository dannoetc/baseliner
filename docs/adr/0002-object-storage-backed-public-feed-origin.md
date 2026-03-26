# Object-Storage-Backed Public Feed Origin

- Status: accepted
- Date: 2026-03-26
- Owners: engineering / ops

## Context

`feed.baseliner.online` was serving feed bundles from a host bind mount. In practice that drifted to a transient clean-worktree path, which made published feed state depend on which directory nginx happened to mount at runtime. Control-plane feed revisions could also be marked published without a durable object-store export path.

## Decision

- Publish feed revisions to Google Cloud Storage as the canonical artifact store.
- Keep the public URL contract stable at `https://feed.baseliner.online/feed/v1/...`.
- Serve `/feed/*` through nginx as a reverse proxy to the public GCS bucket origin.
- Keep `/agent/*` on the local host path for now until agent artifact publishing is migrated separately.
- Use ADC plus service-account impersonation for control-plane feed publishing instead of long-lived JSON keys.

## Consequences

- Public feed bundle availability no longer depends on a host-local worktree mount.
- Control-plane publishing now needs feed signing material plus GCS bucket/impersonation configuration.
- The bucket must allow public object reads for the published feed artifacts because nginx proxies to the public GCS origin.
- Agent artifact delivery is still a split architecture until `/agent/*` is migrated.

## Alternatives Considered

- Keep filesystem-backed feed delivery and tighten mount discipline.
- Serve feed artifacts directly from GCS without nginx.
- Add a custom authenticated proxy service in front of a private bucket.

## Revisit Trigger

- When agent artifact delivery is migrated to object storage.
- If public-bucket reads become unacceptable and a CDN or signed-origin path is introduced.
