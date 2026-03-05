import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("leads-worker")
logging.basicConfig(level=os.getenv("LEAD_WORKER_LOG_LEVEL", "INFO").upper())


def _csv_env(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Settings(BaseModel):
    data_file: str = Field(default=os.getenv("LEAD_WORKER_DATA_FILE", "/data/leads.ndjson"))
    allowed_origins: list[str] = Field(
        default_factory=lambda: _csv_env(
            "LEAD_WORKER_ALLOWED_ORIGINS", "https://baselinerops.com,https://www.baselinerops.com"
        )
    )
    rate_limit_per_minute: int = Field(
        default=int(os.getenv("LEAD_WORKER_RATE_LIMIT_PER_MINUTE", "20"))
    )
    max_message_length: int = Field(
        default=int(os.getenv("LEAD_WORKER_MAX_MESSAGE_LENGTH", "2000"))
    )
    enable_teams_webhook: bool = Field(
        default=_bool_env("LEAD_WORKER_TEAMS_WEBHOOK_ENABLED", False)
    )
    teams_webhook_url: str = Field(default=os.getenv("LEAD_WORKER_TEAMS_WEBHOOK_URL", ""))
    graph_tenant_id: str = Field(default=os.getenv("LEAD_WORKER_M365_TENANT_ID", ""))
    graph_client_id: str = Field(default=os.getenv("LEAD_WORKER_M365_CLIENT_ID", ""))
    graph_client_secret: str = Field(default=os.getenv("LEAD_WORKER_M365_CLIENT_SECRET", ""))
    graph_site_id: str = Field(default=os.getenv("LEAD_WORKER_M365_SITE_ID", ""))
    graph_list_id: str = Field(default=os.getenv("LEAD_WORKER_M365_LIST_ID", ""))

    @property
    def graph_enabled(self) -> bool:
        return all(
            [
                self.graph_tenant_id,
                self.graph_client_id,
                self.graph_client_secret,
                self.graph_site_id,
                self.graph_list_id,
            ]
        )


settings = Settings()


class LeadPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fullName: str = Field(min_length=1, max_length=120)
    workEmail: str = Field(min_length=3, max_length=254)
    company: str = Field(min_length=1, max_length=120)
    fleetSize: str = Field(min_length=1, max_length=64)
    message: str = Field(default="", max_length=4000)
    source: str = Field(default="baselinerops.com", max_length=120)
    website: str | None = Field(default=None, max_length=120)

    def normalized(self, max_message_length: int) -> dict[str, str]:
        return {
            "fullName": self.fullName.strip(),
            "workEmail": self.workEmail.strip(),
            "company": self.company.strip(),
            "fleetSize": self.fleetSize.strip(),
            "message": self.message.strip()[:max_message_length],
            "source": self.source.strip() or "baselinerops.com",
            "website": (self.website or "").strip(),
        }


class LocalLeadStore:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()

    async def append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, separators=(",", ":"), ensure_ascii=True)
        async with self._lock:
            await asyncio.to_thread(self._append_line, line)

    def _append_line(self, line: str) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


class RateLimiter:
    def __init__(self, max_per_minute: int) -> None:
        self.max_per_minute = max_per_minute
        self._requests: dict[str, list[float]] = {}
        self._lock = asyncio.Lock()

    async def allow(self, key: str) -> bool:
        now = time.time()
        cutoff = now - 60
        async with self._lock:
            entries = self._requests.setdefault(key, [])
            entries[:] = [stamp for stamp in entries if stamp > cutoff]
            if len(entries) >= self.max_per_minute:
                return False
            entries.append(now)
            return True


