from __future__ import annotations

import json
import os
import shlex
import sys
from base64 import b64encode
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import ip_address
from pathlib import Path
from re import sub
from shutil import which
from subprocess import CompletedProcess, TimeoutExpired, run
from tempfile import NamedTemporaryFile
from time import sleep
from typing import TypedDict, cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

_WINDOWS_NATIVE_EXECUTABLE_SUFFIXES = {
    ".bat",
    ".cmd",
    ".com",
    ".exe",
    ".ps1",
    ".py",
    ".pyw",
}


def _read_secret_env(name: str) -> str | None:
    raw_value = os.getenv(name)
    file_path = os.getenv(f"{name}_FILE")
    if raw_value is not None and file_path:
        raise RuntimeError(f"Set either {name} or {name}_FILE, not both")
    if raw_value is not None:
        stripped = raw_value.strip()
        return stripped or None
    if file_path:
        try:
            with open(file_path, encoding="utf-8") as handle:
                stripped = handle.read().strip()
                return stripped or None
        except OSError as exc:
            raise RuntimeError(f"Unable to read {name}_FILE at {file_path}: {exc}") from exc
    return None


def _resolve_script_interpreter(command: list[str]) -> list[str]:
    if os.name != "nt" or not command:
        return command

    executable = Path(command[0])
    if not executable.exists() or executable.suffix.lower() in _WINDOWS_NATIVE_EXECUTABLE_SUFFIXES:
        return command

    try:
        with executable.open("r", encoding="utf-8") as handle:
            first_line = handle.readline().strip()
    except OSError:
        return command

    if not first_line.startswith("#!"):
        return command

    interpreter_parts = shlex.split(first_line[2:].strip())
    if not interpreter_parts:
        return command
    if Path(interpreter_parts[0]).name.lower() == "env" and len(interpreter_parts) > 1:
        interpreter_parts = interpreter_parts[1:]
    if not interpreter_parts:
        return command

    interpreter_name = Path(interpreter_parts[0]).name.lower()
    interpreter: str | None
    if interpreter_name.startswith("python"):
        interpreter = sys.executable
    elif interpreter_name in {"bash", "sh"}:
        interpreter = _resolve_shell_executable(interpreter_name)
    else:
        interpreter = which(interpreter_parts[0]) or which(interpreter_name)
    if not interpreter:
        return command

    return [interpreter, str(executable), *command[1:]]


def _run_command(command: list[str], **kwargs) -> CompletedProcess[str]:
    return run(_resolve_script_interpreter(command), **kwargs)


def _resolve_shell_executable(name: str) -> str | None:
    if os.name == "nt" and name in {"bash", "sh"}:
        git_bash_candidates = (
            Path("C:/Program Files/Git/bin/bash.exe"),
            Path("C:/Program Files/Git/usr/bin/bash.exe"),
        )
        for candidate in git_bash_candidates:
            if candidate.exists():
                return str(candidate)

    resolved = which(name)
    if not resolved:
        return None
    resolved_path = Path(resolved)
    if os.name == "nt" and resolved_path.name.lower() == "bash.exe":
        if any(part.lower() == "system32" for part in resolved_path.parts):
            return None
    return resolved


@dataclass(frozen=True)
class ProvisionResult:
    ok: bool
    command: list[str]
    output: str
    error: str | None = None
    steps: list[dict[str, str]] | None = None
    database: dict[str, str | int | None] | None = None


@dataclass(frozen=True)
class ProvisioningProfile:
    name: str
    description: str
    api_replicas: int
    ui_replicas: int
    api_cpu_request: str
    api_memory_request: str
    api_cpu_limit: str
    api_memory_limit: str
    ui_cpu_request: str
    ui_memory_request: str
    ui_cpu_limit: str
    ui_memory_limit: str


class DatabaseProvisionResult(TypedDict):
    ok: bool
    error: str | None
    steps: list[dict[str, str]]
    created_database: bool
    created_role: bool


class DatabaseRollbackResult(TypedDict):
    steps: list[dict[str, str]]


PROVISIONING_PROFILES: dict[str, ProvisioningProfile] = {
    "standard": ProvisioningProfile(
        name="Standard",
        description="Balanced footprint for default customer tenants.",
        api_replicas=1,
        ui_replicas=1,
        api_cpu_request="250m",
        api_memory_request="512Mi",
        api_cpu_limit="750m",
        api_memory_limit="1Gi",
        ui_cpu_request="100m",
        ui_memory_request="128Mi",
        ui_cpu_limit="300m",
        ui_memory_limit="256Mi",
    ),
    "high-memory": ProvisioningProfile(
        name="High Memory",
        description="Higher memory for large policy/device inventories.",
        api_replicas=1,
        ui_replicas=1,
        api_cpu_request="500m",
        api_memory_request="1Gi",
        api_cpu_limit="1500m",
        api_memory_limit="2Gi",
        ui_cpu_request="150m",
        ui_memory_request="256Mi",
        ui_cpu_limit="500m",
        ui_memory_limit="512Mi",
    ),
    "high-throughput": ProvisioningProfile(
        name="High Throughput",
        description="Scaled replicas for heavier concurrent traffic.",
        api_replicas=2,
        ui_replicas=2,
        api_cpu_request="500m",
        api_memory_request="768Mi",
        api_cpu_limit="1500m",
        api_memory_limit="1536Mi",
        ui_cpu_request="150m",
        ui_memory_request="256Mi",
        ui_cpu_limit="500m",
        ui_memory_limit="512Mi",
    ),
}


