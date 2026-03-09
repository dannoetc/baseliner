import asyncio
import contextlib
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("leads-worker")
logging.basicConfig(level=os.getenv("LEAD_WORKER_LOG_LEVEL", "INFO").upper())

STATUS_LABELS: dict[str, str] = {
    "new": "New",
    "acknowledged": "Acknowledged",
    "qualified": "Qualified",
    "disqualified": "Not a fit",
    "won": "Closed won",
    "lost": "Closed lost",
}

ACTIONABLE_STATUSES: tuple[str, ...] = (
    "acknowledged",
    "qualified",
    "disqualified",
    "won",
    "lost",
)

PHONE_PATTERN = re.compile(r"^[0-9+().\-\s]+$")


def _csv_env(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status.title())


def _valid_phone(phone: str) -> bool:
    if not PHONE_PATTERN.match(phone):
        return False
    digits_only = re.sub(r"\D", "", phone)
    return 7 <= len(digits_only) <= 15


class Settings(BaseModel):
    data_file: str = Field(default=os.getenv("LEAD_WORKER_DATA_FILE", "/data/leads.ndjson"))
    state_file: str = Field(default=os.getenv("LEAD_WORKER_STATE_FILE", "/data/leads-state.json"))
    public_base_url: str = Field(
        default=os.getenv("LEAD_WORKER_PUBLIC_BASE_URL", "https://baselinerops.com")
    )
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
    graph_phone_field_name: str = Field(default=os.getenv("LEAD_WORKER_M365_PHONE_FIELD_NAME", ""))

    reminders_enabled: bool = Field(default=_bool_env("LEAD_WORKER_REMINDERS_ENABLED", True))
    reminder_interval_minutes: int = Field(
        default=int(os.getenv("LEAD_WORKER_REMINDER_INTERVAL_MINUTES", "120"))
    )
    reminder_max_count: int = Field(default=int(os.getenv("LEAD_WORKER_REMINDER_MAX_COUNT", "6")))
    reminder_poll_seconds: int = Field(
        default=int(os.getenv("LEAD_WORKER_REMINDER_POLL_SECONDS", "60"))
    )

    turnstile_secret_key: str = Field(default=os.getenv("LEAD_WORKER_TURNSTILE_SECRET_KEY", ""))
    turnstile_siteverify_url: str = Field(
        default=os.getenv(
            "LEAD_WORKER_TURNSTILE_SITEVERIFY_URL",
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        )
    )
    turnstile_expected_hostname: str = Field(
        default=os.getenv("LEAD_WORKER_TURNSTILE_EXPECTED_HOSTNAME", "")
    )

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

    @property
    def turnstile_enabled(self) -> bool:
        return bool(self.turnstile_secret_key)


settings = Settings()


class LeadPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fullName: str = Field(min_length=1, max_length=120)
    workEmail: str = Field(min_length=3, max_length=254)
    phone: str = Field(min_length=7, max_length=32)
    company: str = Field(min_length=1, max_length=120)
    fleetSize: str = Field(min_length=1, max_length=64)
    message: str = Field(default="", max_length=4000)
    source: str = Field(default="baselinerops.com", max_length=120)
    website: str | None = Field(default=None, max_length=120)
    captchaToken: str | None = Field(default=None, max_length=4096)

    def normalized(self, max_message_length: int) -> dict[str, str]:
        return {
            "fullName": self.fullName.strip(),
            "workEmail": self.workEmail.strip(),
            "phone": self.phone.strip(),
            "company": self.company.strip(),
            "fleetSize": self.fleetSize.strip(),
            "message": self.message.strip()[:max_message_length],
            "source": self.source.strip() or "baselinerops.com",
            "website": (self.website or "").strip(),
            "captchaToken": (self.captchaToken or "").strip(),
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


class LeadStateStore:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()

    @staticmethod
    def _default_state() -> dict[str, Any]:
        return {"version": 1, "leads": {}}

    def _read_sync(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._default_state()
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                parsed = json.load(handle)
            if not isinstance(parsed, dict) or "leads" not in parsed:
                return self._default_state()
            if not isinstance(parsed["leads"], dict):
                parsed["leads"] = {}
            return parsed
        except (json.JSONDecodeError, OSError):
            logger.exception("lead_state_read_failed path=%s", self.path)
            return self._default_state()

    def _write_sync(self, state: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        payload = json.dumps(state, separators=(",", ":"), ensure_ascii=True)
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(payload)
        tmp.replace(self.path)

    async def create(self, record: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            state = await asyncio.to_thread(self._read_sync)
            lead_id = secrets.token_urlsafe(9)
            action_token = secrets.token_urlsafe(24)
            submitted = record["submittedAtUtc"]
            entry = {
                "leadId": lead_id,
                "actionToken": action_token,
                "status": "new",
                "statusUpdatedAtUtc": submitted,
                "acknowledgedAtUtc": "",
                "reminderCount": 0,
                "lastReminderAtUtc": "",
                **record,
            }
            state["leads"][lead_id] = entry
            await asyncio.to_thread(self._write_sync, state)
            return dict(entry)

    async def get(self, lead_id: str) -> dict[str, Any] | None:
        async with self._lock:
            state = await asyncio.to_thread(self._read_sync)
            entry = state["leads"].get(lead_id)
            return dict(entry) if isinstance(entry, dict) else None

    async def set_status(
        self, lead_id: str, action_token: str, status: str
    ) -> tuple[dict[str, Any] | None, str | None, str | None]:
        async with self._lock:
            state = await asyncio.to_thread(self._read_sync)
            entry = state["leads"].get(lead_id)
            if not isinstance(entry, dict):
                return None, "not_found", None
            if action_token != entry.get("actionToken"):
                return None, "invalid_token", None

            previous_status = str(entry.get("status", "new"))
            if previous_status != status:
                now = _utc_now_iso()
                entry["status"] = status
                entry["statusUpdatedAtUtc"] = now
                if status != "new" and not entry.get("acknowledgedAtUtc"):
                    entry["acknowledgedAtUtc"] = now
                state["leads"][lead_id] = entry
                await asyncio.to_thread(self._write_sync, state)
            return dict(entry), None, previous_status

    async def due_reminders(self, interval_minutes: int, max_count: int) -> list[dict[str, Any]]:
        async with self._lock:
            state = await asyncio.to_thread(self._read_sync)
            now = datetime.now(timezone.utc)
            interval = timedelta(minutes=max(1, interval_minutes))
            due: list[dict[str, Any]] = []

            for entry in state["leads"].values():
                if not isinstance(entry, dict):
                    continue
                if entry.get("status") != "new":
                    continue

                reminder_count = int(entry.get("reminderCount") or 0)
                if reminder_count >= max(0, max_count):
                    continue

                anchor = _parse_utc(entry.get("lastReminderAtUtc")) or _parse_utc(
                    entry.get("submittedAtUtc")
                )
                if anchor is None:
                    continue
                if now - anchor >= interval:
                    due.append(dict(entry))

            return due

    async def mark_reminder_sent(self, lead_id: str) -> None:
        async with self._lock:
            state = await asyncio.to_thread(self._read_sync)
            entry = state["leads"].get(lead_id)
            if not isinstance(entry, dict):
                return
            entry["reminderCount"] = int(entry.get("reminderCount") or 0) + 1
            entry["lastReminderAtUtc"] = _utc_now_iso()
            state["leads"][lead_id] = entry
            await asyncio.to_thread(self._write_sync, state)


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


class TurnstileVerifier:
    async def verify(self, token: str, remote_ip: str) -> bool:
        if not settings.turnstile_enabled:
            return True
        if not token:
            return False

        payload = {
            "secret": settings.turnstile_secret_key,
            "response": token,
            "remoteip": remote_ip,
        }
        timeout = httpx.Timeout(8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(settings.turnstile_siteverify_url, data=payload)
            if response.is_error:
                logger.error(
                    "turnstile_verify_failed status=%s body=%s",
                    response.status_code,
                    response.text[:500],
                )
                return False
            body = response.json()

        if not bool(body.get("success")):
            logger.warning("turnstile_not_success errors=%s", body.get("error-codes"))
            return False

        expected_hostname = settings.turnstile_expected_hostname.strip().lower()
        if expected_hostname:
            response_hostname = str(body.get("hostname", "")).strip().lower()
            if response_hostname != expected_hostname:
                logger.warning(
                    "turnstile_hostname_mismatch expected=%s got=%s",
                    expected_hostname,
                    response_hostname,
                )
                return False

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
        phone_field = settings.graph_phone_field_name.strip()
        if phone_field and record.get("phone"):
            fields[phone_field] = record["phone"]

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
    async def push_new_lead(self, record: dict[str, Any]) -> bool:
        payload = self._build_payload(
            title="New Baseliner demo request",
            record=record,
            subtitle="Status: New",
            include_actions=True,
            reminder=False,
        )
        return await self._post_payload(payload)

    async def push_reminder(self, record: dict[str, Any], reminder_number: int) -> bool:
        payload = self._build_payload(
            title=f"Reminder #{reminder_number}: lead still unacknowledged",
            record=record,
            subtitle="Status: New",
            include_actions=True,
            reminder=True,
        )
        return await self._post_payload(payload)

    async def push_status_update(self, record: dict[str, Any], previous_status: str) -> bool:
        payload = self._build_payload(
            title=f"Lead status updated to {_status_label(record.get('status', 'new'))}",
            record=record,
            subtitle=f"Previous status: {_status_label(previous_status)}",
            include_actions=record.get("status") == "new",
            reminder=False,
        )
        return await self._post_payload(payload)

    def _status_action_url(self, lead_id: str, action_token: str, status: str) -> str:
        base = settings.public_base_url.rstrip("/")
        query = urlencode({"token": action_token, "set": status})
        return f"{base}/api/leads/{lead_id}/status?{query}"

    def _build_payload(
        self,
        *,
        title: str,
        record: dict[str, Any],
        subtitle: str,
        include_actions: bool,
        reminder: bool,
    ) -> dict[str, Any]:
        message_text = record.get("message") or "(none)"
        submitted = str(record.get("submittedAtUtc", ""))
        status = _status_label(str(record.get("status", "new")))

        facts = [
            {"title": "Name", "value": str(record.get("fullName", ""))},
            {"title": "Work Email", "value": str(record.get("workEmail", ""))},
            {"title": "Phone", "value": str(record.get("phone", ""))},
            {"title": "Company", "value": str(record.get("company", ""))},
            {"title": "Fleet", "value": str(record.get("fleetSize", ""))},
            {"title": "Source", "value": str(record.get("source", ""))},
            {"title": "Submitted (UTC)", "value": submitted},
            {"title": "Status", "value": status},
        ]

        body: list[dict[str, Any]] = [
            {
                "type": "TextBlock",
                "text": title,
                "weight": "Bolder",
                "size": "Medium",
                "color": "Attention" if reminder else "Default",
                "wrap": True,
            },
            {"type": "TextBlock", "text": subtitle, "isSubtle": True, "wrap": True},
            {"type": "FactSet", "facts": facts},
            {
                "type": "TextBlock",
                "text": f"Message: {message_text}",
                "wrap": True,
            },
        ]

        actions: list[dict[str, str]] = []
        if include_actions and record.get("leadId") and record.get("actionToken"):
            lead_id = str(record["leadId"])
            action_token = str(record["actionToken"])
            actions = [
                {
                    "type": "Action.OpenUrl",
                    "title": "Acknowledge",
                    "url": self._status_action_url(lead_id, action_token, "acknowledged"),
                },
                {
                    "type": "Action.OpenUrl",
                    "title": "Qualified",
                    "url": self._status_action_url(lead_id, action_token, "qualified"),
                },
                {
                    "type": "Action.OpenUrl",
                    "title": "Not a fit",
                    "url": self._status_action_url(lead_id, action_token, "disqualified"),
                },
                {
                    "type": "Action.OpenUrl",
                    "title": "Closed won",
                    "url": self._status_action_url(lead_id, action_token, "won"),
                },
            ]

        card_content: dict[str, Any] = {
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "type": "AdaptiveCard",
            "version": "1.5",
            "body": body,
        }
        if actions:
            card_content["actions"] = actions

        return {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "content": card_content,
                }
            ],
        }

    async def _post_payload(self, payload: dict[str, Any]) -> bool:
        if not settings.enable_teams_webhook or not settings.teams_webhook_url:
            return False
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


app = FastAPI(title="Baseliner Leads Worker", version="2.0.0")

if settings.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

store = LocalLeadStore(settings.data_file)
state_store = LeadStateStore(settings.state_file)
limiter = RateLimiter(settings.rate_limit_per_minute)
turnstile = TurnstileVerifier()
graph_sink = GraphListSink()
teams_sink = TeamsSink()


async def _reminder_loop() -> None:
    interval_seconds = max(10, settings.reminder_poll_seconds)
    while True:
        try:
            due = await state_store.due_reminders(
                interval_minutes=settings.reminder_interval_minutes,
                max_count=settings.reminder_max_count,
            )
            for entry in due:
                reminder_number = int(entry.get("reminderCount") or 0) + 1
                posted = await teams_sink.push_reminder(entry, reminder_number)
                if posted:
                    await state_store.mark_reminder_sent(str(entry.get("leadId", "")))
                    logger.info(
                        "lead_reminder_sent lead_id=%s reminder=%s",
                        entry.get("leadId"),
                        reminder_number,
                    )
        except Exception:
            logger.exception("lead_reminder_loop_error")

        await asyncio.sleep(interval_seconds)


@app.on_event("startup")
async def _on_startup() -> None:
    if settings.reminders_enabled and settings.enable_teams_webhook and settings.teams_webhook_url:
        app.state.reminder_task = asyncio.create_task(_reminder_loop())
        logger.info(
            "lead_reminders_enabled interval_minutes=%s max_count=%s poll_seconds=%s",
            settings.reminder_interval_minutes,
            settings.reminder_max_count,
            max(10, settings.reminder_poll_seconds),
        )


@app.on_event("shutdown")
async def _on_shutdown() -> None:
    task = getattr(app.state, "reminder_task", None)
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "ok": True,
        "graphEnabled": settings.graph_enabled,
        "teamsWebhookEnabled": settings.enable_teams_webhook and bool(settings.teams_webhook_url),
        "turnstileEnabled": settings.turnstile_enabled,
        "remindersEnabled": settings.reminders_enabled,
        "dataFile": settings.data_file,
        "stateFile": settings.state_file,
    }


def _status_page_html(
    *, title: str, message: str, lead: dict[str, Any] | None = None, token: str = ""
) -> str:
    controls_html = ""
    if lead and token:
        lead_id = escape(str(lead.get("leadId", "")))
        links: list[str] = []
        for status in ACTIONABLE_STATUSES:
            query = urlencode({"token": token, "set": status})
            href = f"/api/leads/{lead_id}/status?{query}"
            links.append(f'<a class="btn" href="{href}">{escape(_status_label(status))}</a>')
        controls_html = "<div class='controls'><h3>Set status</h3>" + "".join(links) + "</div>"

    return f"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Baseliner Lead Status</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }}
    .card {{ max-width: 760px; margin: 0 auto; background: #111827; border: 1px solid #1f2937; border-radius: 12px; padding: 24px; }}
    h1 {{ margin-top: 0; font-size: 1.6rem; }}
    p {{ line-height: 1.5; color: #cbd5e1; }}
    .controls {{ margin-top: 20px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
    .controls h3 {{ width: 100%; margin: 0 0 8px; font-size: 0.95rem; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.06em; }}
    .btn {{ text-decoration: none; color: #052e16; background: #86efac; border-radius: 999px; padding: 8px 14px; font-weight: 600; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>{escape(title)}</h1>
    <p>{escape(message)}</p>
    {controls_html}
  </div>
</body>
</html>
""".strip()


@app.get("/api/leads/{lead_id}/status", response_class=HTMLResponse)
async def manage_lead_status(
    lead_id: str,
    token: str = Query(..., min_length=8),
    set_status: str | None = Query(default=None, alias="set"),
) -> HTMLResponse:
    lead = await state_store.get(lead_id)
    if not lead:
        html = _status_page_html(
            title="Lead not found", message="This lead link is invalid or expired."
        )
        return HTMLResponse(content=html, status_code=404)

    if token != lead.get("actionToken"):
        html = _status_page_html(title="Access denied", message="This action link is not valid.")
        return HTMLResponse(content=html, status_code=403)

    if not set_status:
        html = _status_page_html(
            title=f"Lead: {lead.get('fullName', 'Unknown')}",
            message=f"Current status is {_status_label(str(lead.get('status', 'new')))}.",
            lead=lead,
            token=token,
        )
        return HTMLResponse(content=html, status_code=200)

    normalized = set_status.strip().lower()
    if normalized not in ACTIONABLE_STATUSES:
        html = _status_page_html(
            title="Unsupported status",
            message="Requested status value is not supported.",
            lead=lead,
            token=token,
        )
        return HTMLResponse(content=html, status_code=400)

    updated, error, previous_status = await state_store.set_status(lead_id, token, normalized)
    if error == "not_found" or not updated:
        html = _status_page_html(
            title="Lead not found", message="This lead link is invalid or expired."
        )
        return HTMLResponse(content=html, status_code=404)
    if error == "invalid_token":
        html = _status_page_html(title="Access denied", message="This action link is not valid.")
        return HTMLResponse(content=html, status_code=403)

    teams_ok = False
    try:
        teams_ok = await teams_sink.push_status_update(updated, previous_status or "new")
    except Exception:
        logger.exception("teams_status_update_exception")

    html = _status_page_html(
        title="Lead status updated",
        message=(
            f"Status is now {_status_label(str(updated.get('status', 'new')))} for "
            f"{updated.get('fullName', 'this lead')}."
        ),
        lead=updated,
        token=token,
    )

    logger.info(
        "lead_status_updated lead_id=%s from=%s to=%s teams=%s",
        lead_id,
        previous_status,
        updated.get("status"),
        teams_ok,
    )
    return HTMLResponse(content=html, status_code=200)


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
    if not _valid_phone(lead["phone"]):
        raise HTTPException(status_code=422, detail="Invalid phone.")

    if lead["website"]:
        return {"ok": True}

    if settings.turnstile_enabled:
        captcha_ok = await turnstile.verify(lead["captchaToken"], ip)
        if not captcha_ok:
            raise HTTPException(status_code=422, detail="Captcha verification failed.")

    base_record = {
        "submittedAtUtc": _utc_now_iso(),
        "fullName": lead["fullName"],
        "workEmail": lead["workEmail"],
        "phone": lead["phone"],
        "company": lead["company"],
        "fleetSize": lead["fleetSize"],
        "message": lead["message"],
        "source": lead["source"],
        "ip": ip,
        "userAgent": (request.headers.get("user-agent") or "")[:300],
    }

    lead_state = await state_store.create(base_record)

    persist_record = dict(base_record)
    persist_record["leadId"] = lead_state["leadId"]
    persist_record["status"] = lead_state["status"]
    await store.append(persist_record)

    graph_ok = False
    teams_ok = False
    try:
        graph_ok = await graph_sink.push(base_record)
    except Exception:
        logger.exception("graph_sync_exception")

    try:
        teams_ok = await teams_sink.push_new_lead(lead_state)
    except Exception:
        logger.exception("teams_sync_exception")

    logger.info(
        "lead_captured lead_id=%s email=%s company=%s graph=%s teams=%s",
        lead_state["leadId"],
        base_record["workEmail"],
        base_record["company"],
        graph_ok,
        teams_ok,
    )
    return {"ok": True}