class GraphListSink:
    def __init__(self) -> None:
        self._token: str | None = None
        self._token_expires_at: datetime = datetime.now(timezone.utc)
        self._token_lock = asyncio.Lock()

    async def push(self, record: dict[str, Any]) -> bool:
        if not settings.graph_enabled:
            return False

        token = await self._access_token()
        url = (
            f"https://graph.microsoft.com/v1.0/sites/{settings.graph_site_id}"
            f"/lists/{settings.graph_list_id}/items"
        )
        fields = {
            "Title": record["fullName"],
            "WorkEmail": record["workEmail"],
            "Company": record["company"],
            "FleetSize": record["fleetSize"],
            "Message": record["message"],
            "Source": record["source"],
            "SubmittedAtUtc": record["submittedAtUtc"],
        }
        payload = {"fields": fields}
        timeout = httpx.Timeout(8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                url, headers={"Authorization": f"Bearer {token}"}, json=payload
            )
            if response.is_error:
                logger.error(
                    "graph_list_write_failed status=%s body=%s",
                    response.status_code,
                    response.text[:500],
                )
                return False
        return True

    async def _access_token(self) -> str:
        now = datetime.now(timezone.utc)
        if self._token and now < self._token_expires_at:
            return self._token

        async with self._token_lock:
            now = datetime.now(timezone.utc)
            if self._token and now < self._token_expires_at:
                return self._token

            token_url = (
                f"https://login.microsoftonline.com/{settings.graph_tenant_id}/oauth2/v2.0/token"
            )
            form_data = {
                "grant_type": "client_credentials",
                "client_id": settings.graph_client_id,
                "client_secret": settings.graph_client_secret,
                "scope": "https://graph.microsoft.com/.default",
            }
            timeout = httpx.Timeout(8.0)
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(token_url, data=form_data)
                response.raise_for_status()
                body = response.json()

            access_token = body.get("access_token")
            expires_in = int(body.get("expires_in", 3600))
            if not access_token:
                raise RuntimeError("Graph token response did not include access_token")

            self._token = access_token
            self._token_expires_at = datetime.now(timezone.utc) + timedelta(
                seconds=max(60, expires_in - 120)
            )
            return access_token


class TeamsSink:
    async def push(self, record: dict[str, Any]) -> bool:
        if not settings.enable_teams_webhook or not settings.teams_webhook_url:
            return False

        payload = {
            "title": "New Baseliner demo request",
            "text": (
                f"**{record['fullName']}** ({record['workEmail']}) from **{record['company']}**\n\n"
                f"Fleet: {record['fleetSize']}\n"
                f"Source: {record['source']}\n"
                f"Message: {record['message'] or '(none)'}"
            ),
        }
        timeout = httpx.Timeout(8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(settings.teams_webhook_url, json=payload)
            if response.is_error:
                logger.error(
                    "teams_webhook_failed status=%s body=%s",
                    response.status_code,
                    response.text[:500],
                )
                return False
        return True


app = FastAPI(title="Baseliner Leads Worker", version="1.0.0")

if settings.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

store = LocalLeadStore(settings.data_file)
limiter = RateLimiter(settings.rate_limit_per_minute)
graph_sink = GraphListSink()
teams_sink = TeamsSink()


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "ok": True,
        "graphEnabled": settings.graph_enabled,
        "teamsWebhookEnabled": settings.enable_teams_webhook and bool(settings.teams_webhook_url),
        "dataFile": settings.data_file,
    }


@app.post("/api/leads")
async def capture_lead(payload: LeadPayload, request: Request) -> dict[str, bool]:
    ip = (request.headers.get("x-forwarded-for", "") or "").split(",")[0].strip()
    if not ip and request.client:
        ip = request.client.host
    ip = ip or "unknown"

    if not await limiter.allow(ip):
        raise HTTPException(
            status_code=429, detail="Too many submissions. Please try again shortly."
        )

    lead = payload.normalized(settings.max_message_length)
    if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", lead["workEmail"]):
        raise HTTPException(status_code=422, detail="Invalid workEmail.")

    if lead["website"]:
        return {"ok": True}

    record = {
        "submittedAtUtc": datetime.now(timezone.utc).isoformat(),
        "fullName": lead["fullName"],
        "workEmail": lead["workEmail"],
        "company": lead["company"],
        "fleetSize": lead["fleetSize"],
        "message": lead["message"],
        "source": lead["source"],
        "ip": ip,
        "userAgent": (request.headers.get("user-agent") or "")[:300],
    }
    await store.append(record)

    graph_ok = False
    teams_ok = False
    try:
        graph_ok = await graph_sink.push(record)
    except Exception:
        logger.exception("graph_sync_exception")

    try:
        teams_ok = await teams_sink.push(record)
    except Exception:
        logger.exception("teams_sync_exception")

    logger.info(
        "lead_captured email=%s company=%s graph=%s teams=%s",
        record["workEmail"],
        record["company"],
        graph_ok,
        teams_ok,
    )
    return {"ok": True}