@dataclass(frozen=True)
class ProvisioningExecutor:
    backend: str
    script_path: Path
    destroy_script_path: Path
    workdir: Path
    kubectl_path: str
    kubeconfig: str | None
    instance_namespace_prefix: str
    instance_image: str
    instance_image_stable: str
    instance_image_beta: str
    instance_image_pull_policy: str
    instance_ui_image: str
    instance_ui_image_stable: str
    instance_ui_image_beta: str
    instance_ui_image_pull_policy: str
    integration_worker_replicas: int
    integration_worker_cpu_request: str
    integration_worker_memory_request: str
    integration_worker_cpu_limit: str
    integration_worker_memory_limit: str
    instance_ingress_class: str
    k8s_dry_run_mode: str
    api_server: str | None
    registry_server: str | None
    registry_username: str | None
    registry_password: str | None
    registry_email: str | None
    image_pull_secret_name: str | None
    api_host_prefix: str
    route_root_to_api: bool
    verify_rollout_timeout_seconds: int
    verify_endpoints: bool
    verify_endpoint_retries: int
    verify_endpoint_delay_seconds: int
    command_timeout_seconds: int
    database_admin_url: str | None
    database_provision_enabled: bool
    database_rollback_on_failure: bool
    database_connect_timeout_seconds: int
    dns_upsert_hook: str
    dns_delete_hook: str
    dns_retry_attempts: int
    dns_retry_backoff_seconds: int
    dns_provider: str
    dns_cloudflare_api_token: str | None
    dns_cloudflare_zone_id: str | None
    dns_cloudflare_zone_name: str | None
    dns_record_type: str
    dns_target_ip: str | None
    dns_target_cname: str | None
    dns_proxied: bool
    dns_ttl: int
    readiness_policy: str
    readiness_envs: tuple[str, ...]

    @staticmethod
    def _instance_worker_specs(app_name: str) -> tuple[dict[str, str], ...]:
        return (
            {
                "component": "integration-worker",
                "deployment_name": f"{app_name}-integration-worker",
                "container_name": "integration-worker",
                "worker_selection": "integration",
            },
            {
                "component": "compliance-worker",
                "deployment_name": f"{app_name}-compliance-worker",
                "container_name": "compliance-worker",
                "worker_selection": "compliance",
            },
            {
                "component": "remediation-worker",
                "deployment_name": f"{app_name}-remediation-worker",
                "container_name": "remediation-worker",
                "worker_selection": "remediation",
            },
        )

    @classmethod
    def default(cls) -> "ProvisioningExecutor":
        repo_root = Path(__file__).resolve().parents[3]
        backend = os.getenv("CONTROL_PROVISION_BACKEND", "script").strip().lower()
        readiness_policy = (
            os.getenv("CONTROL_PROVISION_READINESS_POLICY", "prod_strict").strip().lower()
            or "prod_strict"
        )
        readiness_envs = tuple(
            item.strip().lower()
            for item in os.getenv("CONTROL_PROVISION_READINESS_ENVS", "prod").split(",")
            if item.strip()
        )
        return cls(
            backend=backend,
            script_path=repo_root / "tools" / "instance-ops" / "provision.sh",
            destroy_script_path=repo_root / "tools" / "instance-ops" / "destroy.sh",
            workdir=repo_root,
            kubectl_path=os.getenv("CONTROL_K8S_KUBECTL_PATH", "kubectl"),
            kubeconfig=os.getenv("CONTROL_K8S_KUBECONFIG") or None,
            instance_namespace_prefix=os.getenv("CONTROL_K8S_NAMESPACE_PREFIX", "baseliner"),
            instance_image=os.getenv(
                "CONTROL_K8S_INSTANCE_IMAGE", "ghcr.io/dannoetc/baseliner-api:main"
            ),
            instance_image_stable=(os.getenv("CONTROL_K8S_INSTANCE_IMAGE_STABLE") or "").strip(),
            instance_image_beta=(os.getenv("CONTROL_K8S_INSTANCE_IMAGE_BETA") or "").strip(),
            instance_image_pull_policy=os.getenv("CONTROL_K8S_IMAGE_PULL_POLICY", "IfNotPresent"),
            instance_ui_image=os.getenv(
                "CONTROL_K8S_UI_IMAGE", "ghcr.io/dannoetc/baseliner-ui:main"
            ),
            instance_ui_image_stable=(os.getenv("CONTROL_K8S_UI_IMAGE_STABLE") or "").strip(),
            instance_ui_image_beta=(os.getenv("CONTROL_K8S_UI_IMAGE_BETA") or "").strip(),
            instance_ui_image_pull_policy=os.getenv(
                "CONTROL_K8S_UI_IMAGE_PULL_POLICY", "IfNotPresent"
            ),
            integration_worker_replicas=max(
                1, int(os.getenv("CONTROL_K8S_INTEGRATION_WORKER_REPLICAS", "1") or "1")
            ),
            integration_worker_cpu_request=os.getenv(
                "CONTROL_K8S_INTEGRATION_WORKER_CPU_REQUEST", "100m"
            ),
            integration_worker_memory_request=os.getenv(
                "CONTROL_K8S_INTEGRATION_WORKER_MEMORY_REQUEST", "256Mi"
            ),
            integration_worker_cpu_limit=os.getenv(
                "CONTROL_K8S_INTEGRATION_WORKER_CPU_LIMIT", "500m"
            ),
            integration_worker_memory_limit=os.getenv(
                "CONTROL_K8S_INTEGRATION_WORKER_MEMORY_LIMIT", "512Mi"
            ),
            instance_ingress_class=os.getenv("CONTROL_K8S_INGRESS_CLASS", "nginx"),
            k8s_dry_run_mode=(
                os.getenv("CONTROL_K8S_DRY_RUN_MODE", "client").strip().lower() or "client"
            ),
            api_server=os.getenv("CONTROL_K8S_API_SERVER") or None,
            registry_server=os.getenv("CONTROL_K8S_REGISTRY_SERVER") or None,
            registry_username=_read_secret_env("CONTROL_K8S_REGISTRY_USERNAME"),
            registry_password=_read_secret_env("CONTROL_K8S_REGISTRY_PASSWORD"),
            registry_email=_read_secret_env("CONTROL_K8S_REGISTRY_EMAIL"),
            image_pull_secret_name=os.getenv("CONTROL_K8S_IMAGE_PULL_SECRET_NAME") or None,
            api_host_prefix=os.getenv("CONTROL_K8S_API_HOST_PREFIX", "api").strip() or "api",
            route_root_to_api=(
                os.getenv("CONTROL_K8S_ROUTE_ROOT_TO_API", "true").strip().lower()
                in {"1", "true", "yes", "on"}
            ),
            verify_rollout_timeout_seconds=max(
                10, int(os.getenv("CONTROL_K8S_VERIFY_ROLLOUT_TIMEOUT_SECONDS", "180") or "180")
            ),
            verify_endpoints=(
                (
                    os.getenv("CONTROL_PROVISION_VERIFY_ENDPOINTS")
                    or os.getenv("CONTROL_K8S_VERIFY_ENDPOINTS")
                    or "false"
                )
                .strip()
                .lower()
                in {"1", "true", "yes", "on"}
            ),
            verify_endpoint_retries=max(
                1, int(os.getenv("CONTROL_K8S_VERIFY_ENDPOINT_RETRIES", "12") or "12")
            ),
            verify_endpoint_delay_seconds=max(
                1, int(os.getenv("CONTROL_K8S_VERIFY_ENDPOINT_DELAY_SECONDS", "5") or "5")
            ),
            command_timeout_seconds=max(
                10, int(os.getenv("CONTROL_K8S_COMMAND_TIMEOUT_SECONDS", "300") or "300")
            ),
            database_admin_url=(
                _read_secret_env("CONTROL_K8S_DATABASE_ADMIN_URL")
                or _read_secret_env("CONTROL_DATABASE_URL")
                or None
            ),
            database_provision_enabled=(
                os.getenv("CONTROL_K8S_DATABASE_PROVISION", "true").strip().lower()
                in {"1", "true", "yes", "on"}
            ),
            database_rollback_on_failure=(
                os.getenv("CONTROL_K8S_DATABASE_ROLLBACK_ON_FAILURE", "true").strip().lower()
                in {"1", "true", "yes", "on"}
            ),
            database_connect_timeout_seconds=max(
                2, int(os.getenv("CONTROL_K8S_DATABASE_CONNECT_TIMEOUT_SECONDS", "8") or "8")
            ),
            dns_upsert_hook=(os.getenv("CONTROL_DNS_UPSERT_HOOK", "none").strip() or "none"),
            dns_delete_hook=(os.getenv("CONTROL_DNS_DELETE_HOOK", "none").strip() or "none"),
            dns_retry_attempts=max(1, int(os.getenv("CONTROL_DNS_RETRY_ATTEMPTS", "3") or "3")),
            dns_retry_backoff_seconds=max(
                1, int(os.getenv("CONTROL_DNS_RETRY_BACKOFF_SECONDS", "2") or "2")
            ),
            dns_provider=(os.getenv("CONTROL_DNS_PROVIDER", "none").strip().lower()),
            dns_cloudflare_api_token=_read_secret_env("CONTROL_DNS_CLOUDFLARE_API_TOKEN"),
            dns_cloudflare_zone_id=(os.getenv("CONTROL_DNS_CLOUDFLARE_ZONE_ID") or "").strip()
            or None,
            dns_cloudflare_zone_name=(os.getenv("CONTROL_DNS_CLOUDFLARE_ZONE_NAME") or "").strip()
            or None,
            dns_record_type=(os.getenv("CONTROL_DNS_RECORD_TYPE", "A").strip().upper() or "A"),
            dns_target_ip=(os.getenv("CONTROL_DNS_TARGET_IP") or "").strip() or None,
            dns_target_cname=(os.getenv("CONTROL_DNS_TARGET_CNAME") or "").strip() or None,
            dns_proxied=(
                os.getenv("CONTROL_DNS_PROXIED", "false").strip().lower()
                in {"1", "true", "yes", "on"}
            ),
            dns_ttl=max(60, int(os.getenv("CONTROL_DNS_TTL", "120") or "120")),
            readiness_policy=readiness_policy,
            readiness_envs=readiness_envs if readiness_envs else ("prod",),
        )

    @staticmethod
    def _step(name: str, status: str, message: str) -> dict[str, str]:
        return {
            "name": name,
            "status": status,
            "message": message,
            "timestamp": datetime.now(tz=UTC)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
        }

    def startup_preflight(self) -> None:
        if self.backend != "kubernetes":
            return

        env = os.environ.copy()
        temp_kubeconfig_path: str | None = None
        try:
            if self.kubeconfig:
                kubeconfig_path = Path(self.kubeconfig)
                if not kubeconfig_path.exists():
                    raise RuntimeError(
                        f"CONTROL_K8S_KUBECONFIG points to missing file: {self.kubeconfig}"
                    )
                if self.api_server:
                    temp_kubeconfig_path = self._rewrite_kubeconfig_server(
                        kubeconfig_path=self.kubeconfig, api_server=self.api_server
                    )
                    env["KUBECONFIG"] = temp_kubeconfig_path
                else:
                    env["KUBECONFIG"] = self.kubeconfig

            kubectl_cmd = [self.kubectl_path, "version", "--client=true"]
            kubectl_check = _run_command(
                kubectl_cmd,
                cwd=str(self.workdir),
                text=True,
                capture_output=True,
                check=False,
                env=env,
                timeout=self.command_timeout_seconds,
            )
            if kubectl_check.returncode != 0:
                error_blob = (kubectl_check.stderr or "").strip() or (
                    kubectl_check.stdout or ""
                ).strip()
                raise RuntimeError(
                    "kubectl preflight failed: "
                    f"{error_blob or f'exit code {kubectl_check.returncode}'}"
                )

            if self.database_provision_enabled:
                if not self.database_admin_url:
                    raise RuntimeError(
                        "CONTROL_K8S_DATABASE_ADMIN_URL is required when "
                        "CONTROL_K8S_DATABASE_PROVISION=true"
                    )
                admin_dsn = self._normalize_postgres_dsn(self.database_admin_url)
                with psycopg.connect(
                    admin_dsn, connect_timeout=self.database_connect_timeout_seconds
                ) as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT 1")
        except TimeoutExpired as exc:
            raise RuntimeError(
                f"kubernetes preflight timed out after {self.command_timeout_seconds}s"
            ) from exc
        except psycopg.Error as exc:
            raise RuntimeError(f"database admin preflight failed: {exc}") from exc
        finally:
            if temp_kubeconfig_path:
                Path(temp_kubeconfig_path).unlink(missing_ok=True)

    def _run_dns_hook(
        self, action: str, slug: str, host: str, api_host: str, hook: str
    ) -> tuple[bool, list[dict[str, str]], str | None]:
        step_name = "dns_upsert" if action == "upsert" else "dns_destroy"
        if self.dns_provider == "cloudflare":
            return self._run_cloudflare_dns(action=action, slug=slug, host=host, api_host=api_host)

        cleaned = hook.strip()
        if cleaned.lower() in {"", "none"}:
            return (
                True,
                [
                    self._step(
                        step_name,
                        "ok",
                        (
                            "dns managed externally; "
                            f"track desired host={host} api_host={api_host} action={action}"
                        ),
                    )
                ],
                None,
            )

        cmd = [
            *shlex.split(cleaned, posix=os.name != "nt"),
            "--action",
            action,
            "--slug",
            slug,
            "--host",
            host,
            "--api-host",
            api_host,
        ]
        steps: list[dict[str, str]] = []
        last_error: str | None = None
        for attempt in range(1, self.dns_retry_attempts + 1):
            proc = _run_command(
                cmd,
                cwd=str(self.workdir),
                text=True,
                capture_output=True,
                check=False,
                timeout=self.command_timeout_seconds,
            )
            if proc.returncode == 0:
                detail = f"dns {action} hook succeeded"
                if attempt > 1:
                    detail = f"{detail} (attempt {attempt})"
                steps.append(self._step(step_name, "ok", detail))
                return True, steps, None
            stderr = (proc.stderr or "").strip()
            stdout = (proc.stdout or "").strip()
            last_error = stderr or stdout or f"hook exited with code {proc.returncode}"
            if attempt < self.dns_retry_attempts:
                steps.append(
                    self._step(
                        step_name,
                        "running",
                        f"dns {action} hook attempt {attempt} failed; retrying in {self.dns_retry_backoff_seconds}s",
                    )
                )
                sleep(self.dns_retry_backoff_seconds)
            else:
                steps.append(
                    self._step(
                        step_name,
                        "error",
                        f"dns {action} hook failed after {attempt} attempts: {last_error}",
                    )
                )
                return False, steps, last_error

        return False, steps, last_error or "dns hook failed"

    @staticmethod
    def _normalize_environment(environment: str | None) -> str:
        normalized = (environment or "").strip().lower()
        if normalized in {"prod", "production", "live"}:
            return "prod"
        if normalized in {"dev", "development", "staging", "stage", "test"}:
            return "dev"
        return normalized or "prod"

    def _strict_readiness_gate(self, environment: str | None) -> bool:
        if environment is None:
            return False
        policy = self.readiness_policy
        if policy in {"strict_all", "all_strict"}:
            return True
        if policy in {"soft", "warn", "none"}:
            return False
        normalized_environment = self._normalize_environment(environment)
        return normalized_environment in set(self.readiness_envs)

    def _run_cloudflare_dns(
        self, action: str, slug: str, host: str, api_host: str
    ) -> tuple[bool, list[dict[str, str]], str | None]:
        step_name = "dns_upsert" if action == "upsert" else "dns_destroy"
        if not self.dns_cloudflare_api_token:
            return (
                False,
                [self._step(step_name, "error", "missing CONTROL_DNS_CLOUDFLARE_API_TOKEN")],
                ("missing cloudflare api token"),
            )
        record_type = self.dns_record_type
        if record_type not in {"A", "CNAME"}:
            return (
                False,
                [self._step(step_name, "error", f"unsupported dns record type {record_type}")],
                (f"unsupported dns record type {record_type}"),
            )
        if record_type == "A":
            if not self.dns_target_ip:
                return (
                    False,
                    [self._step(step_name, "error", "missing CONTROL_DNS_TARGET_IP")],
                    ("missing dns target ip"),
                )
            try:
                ip_address(self.dns_target_ip)
            except ValueError as exc:
                return (
                    False,
                    [self._step(step_name, "error", f"invalid CONTROL_DNS_TARGET_IP: {exc}")],
                    (f"invalid dns target ip: {exc}"),
                )
            content = self.dns_target_ip
        else:
            if not self.dns_target_cname:
                return (
                    False,
                    [self._step(step_name, "error", "missing CONTROL_DNS_TARGET_CNAME")],
                    ("missing dns target cname"),
                )
            content = self.dns_target_cname.rstrip(".")

        try:
            zone_id = self._cloudflare_zone_id_for_host(host)
            for name in (host, api_host):
                if action == "upsert":
                    self._cloudflare_upsert_record(
                        zone_id=zone_id,
                        name=name,
                        record_type=record_type,
                        content=content,
                    )
                else:
                    self._cloudflare_delete_record(
                        zone_id=zone_id, name=name, record_type=record_type
                    )
            return (
                True,
                [
                    self._step(
                        step_name, "ok", f"cloudflare {action} complete for {host}, {api_host}"
                    )
                ],
                None,
            )
        except RuntimeError as exc:
            return (
                False,
                [self._step(step_name, "error", f"cloudflare {action} failed: {exc}")],
                str(exc),
            )

    def _cloudflare_zone_name_for_host(self, host: str) -> str:
        if self.dns_cloudflare_zone_name:
            return self.dns_cloudflare_zone_name
        parts = host.split(".")
        if len(parts) >= 2:
            return ".".join(parts[-2:])
        return host

    def _cloudflare_zone_id_for_host(self, host: str) -> str:
        if self.dns_cloudflare_zone_id:
            return self.dns_cloudflare_zone_id
        zone_name = self._cloudflare_zone_name_for_host(host)
        payload = self._cloudflare_request(
            "GET", f"/zones?{urlencode({'name': zone_name, 'status': 'active'})}"
        )
        result = payload.get("result")
        if not isinstance(result, list) or not result:
            raise RuntimeError(f"cloudflare zone not found for host={host} zone={zone_name}")
        zone_id = result[0].get("id")
        if not isinstance(zone_id, str) or not zone_id:
            raise RuntimeError("cloudflare zone lookup returned invalid id")
        return zone_id

    def _cloudflare_request(
        self, method: str, path: str, body: dict[str, object] | None = None
    ) -> dict[str, object]:
        if not self.dns_cloudflare_api_token:
            raise RuntimeError("cloudflare token not configured")
        url = f"https://api.cloudflare.com/client/v4{path}"
        payload_bytes: bytes | None = None
        headers = {
            "Authorization": f"Bearer {self.dns_cloudflare_api_token}",
            "Content-Type": "application/json",
        }
        if body is not None:
            payload_bytes = json.dumps(body).encode("utf-8")
        request = Request(url=url, method=method, data=payload_bytes, headers=headers)
        try:
            with urlopen(request, timeout=self.command_timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"cloudflare http {exc.code}: {detail or exc.reason}") from exc
        except URLError as exc:
            raise RuntimeError(f"cloudflare request failed: {exc.reason}") from exc
        payload = cast(dict[str, object], json.loads(raw or "{}"))
        if payload.get("success") is not True:
            errors = payload.get("errors")
            raise RuntimeError(f"cloudflare api error: {errors}")
        return payload

    def _cloudflare_find_record_id(self, zone_id: str, name: str, record_type: str) -> str | None:
        payload = self._cloudflare_request(
            "GET", f"/zones/{zone_id}/dns_records?{urlencode({'type': record_type, 'name': name})}"
        )
        result = payload.get("result")
        if not isinstance(result, list) or not result:
            return None
        record_id = result[0].get("id")
        if isinstance(record_id, str) and record_id:
            return record_id
        return None

    def _cloudflare_upsert_record(
        self, zone_id: str, name: str, record_type: str, content: str
    ) -> None:
        body: dict[str, object] = {
            "type": record_type,
            "name": name,
            "content": content,
            "ttl": self.dns_ttl,
            "proxied": self.dns_proxied,
        }
        record_id = self._cloudflare_find_record_id(zone_id, name, record_type)
        if record_id:
            self._cloudflare_request("PUT", f"/zones/{zone_id}/dns_records/{record_id}", body=body)
            return
        self._cloudflare_request("POST", f"/zones/{zone_id}/dns_records", body=body)

    def _cloudflare_delete_record(self, zone_id: str, name: str, record_type: str) -> None:
        record_id = self._cloudflare_find_record_id(zone_id, name, record_type)
        if not record_id:
            return
        self._cloudflare_request("DELETE", f"/zones/{zone_id}/dns_records/{record_id}")

    def provision(
        self,
        slug: str,
        base_url: str,
        dry_run: bool,
        channel: str,
        environment: str | None = None,
        profile: str = "standard",
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ) -> ProvisionResult:
        if self.backend == "kubernetes":
            return self._provision_kubernetes(
                slug=slug,
                base_url=base_url,
                dry_run=dry_run,
                channel=channel,
                environment=environment,
                profile=profile,
                api_image_override=api_image_override,
                ui_image_override=ui_image_override,
            )
        return self._provision_script(slug=slug, base_url=base_url, dry_run=dry_run)

    def destroy(
        self,
        slug: str,
        base_url: str,
        keep_data: bool,
        keep_database: bool = False,
        keep_dns: bool = False,
    ) -> ProvisionResult:
        if self.backend == "kubernetes":
            return self._destroy_kubernetes(
                slug=slug,
                base_url=base_url,
                keep_data=keep_data,
                keep_database=keep_database,
                keep_dns=keep_dns,
            )
        return self._destroy_script(slug=slug, base_url=base_url, keep_data=keep_data)

    def refresh_instance_release(
        self,
        *,
        slug: str,
        channel: str,
        environment: str | None = None,
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
        verify_rollout: bool = True,
    ) -> ProvisionResult:
        if self.backend != "kubernetes":
            message = "image refresh skipped because provisioning backend is not kubernetes"
            return ProvisionResult(
                ok=True,
                command=[],
                output=message,
                steps=[self._step("refresh_images", "ok", message)],
            )

        namespace = self._namespace_for_slug(slug)
        app_name = f"baseliner-{slug}"[:63].rstrip("-")
        api_deployment_name = f"{app_name}-api"
        ui_deployment_name = f"{app_name}-ui"
        worker_specs = self._instance_worker_specs(app_name)
        api_image, ui_image = self._resolve_images_for_channel(
            channel=channel,
            api_image_override=api_image_override,
            ui_image_override=ui_image_override,
        )
        steps: list[dict[str, str]] = [
            self._step(
                "refresh_images",
                "running",
                (
                    f"namespace={namespace} channel={channel} "
                    f"api_image={api_image} ui_image={ui_image}"
                ),
            )
        ]
        output_lines: list[str] = []
        env = os.environ.copy()
        temp_kubeconfig_path: str | None = None
        if self.kubeconfig:
            if self.api_server:
                temp_kubeconfig_path = self._rewrite_kubeconfig_server(
                    kubeconfig_path=self.kubeconfig,
                    api_server=self.api_server,
                )
                env["KUBECONFIG"] = temp_kubeconfig_path
                steps.append(
                    self._step(
                        "kubeconfig",
                        "ok",
                        f"using kubeconfig {self.kubeconfig} (server={self.api_server})",
                    )
                )
            else:
                env["KUBECONFIG"] = self.kubeconfig
                steps.append(self._step("kubeconfig", "ok", f"using kubeconfig {self.kubeconfig}"))

        set_api_cmd = [
            self.kubectl_path,
            "-n",
            namespace,
            "set",
            "image",
            f"deployment/{api_deployment_name}",
            f"api={api_image}",
        ]
        apply_worker_cmd = [
            self.kubectl_path,
            "apply",
            "-f",
            "-",
        ]
        set_ui_cmd = [
            self.kubectl_path,
            "-n",
            namespace,
            "set",
            "image",
            f"deployment/{ui_deployment_name}",
            f"ui={ui_image}",
        ]
        rollout_api_cmd = [
            self.kubectl_path,
            "-n",
            namespace,
            "rollout",
            "status",
            f"deployment/{api_deployment_name}",
            f"--timeout={self.verify_rollout_timeout_seconds}s",
        ]
        rollout_ui_cmd = [
            self.kubectl_path,
            "-n",
            namespace,
            "rollout",
            "status",
            f"deployment/{ui_deployment_name}",
            f"--timeout={self.verify_rollout_timeout_seconds}s",
        ]

        try:
            commands: list[tuple[list[str], str, str | None]] = []
            last_command = set_api_cmd
            worker_manifest = self._render_worker_manifests(
                namespace=namespace,
                slug=slug,
                image=api_image,
            )
            commands.append((apply_worker_cmd, "apply worker deployments", worker_manifest))
            commands.append((set_api_cmd, "set api image", None))
            commands.append((set_ui_cmd, "set ui image", None))
            for worker_spec in worker_specs:
                commands.append(
                    (
                        [
                            self.kubectl_path,
                            "-n",
                            namespace,
                            "set",
                            "image",
                            f"deployment/{worker_spec['deployment_name']}",
                            f"{worker_spec['container_name']}={api_image}",
                        ],
                        f"set {worker_spec['component']} image",
                        None,
                    )
                )
            if verify_rollout:
                commands.append((rollout_api_cmd, "wait api rollout", None))
                commands.append((rollout_ui_cmd, "wait ui rollout", None))
                for worker_spec in worker_specs:
                    commands.append(
                        (
                            [
                                self.kubectl_path,
                                "-n",
                                namespace,
                                "rollout",
                                "status",
                                f"deployment/{worker_spec['deployment_name']}",
                                f"--timeout={self.verify_rollout_timeout_seconds}s",
                            ],
                            f"wait {worker_spec['component']} rollout",
                            None,
                        )
                    )

            for command, label, payload in commands:
                last_command = command
                proc = _run_command(
                    command,
                    cwd=str(self.workdir),
                    text=True,
                    capture_output=True,
                    check=False,
                    env=env,
                    input=payload,
                    timeout=self.command_timeout_seconds,
                )
                stdout = (proc.stdout or "").strip()
                stderr = (proc.stderr or "").strip()
                if stdout:
                    output_lines.append(stdout)
                if proc.returncode != 0:
                    error_blob = (
                        stderr or stdout or f"command failed with exit code {proc.returncode}"
                    )
                    steps.append(self._step("refresh_images", "error", f"{label}: {error_blob}"))
                    return ProvisionResult(
                        ok=False,
                        command=command,
                        output="\n".join(output_lines),
                        error=error_blob,
                        steps=steps,
                    )
                steps.append(self._step("refresh_images", "ok", f"{label} complete"))
            if not verify_rollout:
                steps.append(
                    self._step(
                        "refresh_images",
                        "ok",
                        "rollout verification skipped (async trigger mode)",
                    )
                )
        except TimeoutExpired:
            timeout_error = f"image refresh timed out after {self.command_timeout_seconds}s"
            steps.append(self._step("refresh_images", "error", timeout_error))
            return ProvisionResult(
                ok=False,
                command=last_command,
                output="\n".join(output_lines),
                error=timeout_error,
                steps=steps,
            )
        finally:
            if temp_kubeconfig_path:
                Path(temp_kubeconfig_path).unlink(missing_ok=True)

        if verify_rollout and self._strict_readiness_gate(environment):
            steps.append(
                self._step(
                    "readiness_gate",
                    "ok",
                    "strict readiness enabled for environment; rollout verification complete",
                )
            )

        return ProvisionResult(
            ok=True,
            command=last_command,
            output="\n".join(output_lines),
            steps=steps,
        )

    def _provision_script(self, slug: str, base_url: str, dry_run: bool) -> ProvisionResult:
        cmd = [str(self.script_path), "--slug", slug, "--base-url", base_url]
        if dry_run:
            cmd.append("--skip-up")
        steps: list[dict[str, str]] = [
            self._step("prepare", "ok", f"slug={slug} base_url={base_url}")
        ]

        dry_run_mode = os.getenv("CONTROL_PROVISION_DRY_RUN_MODE", "simulate").strip().lower()
        if dry_run and dry_run_mode != "script":
            steps.append(
                self._step(
                    "dry_run", "ok", "simulated provisioning dry-run (script execution disabled)"
                )
            )
            return ProvisionResult(
                ok=True,
                command=cmd,
                output="simulated provisioning dry-run (script execution disabled)",
                steps=steps,
            )

        if not self.script_path.exists():
            steps.append(
                self._step("validate", "error", f"missing provision script: {self.script_path}")
            )
            return ProvisionResult(
                ok=False,
                command=cmd,
                output="",
                error=f"provision script not found: {self.script_path}",
                steps=steps,
            )

        steps.append(self._step("execute_provision", "running", "running provision script"))
        proc: CompletedProcess[str] = _run_command(
            cmd,
            cwd=str(self.workdir),
            text=True,
            capture_output=True,
            check=False,
        )
        output = (proc.stdout or "").strip()
        if proc.returncode == 0:
            steps.append(self._step("execute_provision", "ok", "provision script completed"))
            return ProvisionResult(ok=True, command=cmd, output=output, steps=steps)

        error_blob = (proc.stderr or "").strip()
        steps.append(
            self._step(
                "execute_provision",
                "error",
                error_blob or f"provisioning failed with exit code {proc.returncode}",
            )
        )

        rollback_mode = os.getenv("CONTROL_PROVISION_ROLLBACK_HOOK", "none").strip().lower()
        if rollback_mode == "destroy-keep-data" and not dry_run:
            rollback_cmd = [str(self.destroy_script_path), "--slug", slug, "--keep-data", "--yes"]
            if self.destroy_script_path.exists():
                steps.append(
                    self._step("rollback", "running", "running rollback destroy --keep-data")
                )
                rollback = _run_command(
                    rollback_cmd,
                    cwd=str(self.workdir),
                    text=True,
                    capture_output=True,
                    check=False,
                )
                if rollback.returncode == 0:
                    steps.append(self._step("rollback", "ok", "rollback completed"))
                else:
                    rollback_err = (rollback.stderr or "").strip()
                    steps.append(
                        self._step(
                            "rollback",
                            "error",
                            rollback_err or f"rollback failed with exit code {rollback.returncode}",
                        )
                    )
            else:
                steps.append(
                    self._step(
                        "rollback", "error", f"missing rollback script: {self.destroy_script_path}"
                    )
                )

        return ProvisionResult(
            ok=False,
            command=cmd,
            output=output,
            error=error_blob or f"provisioning failed with exit code {proc.returncode}",
            steps=steps,
        )

    def _destroy_script(self, slug: str, base_url: str, keep_data: bool) -> ProvisionResult:
        cmd = [str(self.destroy_script_path), "--slug", slug, "--yes"]
        if keep_data:
            cmd.append("--keep-data")
        steps: list[dict[str, str]] = [
            self._step("prepare", "ok", f"slug={slug} base_url={base_url} keep_data={keep_data}")
        ]
        if not self.destroy_script_path.exists():
            steps.append(
                self._step(
                    "validate", "error", f"missing destroy script: {self.destroy_script_path}"
                )
            )
            return ProvisionResult(
                ok=False,
                command=cmd,
                output="",
                error=f"destroy script not found: {self.destroy_script_path}",
                steps=steps,
            )

        steps.append(self._step("execute_destroy", "running", "running destroy script"))
        proc: CompletedProcess[str] = _run_command(
            cmd,
            cwd=str(self.workdir),
            text=True,
            capture_output=True,
            check=False,
        )
        output = (proc.stdout or "").strip()
        if proc.returncode == 0:
            steps.append(self._step("execute_destroy", "ok", "destroy script completed"))
            return ProvisionResult(ok=True, command=cmd, output=output, steps=steps)
        error_blob = (proc.stderr or "").strip()
        steps.append(
            self._step(
                "execute_destroy",
                "error",
                error_blob or f"destroy failed with exit code {proc.returncode}",
            )
        )
        return ProvisionResult(
            ok=False,
            command=cmd,
            output=output,
            error=error_blob or f"destroy failed with exit code {proc.returncode}",
            steps=steps,
        )

    def _provision_kubernetes(
        self,
        slug: str,
        base_url: str,
        dry_run: bool,
        channel: str,
        environment: str | None = None,
        profile: str = "standard",
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ) -> ProvisionResult:
        namespace = self._namespace_for_slug(slug)
        host = base_url.replace("https://", "").replace("http://", "").split("/", 1)[0]
        api_host = self._api_host_for_slug(slug=slug, tenant_host=host)
        api_image, ui_image = self._resolve_images_for_channel(
            channel=channel,
            api_image_override=api_image_override,
            ui_image_override=ui_image_override,
        )
        cmd = [self.kubectl_path, "apply", "-f", "-"]
        if dry_run:
            dry_run_mode = (
                self.k8s_dry_run_mode if self.k8s_dry_run_mode in {"client", "server"} else "client"
            )
            cmd.extend([f"--dry-run={dry_run_mode}"])
        steps: list[dict[str, str]] = [
            self._step(
                "prepare",
                "ok",
                (
                    "backend=kubernetes "
                    f"namespace={namespace} host={host} api_host={api_host} "
                    f"channel={channel} profile={profile} "
                    f"api_image={api_image} ui_image={ui_image}"
                ),
            )
        ]
        strict_gate = self._strict_readiness_gate(environment)
        steps.append(
            self._step(
                "readiness_gate",
                "running",
                (
                    f"policy={self.readiness_policy} env={self._normalize_environment(environment)} "
                    f"strict={'true' if strict_gate else 'false'}"
                ),
            )
        )

        database_url = self._database_url_for_slug(slug)
        if not database_url:
            steps.append(
                self._step(
                    "validate",
                    "error",
                    "missing CONTROL_K8S_DATABASE_URL_TEMPLATE (use {slug} placeholder)",
                )
            )
            return ProvisionResult(
                ok=False,
                command=cmd,
                output="",
                error="CONTROL_K8S_DATABASE_URL_TEMPLATE is required for kubernetes backend",
                steps=steps,
            )
        database_target = self._database_target_from_url(database_url)
        if database_target is None:
            steps.append(
                self._step(
                    "database_validate",
                    "error",
                    "database URL must include host and database name",
                )
            )
            return ProvisionResult(
                ok=False,
                command=cmd,
                output="",
                error="invalid tenant DATABASE_URL target for provisioning",
                steps=steps,
            )

        created_database = False
        created_role = False
        if dry_run:
            steps.append(
                self._step(
                    "database_provision",
                    "ok",
                    (
                        "dry-run: skipped database create "
                        f"database={database_target['database_name']} user={database_target['database_user']}"
                    ),
                )
            )
        elif self.database_provision_enabled:
            db_result = self._ensure_postgres_database(
                tenant_database_url=database_url, database_target=database_target
            )
            created_database = db_result["created_database"]
            created_role = db_result["created_role"]
            steps.extend(db_result["steps"])
            if not db_result["ok"]:
                return ProvisionResult(
                    ok=False,
                    command=cmd,
                    output="",
                    error=db_result["error"],
                    steps=steps,
                    database=database_target,
                )
        else:
            steps.append(
                self._step(
                    "database_provision",
                    "ok",
                    "database provisioning disabled (CONTROL_K8S_DATABASE_PROVISION=false)",
                )
            )

        rendered = self._render_k8s_manifests(
            namespace=namespace,
            host=host,
            api_host=api_host,
            slug=slug,
            profile=profile,
            database_url=database_url,
            api_image=api_image,
            ui_image=ui_image,
        )
        app_name = f"baseliner-{slug}"[:63].rstrip("-")
        api_deployment_name = f"{app_name}-api"
        ui_deployment_name = f"{app_name}-ui"

        env = os.environ.copy()
        temp_kubeconfig_path: str | None = None
        if self.kubeconfig:
            if self.api_server:
                temp_kubeconfig_path = self._rewrite_kubeconfig_server(
                    kubeconfig_path=self.kubeconfig,
                    api_server=self.api_server,
                )
                env["KUBECONFIG"] = temp_kubeconfig_path
                steps.append(
                    self._step(
                        "kubeconfig",
                        "ok",
                        f"using kubeconfig {self.kubeconfig} (server={self.api_server})",
                    )
                )
            else:
                env["KUBECONFIG"] = self.kubeconfig
                steps.append(self._step("kubeconfig", "ok", f"using kubeconfig {self.kubeconfig}"))

        steps.append(self._step("apply", "running", "applying kubernetes resources"))
        proc: CompletedProcess[str]
        try:
            proc = _run_command(
                cmd,
                cwd=str(self.workdir),
                text=True,
                capture_output=True,
                check=False,
                input=rendered,
                env=env,
                timeout=self.command_timeout_seconds,
            )
            output = (proc.stdout or "").strip()
            if proc.returncode == 0:
                steps.append(self._step("apply", "ok", "kubernetes resources applied"))
                if not dry_run:
                    dns_ok, dns_steps, dns_error = self._run_dns_hook(
                        action="upsert",
                        slug=slug,
                        host=host,
                        api_host=api_host,
                        hook=self.dns_upsert_hook,
                    )
                    steps.extend(dns_steps)
                    if not dns_ok:
                        if strict_gate:
                            steps.append(
                                self._step(
                                    "readiness_gate",
                                    "error",
                                    "strict readiness gate failed: dns upsert did not succeed",
                                )
                            )
                            if self.database_rollback_on_failure and created_database:
                                rollback = self._rollback_postgres_database(
                                    tenant_database_url=database_url,
                                    database_target=database_target,
                                    drop_role=created_role,
                                )
                                steps.extend(rollback["steps"])
                            return ProvisionResult(
                                ok=False,
                                command=cmd,
                                output=output,
                                error=dns_error or "dns upsert failed",
                                steps=steps,
                                database=database_target,
                            )
                        steps.append(
                            self._step(
                                "readiness_gate",
                                "ok",
                                "non-strict readiness gate: continuing despite dns upsert failure",
                            )
                        )
                    verify = self._verify_kubernetes_release(
                        namespace=namespace,
                        api_deployment_name=api_deployment_name,
                        worker_deployment_names=tuple(
                            spec["deployment_name"]
                            for spec in self._instance_worker_specs(app_name)
                        ),
                        ui_deployment_name=ui_deployment_name,
                        host=host,
                        api_host=api_host,
                        env=env,
                        strict_gate=strict_gate,
                    )
                    steps.extend(verify.steps or [])
                    verify_output = (verify.output or "").strip()
                    if verify_output:
                        output = "\n".join([line for line in [output, verify_output] if line])
                    if not verify.ok:
                        steps.append(
                            self._step(
                                "readiness_gate",
                                "error",
                                "strict readiness gate failed during rollout/endpoint verification",
                            )
                        )
                        if self.database_rollback_on_failure and created_database:
                            rollback = self._rollback_postgres_database(
                                tenant_database_url=database_url,
                                database_target=database_target,
                                drop_role=created_role,
                            )
                            steps.extend(rollback["steps"])
                        return ProvisionResult(
                            ok=False,
                            command=verify.command,
                            output=output,
                            error=verify.error or "kubernetes post-apply verification failed",
                            steps=steps,
                            database=database_target,
                        )
                    steps.append(
                        self._step(
                            "readiness_gate",
                            "ok",
                            "readiness checks satisfied for provisioning completion",
                        )
                    )
                return ProvisionResult(
                    ok=True,
                    command=cmd,
                    output=output,
                    steps=steps,
                    database=database_target,
                )

            error_blob = (proc.stderr or "").strip()
            steps.append(
                self._step(
                    "apply",
                    "error",
                    error_blob or f"kubernetes apply failed with exit code {proc.returncode}",
                )
            )
            if self.database_rollback_on_failure and created_database:
                rollback = self._rollback_postgres_database(
                    tenant_database_url=database_url,
                    database_target=database_target,
                    drop_role=created_role,
                )
                steps.extend(rollback["steps"])
            return ProvisionResult(
                ok=False,
                command=cmd,
                output=output,
                error=error_blob or f"kubernetes apply failed with exit code {proc.returncode}",
                steps=steps,
                database=database_target,
            )
        except TimeoutExpired:
            steps.append(
                self._step(
                    "apply",
                    "error",
                    f"kubernetes apply timed out after {self.command_timeout_seconds}s",
                )
            )
            if self.database_rollback_on_failure and created_database:
                rollback = self._rollback_postgres_database(
                    tenant_database_url=database_url,
                    database_target=database_target,
                    drop_role=created_role,
                )
                steps.extend(rollback["steps"])
            return ProvisionResult(
                ok=False,
                command=cmd,
                output="",
                error=f"kubernetes apply timed out after {self.command_timeout_seconds}s",
                steps=steps,
                database=database_target,
            )
        finally:
            if temp_kubeconfig_path:
                Path(temp_kubeconfig_path).unlink(missing_ok=True)

    def _verify_kubernetes_release(  # noqa: PLR0913
        self,
        namespace: str,
        api_deployment_name: str,
        worker_deployment_names: tuple[str, ...],
        ui_deployment_name: str,
        host: str,
        api_host: str,
        env: dict[str, str],
        strict_gate: bool,
    ) -> ProvisionResult:
        steps: list[dict[str, str]] = []
        output_lines: list[str] = []

        steps.append(self._step("verify_rollout", "running", "waiting for api deployment rollout"))
        api_rollout_cmd = [
            self.kubectl_path,
            "-n",
            namespace,
            "rollout",
            "status",
            f"deployment/{api_deployment_name}",
            f"--timeout={self.verify_rollout_timeout_seconds}s",
        ]
        api_rollout = _run_command(
            api_rollout_cmd,
            cwd=str(self.workdir),
            text=True,
            capture_output=True,
            check=False,
            env=env,
            timeout=self.command_timeout_seconds,
        )
        if api_rollout.stdout.strip():
            output_lines.append(api_rollout.stdout.strip())
        if api_rollout.returncode != 0:
            error_blob = (api_rollout.stderr or "").strip()
            steps.append(
                self._step(
                    "verify_rollout",
                    "error",
                    error_blob or f"api rollout failed with exit code {api_rollout.returncode}",
                )
            )
            return ProvisionResult(
                ok=False,
                command=api_rollout_cmd,
                output="\n".join(output_lines),
                error=error_blob or f"api rollout failed with exit code {api_rollout.returncode}",
                steps=steps,
            )

        steps.append(self._step("verify_rollout", "ok", "api deployment is available"))
        steps.append(self._step("verify_rollout", "running", "waiting for ui deployment rollout"))
        ui_rollout_cmd = [
            self.kubectl_path,
            "-n",
            namespace,
            "rollout",
            "status",
            f"deployment/{ui_deployment_name}",
            f"--timeout={self.verify_rollout_timeout_seconds}s",
        ]
        ui_rollout = _run_command(
            ui_rollout_cmd,
            cwd=str(self.workdir),
            text=True,
            capture_output=True,
            check=False,
            env=env,
            timeout=self.command_timeout_seconds,
        )
        if ui_rollout.stdout.strip():
            output_lines.append(ui_rollout.stdout.strip())
        if ui_rollout.returncode != 0:
            error_blob = (ui_rollout.stderr or "").strip()
            steps.append(
                self._step(
                    "verify_rollout",
                    "error",
                    error_blob or f"ui rollout failed with exit code {ui_rollout.returncode}",
                )
            )
            return ProvisionResult(
                ok=False,
                command=ui_rollout_cmd,
                output="\n".join(output_lines),
                error=error_blob or f"ui rollout failed with exit code {ui_rollout.returncode}",
                steps=steps,
            )
        steps.append(self._step("verify_rollout", "ok", "ui deployment is available"))

        for worker_deployment_name in worker_deployment_names:
            component = worker_deployment_name.removeprefix(f"{self.instance_namespace_prefix}-")
            steps.append(
                self._step(
                    "verify_rollout",
                    "running",
                    f"waiting for {worker_deployment_name} rollout",
                )
            )
            worker_rollout_cmd = [
                self.kubectl_path,
                "-n",
                namespace,
                "rollout",
                "status",
                f"deployment/{worker_deployment_name}",
                f"--timeout={self.verify_rollout_timeout_seconds}s",
            ]
            worker_rollout = _run_command(
                worker_rollout_cmd,
                cwd=str(self.workdir),
                text=True,
                capture_output=True,
                check=False,
                env=env,
                timeout=self.command_timeout_seconds,
            )
            if worker_rollout.stdout.strip():
                output_lines.append(worker_rollout.stdout.strip())
            if worker_rollout.returncode != 0:
                error_blob = (worker_rollout.stderr or "").strip()
                steps.append(
                    self._step(
                        "verify_rollout",
                        "error",
                        error_blob
                        or f"worker rollout failed with exit code {worker_rollout.returncode}",
                    )
                )
                return ProvisionResult(
                    ok=False,
                    command=worker_rollout_cmd,
                    output="\n".join(output_lines),
                    error=error_blob
                    or f"worker rollout failed with exit code {worker_rollout.returncode}",
                    steps=steps,
                )
            steps.append(self._step("verify_rollout", "ok", f"{component} deployment is available"))

        should_verify_endpoints = strict_gate or self.verify_endpoints
        if not should_verify_endpoints:
            steps.append(
                self._step(
                    "verify_endpoints",
                    "ok",
                    "skipped endpoint checks (CONTROL_K8S_VERIFY_ENDPOINTS=false)",
                )
            )
            return ProvisionResult(
                ok=True,
                command=worker_rollout_cmd,
                output="\n".join(output_lines),
                steps=steps,
            )

        endpoint_targets = [
            (f"https://{api_host}/readyz", "api readyz"),
            (f"https://{host}/", "tenant ui root"),
        ]
        for target, label in endpoint_targets:
            attempt = 0
            while attempt < self.verify_endpoint_retries:
                attempt += 1
                curl_cmd = ["curl", "-skf", "--max-time", "10", target]
                curl_run = _run_command(
                    curl_cmd,
                    cwd=str(self.workdir),
                    text=True,
                    capture_output=True,
                    check=False,
                    env=env,
                )
                if curl_run.returncode == 0:
                    if curl_run.stdout.strip():
                        output_lines.append(curl_run.stdout.strip())
                    steps.append(
                        self._step(
                            "verify_endpoints",
                            "ok",
                            f"{label} reachable (attempt {attempt})",
                        )
                    )
                    break
                if attempt < self.verify_endpoint_retries:
                    sleep(self.verify_endpoint_delay_seconds)
                    continue
                err = (curl_run.stderr or "").strip()
                steps.append(
                    self._step(
                        "verify_endpoints",
                        "error",
                        f"{label} check failed after {attempt} attempts: {err or 'curl failed'}",
                    )
                )
                return ProvisionResult(
                    ok=False,
                    command=curl_cmd,
                    output="\n".join(output_lines),
                    error=f"{label} endpoint verification failed",
                    steps=steps,
                )

        return ProvisionResult(
            ok=True,
            command=ui_rollout_cmd,
            output="\n".join(output_lines),
            steps=steps,
        )

    def _destroy_kubernetes(
        self,
        slug: str,
        base_url: str,
        keep_data: bool,
        keep_database: bool = False,
        keep_dns: bool = False,
    ) -> ProvisionResult:
        namespace = self._namespace_for_slug(slug)
        cmd = [
            self.kubectl_path,
            "delete",
            "namespace",
            namespace,
            "--ignore-not-found=true",
            "--wait=true",
        ]
        steps: list[dict[str, str]] = [
            self._step(
                "prepare",
                "ok",
                (
                    "backend=kubernetes "
                    "namespace={namespace} slug={slug} base_url={base_url} "
                    "keep_data={keep_data} keep_database={keep_database} keep_dns={keep_dns}"
                ).format(
                    namespace=namespace,
                    slug=slug,
                    base_url=base_url,
                    keep_data=keep_data,
                    keep_database=keep_database,
                    keep_dns=keep_dns,
                ),
            )
        ]

        env = os.environ.copy()
        temp_kubeconfig_path: str | None = None
        if self.kubeconfig:
            if self.api_server:
                temp_kubeconfig_path = self._rewrite_kubeconfig_server(
                    kubeconfig_path=self.kubeconfig,
                    api_server=self.api_server,
                )
                env["KUBECONFIG"] = temp_kubeconfig_path
                steps.append(
                    self._step(
                        "kubeconfig",
                        "ok",
                        f"using kubeconfig {self.kubeconfig} (server={self.api_server})",
                    )
                )
            else:
                env["KUBECONFIG"] = self.kubeconfig
                steps.append(self._step("kubeconfig", "ok", f"using kubeconfig {self.kubeconfig}"))

        steps.append(self._step("delete", "running", "deleting kubernetes namespace"))
        proc: CompletedProcess[str]
        try:
            proc = _run_command(
                cmd,
                cwd=str(self.workdir),
                text=True,
                capture_output=True,
                check=False,
                env=env,
                timeout=self.command_timeout_seconds,
            )
        except TimeoutExpired:
            steps.append(
                self._step(
                    "delete",
                    "error",
                    f"kubernetes delete timed out after {self.command_timeout_seconds}s",
                )
            )
            return ProvisionResult(
                ok=False,
                command=cmd,
                output="",
                error=f"kubernetes delete timed out after {self.command_timeout_seconds}s",
                steps=steps,
            )
        finally:
            if temp_kubeconfig_path:
                Path(temp_kubeconfig_path).unlink(missing_ok=True)
        output = (proc.stdout or "").strip()
        if proc.returncode == 0:
            steps.append(self._step("delete", "ok", "kubernetes namespace deleted"))
            if keep_data or keep_database:
                steps.append(
                    self._step(
                        "database_destroy",
                        "ok",
                        "database cleanup skipped (keepData/keepDatabase enabled)",
                    )
                )
            else:
                database_url = self._database_url_for_slug(slug)
                database_target = (
                    self._database_target_from_url(database_url) if database_url else None
                )
                if database_target is None:
                    steps.append(
                        self._step(
                            "database_destroy",
                            "ok",
                            "database cleanup skipped (no resolvable database target)",
                        )
                    )
                else:
                    rollback = self._rollback_postgres_database(
                        tenant_database_url=database_url,
                        database_target=database_target,
                        drop_role=True,
                    )
                    steps.extend(rollback["steps"])
            if keep_dns:
                steps.append(self._step("dns_destroy", "ok", "dns cleanup skipped (keepDns=true)"))
            else:
                host = base_url.replace("https://", "").replace("http://", "").split("/", 1)[0]
                api_host = self._api_host_for_slug(slug=slug, tenant_host=host)
                dns_ok, dns_steps, dns_error = self._run_dns_hook(
                    action="delete",
                    slug=slug,
                    host=host,
                    api_host=api_host,
                    hook=self.dns_delete_hook,
                )
                steps.extend(dns_steps)
                if not dns_ok:
                    return ProvisionResult(
                        ok=False,
                        command=cmd,
                        output=output,
                        error=dns_error or "dns delete failed",
                        steps=steps,
                    )
            return ProvisionResult(ok=True, command=cmd, output=output, steps=steps)
        error_blob = (proc.stderr or "").strip()
        steps.append(
            self._step(
                "delete",
                "error",
                error_blob or f"kubernetes delete failed with exit code {proc.returncode}",
            )
        )
        return ProvisionResult(
            ok=False,
            command=cmd,
            output=output,
            error=error_blob or f"kubernetes delete failed with exit code {proc.returncode}",
            steps=steps,
        )

    def _namespace_for_slug(self, slug: str) -> str:
        clean = sub(r"[^a-z0-9-]", "-", slug.lower()).strip("-")
        return f"{self.instance_namespace_prefix}-{clean}"[:63].rstrip("-")

    def _api_host_for_slug(self, slug: str, tenant_host: str) -> str:
        if tenant_host.startswith(f"{slug}."):
            base_domain = tenant_host[len(slug) + 1 :]
        else:
            base_domain = tenant_host.split(".", 1)[1] if "." in tenant_host else tenant_host
        return f"{self.api_host_prefix}-{slug}.{base_domain}"

    def _database_url_for_slug(self, slug: str) -> str:
        template = os.getenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "").strip()
        if not template or "{slug}" not in template:
            return ""
        return template.replace("{slug}", slug)

    @staticmethod
    def _normalize_postgres_dsn(dsn: str) -> str:
        return dsn.replace("postgresql+psycopg://", "postgresql://", 1)

    def _database_target_from_url(self, database_url: str) -> dict[str, str | int | None] | None:
        try:
            parsed = make_url(database_url)
        except Exception:
            return None
        if not parsed.host or not parsed.database:
            return None
        default_user = (os.getenv("CONTROL_K8S_DATABASE_DEFAULT_USER") or "baseliner").strip()
        default_password = (os.getenv("CONTROL_K8S_DATABASE_DEFAULT_PASSWORD") or "").strip()
        return {
            "database_name": parsed.database,
            "database_user": parsed.username or default_user,
            "database_password": (
                str(parsed.password) if parsed.password is not None else default_password
            ),
            "database_host": parsed.host,
            "database_port": parsed.port,
        }

    def _ensure_postgres_database(
        self, tenant_database_url: str, database_target: dict[str, str | int | None]
    ) -> DatabaseProvisionResult:
        steps: list[dict[str, str]] = []
        admin_dsn = self._resolved_database_admin_dsn(tenant_database_url=tenant_database_url)
        if not admin_dsn:
            steps.append(
                self._step(
                    "database_provision",
                    "error",
                    "missing CONTROL_K8S_DATABASE_ADMIN_URL for tenant database provisioning",
                )
            )
            return {
                "ok": False,
                "error": "CONTROL_K8S_DATABASE_ADMIN_URL is required for live tenant database provisioning",
                "steps": steps,
                "created_database": False,
                "created_role": False,
            }

        db_name = str(database_target["database_name"])
        db_user = str(database_target["database_user"])
        db_password = str(database_target["database_password"])
        created_role = False
        created_database = False
        steps.append(
            self._step(
                "database_provision",
                "running",
                f"ensuring database={db_name} user={db_user}",
            )
        )
        try:
            with psycopg.connect(
                admin_dsn, connect_timeout=self.database_connect_timeout_seconds
            ) as conn:
                conn.autocommit = True
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (db_user,))
                    role_exists = cur.fetchone() is not None
                    if not role_exists:
                        if db_password:
                            cur.execute(
                                sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD %s").format(
                                    sql.Identifier(db_user)
                                ),
                                (db_password,),
                            )
                        else:
                            cur.execute(
                                sql.SQL("CREATE ROLE {} WITH LOGIN").format(sql.Identifier(db_user))
                            )
                        created_role = True

                    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
                    db_exists = cur.fetchone() is not None
                    if not db_exists:
                        cur.execute(
                            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                                sql.Identifier(db_name), sql.Identifier(db_user)
                            )
                        )
                        created_database = True
                    else:
                        cur.execute(
                            sql.SQL("GRANT ALL PRIVILEGES ON DATABASE {} TO {}").format(
                                sql.Identifier(db_name), sql.Identifier(db_user)
                            )
                        )
            steps.append(
                self._step(
                    "database_provision",
                    "ok",
                    (
                        f"database ready database={db_name} user={db_user} "
                        f"created_database={str(created_database).lower()} "
                        f"created_role={str(created_role).lower()}"
                    ),
                )
            )
            return {
                "ok": True,
                "error": None,
                "steps": steps,
                "created_database": created_database,
                "created_role": created_role,
            }
        except Exception as exc:
            steps.append(
                self._step("database_provision", "error", f"database provision failed: {exc}")
            )
            return {
                "ok": False,
                "error": f"tenant database provisioning failed: {exc}",
                "steps": steps,
                "created_database": created_database,
                "created_role": created_role,
            }

    def _rollback_postgres_database(
        self,
        tenant_database_url: str,
        database_target: dict[str, str | int | None],
        drop_role: bool,
    ) -> DatabaseRollbackResult:
        steps: list[dict[str, str]] = []
        admin_dsn = self._resolved_database_admin_dsn(tenant_database_url=tenant_database_url)
        if not admin_dsn:
            return {"steps": steps}
        db_name = str(database_target["database_name"])
        db_user = str(database_target["database_user"])
        steps.append(
            self._step(
                "database_rollback",
                "running",
                f"rolling back database={db_name} drop_role={str(drop_role).lower()}",
            )
        )
        try:
            with psycopg.connect(
                admin_dsn, connect_timeout=self.database_connect_timeout_seconds
            ) as conn:
                conn.autocommit = True
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s",
                        (db_name,),
                    )
                    cur.execute(
                        sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(db_name))
                    )
                    if drop_role:
                        cur.execute(
                            sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(db_user))
                        )
            steps.append(self._step("database_rollback", "ok", "database rollback completed"))
            return {"steps": steps}
        except Exception as exc:
            steps.append(
                self._step("database_rollback", "error", f"database rollback failed: {exc}")
            )
            return {"steps": steps}

    def _resolved_database_admin_dsn(self, tenant_database_url: str) -> str | None:
        if self.database_admin_url:
            return self._normalize_postgres_dsn(self.database_admin_url)
        try:
            parsed = make_url(tenant_database_url)
        except Exception:
            return None
        if not parsed.host:
            return None
        admin_db = (os.getenv("CONTROL_K8S_DATABASE_ADMIN_DB") or "postgres").strip() or "postgres"
        admin_user = (
            os.getenv("CONTROL_K8S_DATABASE_ADMIN_USER")
            or parsed.username
            or (os.getenv("CONTROL_K8S_DATABASE_DEFAULT_USER") or "").strip()
        )
        admin_password = os.getenv("CONTROL_K8S_DATABASE_ADMIN_PASSWORD") or (
            str(parsed.password) if parsed.password is not None else ""
        )
        if not admin_user:
            return None
        admin_url = parsed.set(
            username=admin_user,
            password=admin_password,
            database=admin_db,
        ).render_as_string(hide_password=False)
        return self._normalize_postgres_dsn(admin_url)

    def _rewrite_kubeconfig_server(self, kubeconfig_path: str, api_server: str) -> str:
        source = Path(kubeconfig_path)
        content = source.read_text(encoding="utf-8")
        lines = content.splitlines()
        replaced_once = False
        output_lines: list[str] = []
        for line in lines:
            if not replaced_once and line.lstrip().startswith("server:"):
                indent = line[: len(line) - len(line.lstrip())]
                output_lines.append(f"{indent}server: {api_server}")
                replaced_once = True
            else:
                output_lines.append(line)
        replaced = "\n".join(output_lines) + "\n"
        tmp = NamedTemporaryFile(
            mode="w", prefix="cp-kubeconfig-", suffix=".yaml", delete=False, encoding="utf-8"
        )
        tmp.write(replaced)
        tmp.flush()
        tmp.close()
        return tmp.name

    def _instance_env(
        self, slug: str, database_url: str, host: str, api_host: str
    ) -> dict[str, str]:
        token_pepper = (
            os.getenv("CONTROL_K8S_BASELINER_TOKEN_PEPPER")
            or os.getenv("BASELINER_TOKEN_PEPPER")
            or ""
        )
        service_key_pepper = (
            os.getenv("CONTROL_K8S_SERVICE_API_KEY_PEPPER")
            or os.getenv("SERVICE_API_KEY_PEPPER")
            or ""
        )
        session_secret = (
            os.getenv("CONTROL_K8S_BASELINER_SESSION_SECRET")
            or os.getenv("BASELINER_SESSION_SECRET")
            or ""
        )
        admin_key = (
            os.getenv("CONTROL_K8S_BASELINER_ADMIN_KEY") or os.getenv("CONTROL_ADMIN_KEY") or ""
        )
        return {
            "ENV": os.getenv("CONTROL_K8S_INSTANCE_ENV", "production"),
            "DATABASE_URL": database_url,
            "RUN_EMBEDDED_WORKERS": "false",
            "CORS_ALLOWED_ORIGINS": self._cors_allowed_origins(host),
            # Public auth callback URLs must use the external API hostname/scheme.
            "PUBLIC_BASE_URL": f"https://{api_host}",
            "BASE_URL": f"https://{api_host}",
            "BASELINER_TOKEN_PEPPER": token_pepper,
            "SERVICE_API_KEY_PEPPER": service_key_pepper,
            "BASELINER_SESSION_SECRET": session_secret,
            "BASELINER_ADMIN_KEY": admin_key,
            "RATE_LIMIT_BACKEND": os.getenv("CONTROL_K8S_RATE_LIMIT_BACKEND", "memory"),
            "REPORT_EXPORT_STORAGE_BACKEND": os.getenv(
                "CONTROL_K8S_REPORT_EXPORT_STORAGE_BACKEND", "filesystem"
            ),
            "REPORT_EXPORT_FILESYSTEM_DIR": os.getenv(
                "CONTROL_K8S_REPORT_EXPORT_FILESYSTEM_DIR", "/tmp/baseliner-exports"
            ),
            "REPORT_EXPORT_S3_ENDPOINT": os.getenv("CONTROL_K8S_REPORT_EXPORT_S3_ENDPOINT", ""),
            "REPORT_EXPORT_S3_REGION": os.getenv("CONTROL_K8S_REPORT_EXPORT_S3_REGION", "us-sea-1"),
            "REPORT_EXPORT_S3_BUCKET": os.getenv("CONTROL_K8S_REPORT_EXPORT_S3_BUCKET", ""),
            "REPORT_EXPORT_S3_PREFIX": os.getenv("CONTROL_K8S_REPORT_EXPORT_S3_PREFIX", "reports"),
            "REPORT_EXPORT_S3_ACCESS_KEY_ID": (
                _read_secret_env("CONTROL_K8S_REPORT_EXPORT_S3_ACCESS_KEY_ID") or ""
            ),
            "REPORT_EXPORT_S3_SECRET_ACCESS_KEY": (
                _read_secret_env("CONTROL_K8S_REPORT_EXPORT_S3_SECRET_ACCESS_KEY") or ""
            ),
            "REPORT_EXPORT_PRESIGN_TTL_SECONDS": os.getenv(
                "CONTROL_K8S_REPORT_EXPORT_PRESIGN_TTL_SECONDS", "300"
            ),
            "REPORT_EXPORT_RETENTION_DAYS": os.getenv(
                "CONTROL_K8S_REPORT_EXPORT_RETENTION_DAYS", "90"
            ),
        }

    def _cors_allowed_origins(self, host: str) -> str:
        origins = [f"https://{host}"]
        extra_origins = os.getenv("CONTROL_K8S_INSTANCE_CORS_EXTRA_ORIGINS", "")
        for origin in [item.strip() for item in extra_origins.split(",")]:
            if origin and origin not in origins:
                origins.append(origin)
        return ",".join(origins)

    def _render_k8s_manifests(
        self,
        namespace: str,
        host: str,
        api_host: str,
        slug: str,
        profile: str,
        database_url: str,
        api_image: str,
        ui_image: str,
    ) -> str:
        app_name = f"baseliner-{slug}"[:63].rstrip("-")
        base_labels = {"app.kubernetes.io/name": app_name, "app.kubernetes.io/part-of": "baseliner"}
        api_labels = {**base_labels, "app.kubernetes.io/component": "api"}
        ui_labels = {**base_labels, "app.kubernetes.io/component": "ui"}
        worker_specs = self._instance_worker_specs(app_name)
        env_vars = self._instance_env(
            slug=slug, database_url=database_url, host=host, api_host=api_host
        )
        profile_spec = self._resolve_profile(profile)
        secret_name = f"{app_name}-env"
        api_service_name = f"{app_name}-api"
        api_deployment_name = f"{app_name}-api"
        ui_service_name = f"{app_name}-ui"
        ui_deployment_name = f"{app_name}-ui"
        ingress_name = f"{app_name}-ingress"
        resources: list[dict[str, object]] = [
            {
                "apiVersion": "v1",
                "kind": "Namespace",
                "metadata": {"name": namespace},
            }
        ]
        image_pull_secret_name = self._resolved_image_pull_secret_name()
        if image_pull_secret_name is not None:
            dockerconfig = self._dockerconfigjson()
            if dockerconfig:
                resources.append(
                    {
                        "apiVersion": "v1",
                        "kind": "Secret",
                        "metadata": {
                            "name": image_pull_secret_name,
                            "namespace": namespace,
                            "labels": base_labels,
                        },
                        "type": "kubernetes.io/dockerconfigjson",
                        "stringData": {".dockerconfigjson": dockerconfig},
                    }
                )
        resources.extend(
            [
                {
                    "apiVersion": "v1",
                    "kind": "Secret",
                    "metadata": {
                        "name": secret_name,
                        "namespace": namespace,
                        "labels": base_labels,
                    },
                    "type": "Opaque",
                    "stringData": env_vars,
                },
                {
                    "apiVersion": "apps/v1",
                    "kind": "Deployment",
                    "metadata": {
                        "name": api_deployment_name,
                        "namespace": namespace,
                        "labels": api_labels,
                    },
                    "spec": {
                        "replicas": profile_spec.api_replicas,
                        "selector": {"matchLabels": api_labels},
                        "template": {
                            "metadata": {"labels": api_labels},
                            "spec": {
                                "imagePullSecrets": (
                                    [{"name": image_pull_secret_name}]
                                    if image_pull_secret_name
                                    else []
                                ),
                                "containers": [
                                    {
                                        "name": "api",
                                        "image": api_image,
                                        "imagePullPolicy": self.instance_image_pull_policy,
                                        "ports": [{"containerPort": 8000, "name": "http"}],
                                        "envFrom": [{"secretRef": {"name": secret_name}}],
                                        "readinessProbe": {
                                            "httpGet": {"path": "/readyz", "port": "http"},
                                            "initialDelaySeconds": 5,
                                            "periodSeconds": 10,
                                        },
                                        "livenessProbe": {
                                            "httpGet": {"path": "/healthz", "port": "http"},
                                            "initialDelaySeconds": 10,
                                            "periodSeconds": 15,
                                        },
                                        "resources": {
                                            "requests": {
                                                "cpu": profile_spec.api_cpu_request,
                                                "memory": profile_spec.api_memory_request,
                                            },
                                            "limits": {
                                                "cpu": profile_spec.api_cpu_limit,
                                                "memory": profile_spec.api_memory_limit,
                                            },
                                        },
                                    }
                                ],
                            },
                        },
                    },
                },
                {
                    "apiVersion": "v1",
                    "kind": "Service",
                    "metadata": {
                        "name": api_service_name,
                        "namespace": namespace,
                        "labels": api_labels,
                    },
                    "spec": {
                        "selector": api_labels,
                        "ports": [{"name": "http", "port": 80, "targetPort": "http"}],
                        "type": "ClusterIP",
                    },
                },
                {
                    "apiVersion": "apps/v1",
                    "kind": "Deployment",
                    "metadata": {
                        "name": ui_deployment_name,
                        "namespace": namespace,
                        "labels": ui_labels,
                    },
                    "spec": {
                        "replicas": profile_spec.ui_replicas,
                        "selector": {"matchLabels": ui_labels},
                        "template": {
                            "metadata": {"labels": ui_labels},
                            "spec": {
                                "imagePullSecrets": (
                                    [{"name": image_pull_secret_name}]
                                    if image_pull_secret_name
                                    else []
                                ),
                                "containers": [
                                    {
                                        "name": "ui",
                                        "image": ui_image,
                                        "imagePullPolicy": self.instance_ui_image_pull_policy,
                                        "ports": [{"containerPort": 8080, "name": "http"}],
                                        "env": [
                                            {
                                                "name": "UI_API_BASE_URL",
                                                "value": f"https://{api_host}",
                                            }
                                        ],
                                        "resources": {
                                            "requests": {
                                                "cpu": profile_spec.ui_cpu_request,
                                                "memory": profile_spec.ui_memory_request,
                                            },
                                            "limits": {
                                                "cpu": profile_spec.ui_cpu_limit,
                                                "memory": profile_spec.ui_memory_limit,
                                            },
                                        },
                                    }
                                ],
                            },
                        },
                    },
                },
                {
                    "apiVersion": "v1",
                    "kind": "Service",
                    "metadata": {
                        "name": ui_service_name,
                        "namespace": namespace,
                        "labels": ui_labels,
                    },
                    "spec": {
                        "selector": ui_labels,
                        "ports": [{"name": "http", "port": 80, "targetPort": "http"}],
                        "type": "ClusterIP",
                    },
                },
                {
                    "apiVersion": "networking.k8s.io/v1",
                    "kind": "Ingress",
                    "metadata": {
                        "name": ingress_name,
                        "namespace": namespace,
                        "labels": base_labels,
                        "annotations": {
                            "nginx.ingress.kubernetes.io/hsts": "true",
                            "nginx.ingress.kubernetes.io/hsts-max-age": "31536000",
                            "nginx.ingress.kubernetes.io/hsts-include-subdomains": "true",
                        },
                    },
                    "spec": {
                        "ingressClassName": self.instance_ingress_class,
                        "rules": self._ingress_rules(
                            host=host,
                            api_host=api_host,
                            api_service_name=api_service_name,
                            ui_service_name=ui_service_name,
                        ),
                    },
                },
            ]
        )
        for worker_spec in worker_specs:
            worker_labels = {
                **base_labels,
                "app.kubernetes.io/component": worker_spec["component"],
            }
            resources.append(
                {
                    "apiVersion": "apps/v1",
                    "kind": "Deployment",
                    "metadata": {
                        "name": worker_spec["deployment_name"],
                        "namespace": namespace,
                        "labels": worker_labels,
                    },
                    "spec": {
                        "replicas": self.integration_worker_replicas,
                        "selector": {"matchLabels": worker_labels},
                        "template": {
                            "metadata": {"labels": worker_labels},
                            "spec": {
                                "imagePullSecrets": (
                                    [{"name": image_pull_secret_name}]
                                    if image_pull_secret_name
                                    else []
                                ),
                                "containers": [
                                    {
                                        "name": worker_spec["container_name"],
                                        "image": api_image,
                                        "imagePullPolicy": self.instance_image_pull_policy,
                                        "command": [
                                            "bash",
                                            "-lc",
                                            (
                                                "alembic upgrade head && "
                                                "python -m baseliner_server.worker_runner "
                                                f"--workers {worker_spec['worker_selection']}"
                                            ),
                                        ],
                                        "envFrom": [{"secretRef": {"name": secret_name}}],
                                        "resources": {
                                            "requests": {
                                                "cpu": self.integration_worker_cpu_request,
                                                "memory": self.integration_worker_memory_request,
                                            },
                                            "limits": {
                                                "cpu": self.integration_worker_cpu_limit,
                                                "memory": self.integration_worker_memory_limit,
                                            },
                                        },
                                    }
                                ],
                            },
                        },
                    },
                }
            )
        return "\n---\n".join(json.dumps(resource) for resource in resources) + "\n"

    def _resolve_profile(self, profile: str) -> ProvisioningProfile:
        normalized = profile.strip().lower()
        return PROVISIONING_PROFILES.get(normalized, PROVISIONING_PROFILES["standard"])

    def _render_worker_manifests(self, *, namespace: str, slug: str, image: str) -> str:
        app_name = f"baseliner-{slug}"[:63].rstrip("-")
        base_labels = {"app.kubernetes.io/name": app_name, "app.kubernetes.io/part-of": "baseliner"}
        image_pull_secret_name = self._resolved_image_pull_secret_name()
        secret_name = f"{app_name}-env"
        resources: list[dict[str, object]] = []
        for worker_spec in self._instance_worker_specs(app_name):
            worker_labels = {
                **base_labels,
                "app.kubernetes.io/component": worker_spec["component"],
            }
            resources.append(
                {
                    "apiVersion": "apps/v1",
                    "kind": "Deployment",
                    "metadata": {
                        "name": worker_spec["deployment_name"],
                        "namespace": namespace,
                        "labels": worker_labels,
                    },
                    "spec": {
                        "replicas": self.integration_worker_replicas,
                        "selector": {"matchLabels": worker_labels},
                        "template": {
                            "metadata": {"labels": worker_labels},
                            "spec": {
                                "imagePullSecrets": (
                                    [{"name": image_pull_secret_name}]
                                    if image_pull_secret_name
                                    else []
                                ),
                                "containers": [
                                    {
                                        "name": worker_spec["container_name"],
                                        "image": image,
                                        "imagePullPolicy": self.instance_image_pull_policy,
                                        "command": [
                                            "bash",
                                            "-lc",
                                            (
                                                "alembic upgrade head && "
                                                "python -m baseliner_server.worker_runner "
                                                f"--workers {worker_spec['worker_selection']}"
                                            ),
                                        ],
                                        "envFrom": [{"secretRef": {"name": secret_name}}],
                                        "resources": {
                                            "requests": {
                                                "cpu": self.integration_worker_cpu_request,
                                                "memory": self.integration_worker_memory_request,
                                            },
                                            "limits": {
                                                "cpu": self.integration_worker_cpu_limit,
                                                "memory": self.integration_worker_memory_limit,
                                            },
                                        },
                                    }
                                ],
                            },
                        },
                    },
                }
            )
        return "\n---\n".join(json.dumps(resource) for resource in resources)

    def _resolve_images_for_channel(
        self,
        channel: str,
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ) -> tuple[str, str]:
        if api_image_override and ui_image_override:
            return api_image_override, ui_image_override
        if api_image_override:
            default_api, default_ui = self._resolve_images_for_channel(channel=channel)
            return api_image_override, default_ui
        if ui_image_override:
            default_api, default_ui = self._resolve_images_for_channel(channel=channel)
            return default_api, ui_image_override
        normalized = channel.strip().lower()
        if normalized == "beta":
            return (
                self.instance_image_beta or self.instance_image,
                self.instance_ui_image_beta or self.instance_ui_image,
            )
        if normalized == "stable":
            return (
                self.instance_image_stable or self.instance_image,
                self.instance_ui_image_stable or self.instance_ui_image,
            )
        return self.instance_image, self.instance_ui_image

    def _ingress_rules(  # noqa: PLR0913
        self, host: str, api_host: str, api_service_name: str, ui_service_name: str
    ) -> list[dict[str, object]]:
        api_root_path: dict[str, object] = {
            "path": "/",
            "pathType": "Prefix",
            "backend": {"service": {"name": api_service_name, "port": {"number": 80}}},
        }
        root_paths: list[dict[str, object]] = []
        if not self.route_root_to_api:
            root_paths.append(
                {
                    "path": "/api",
                    "pathType": "Prefix",
                    "backend": {"service": {"name": api_service_name, "port": {"number": 80}}},
                }
            )
            root_paths.append(
                {
                    "path": "/",
                    "pathType": "Prefix",
                    "backend": {"service": {"name": ui_service_name, "port": {"number": 80}}},
                }
            )
        else:
            root_paths.append(cast(dict[str, object], api_root_path))

        return [
            {"host": api_host, "http": {"paths": [api_root_path]}},
            {"host": host, "http": {"paths": root_paths}},
        ]

    def _resolved_image_pull_secret_name(self) -> str | None:
        if self.image_pull_secret_name:
            return self.image_pull_secret_name
        if self.registry_username and self.registry_password and self.registry_server:
            return "baseliner-regcred"
        return None

    def _dockerconfigjson(self) -> str:
        if not (self.registry_username and self.registry_password and self.registry_server):
            return ""
        auth = f"{self.registry_username}:{self.registry_password}"
        cfg = {
            "auths": {
                self.registry_server: {
                    "username": self.registry_username,
                    "password": self.registry_password,
                    "email": self.registry_email or "",
                    "auth": b64encode(auth.encode("utf-8")).decode("utf-8"),
                }
            }
        }
        return json.dumps(cfg)
