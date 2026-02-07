from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from baseliner_server.core.config import settings

app = FastAPI(title="Baseliner Feed Publisher", version="1.0")


def _channel_dir(channel: str) -> Path:
    if channel not in {"stable", "beta"}:
        raise HTTPException(status_code=404, detail="Channel not found")
    return Path(settings.feed_data_dir) / channel


def _bundle_path(channel: str, revision: str) -> Path:
    return _channel_dir(channel) / f"{revision}.json"


def _latest_path(channel: str) -> Path:
    return _channel_dir(channel) / "latest.json"


def _read_bundle(path: Path) -> dict:
    if not path.exists():
        raise HTTPException(status_code=404, detail="Bundle not found")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail="Bundle is invalid JSON") from exc


@app.get("/feed/v1/{channel}/latest.json")
def get_latest_bundle(channel: str):
    path = _latest_path(channel)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Bundle not found")
    return FileResponse(path, media_type="application/json")


@app.get("/feed/v1/{channel}/{feed_revision}.json")
def get_bundle_revision(channel: str, feed_revision: str):
    path = _bundle_path(channel, feed_revision)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Bundle not found")
    return FileResponse(path, media_type="application/json")


@app.get("/feed/v1/{channel}/latest.meta")
def get_latest_meta(channel: str):
    path = _latest_path(channel)
    bundle = _read_bundle(path)
    payload = path.read_bytes()
    sha256 = hashlib.sha256(payload).hexdigest()
    return JSONResponse(
        {
            "feed_revision": bundle.get("feed_revision"),
            "published_at": bundle.get("published_at"),
            "channel": bundle.get("channel"),
            "sha256": sha256,
        }
    )
