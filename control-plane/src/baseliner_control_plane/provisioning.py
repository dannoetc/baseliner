from __future__ import annotations

import json
import os
from base64 import b64encode
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from re import sub
from subprocess import CompletedProcess, run
from tempfile import NamedTemporaryFile
from typing import cast


@dataclass(frozen=True)
class ProvisionResult:
    ok: bool
    command: list[str]
    output: str
    error: str | None = None
    steps: list[dict[str, str]] | None = None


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

    @classmethod
    def default(cls) -> "ProvisioningExecutor":
        repo_root = Path(__file__).resolve().parents[3]
        backend = os.getenv("CONTROL_PROVISION_BACKEND", "script").strip().lower()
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
            instance_ingress_class=os.getenv("CONTROL_K8S_INGRESS_CLASS", "nginx"),
            k8s_dry_run_mode=(
                os.getenv("CONTROL_K8S_DRY_RUN_MODE", "client").strip().lower() or "client"
            ),
            api_server=os.getenv("CONTROL_K8S_API_SERVER") or None,
            registry_server=os.getenv("CONTROL_K8S_REGISTRY_SERVER") or None,
            registry_username=os.getenv("CONTROL_K8S_REGISTRY_USERNAME") or None,
            registry_password=os.getenv("CONTROL_K8S_REGISTRY_PASSWORD") or None,
            registry_email=os.getenv("CONTROL_K8S_REGISTRY_EMAIL") or None,
            image_pull_secret_name=os.getenv("CONTROL_K8S_IMAGE_PULL_SECRET_NAME") or None,
            api_host_prefix=os.getenv("CONTROL_K8S_API_HOST_PREFIX", "api").strip() or "api",
            route_root_to_api=(
                os.getenv("CONTROL_K8S_ROUTE_ROOT_TO_API", "true").strip().lower()
                in {"1", "true", "yes", "on"}
            ),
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

    def provision(
        self,
        slug: str,
        base_url: str,
        dry_run: bool,
        channel: str,
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ) -> ProvisionResult:
        if self.backend == "kubernetes":
            return self._provision_kubernetes(
                slug=slug,
                base_url=base_url,
                dry_run=dry_run,
                channel=channel,
                api_image_override=api_image_override,
                ui_image_override=ui_image_override,
            )
        return self._provision_script(slug=slug, base_url=base_url, dry_run=dry_run)

    def destroy(self, slug: str, base_url: str, keep_data: bool) -> ProvisionResult:
        if self.backend == "kubernetes":
            return self._destroy_kubernetes(slug=slug, base_url=base_url, keep_data=keep_data)
        return self._destroy_script(slug=slug, base_url=base_url, keep_data=keep_data)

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
        proc: CompletedProcess[str] = run(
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
                rollback = run(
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
        proc: CompletedProcess[str] = run(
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
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ) -> ProvisionResult:
        namespace = self._namespace_for_slug(slug)
        host = base_url.replace("https://", "").replace("http://", "").split("/", 1)[0]
        api_host = f"{self.api_host_prefix}.{host}"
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
                    f"channel={channel} api_image={api_image} ui_image={ui_image}"
                ),
            )
        ]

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

        rendered = self._render_k8s_manifests(
            namespace=namespace,
            host=host,
            api_host=api_host,
            slug=slug,
            database_url=database_url,
            api_image=api_image,
            ui_image=ui_image,
        )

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
            proc = run(
                cmd,
                cwd=str(self.workdir),
                text=True,
                capture_output=True,
                check=False,
                input=rendered,
                env=env,
            )
        finally:
            if temp_kubeconfig_path:
                Path(temp_kubeconfig_path).unlink(missing_ok=True)
        output = (proc.stdout or "").strip()
        if proc.returncode == 0:
            steps.append(self._step("apply", "ok", "kubernetes resources applied"))
            return ProvisionResult(ok=True, command=cmd, output=output, steps=steps)

        error_blob = (proc.stderr or "").strip()
        steps.append(
            self._step(
                "apply",
                "error",
                error_blob or f"kubernetes apply failed with exit code {proc.returncode}",
            )
        )
        return ProvisionResult(
            ok=False,
            command=cmd,
            output=output,
            error=error_blob or f"kubernetes apply failed with exit code {proc.returncode}",
            steps=steps,
        )

    def _destroy_kubernetes(self, slug: str, base_url: str, keep_data: bool) -> ProvisionResult:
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
                    f"namespace={namespace} slug={slug} base_url={base_url} keep_data={keep_data}"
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
            proc = run(
                cmd,
                cwd=str(self.workdir),
                text=True,
                capture_output=True,
                check=False,
                env=env,
            )
        finally:
            if temp_kubeconfig_path:
                Path(temp_kubeconfig_path).unlink(missing_ok=True)
        output = (proc.stdout or "").strip()
        if proc.returncode == 0:
            steps.append(self._step("delete", "ok", "kubernetes namespace deleted"))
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

    def _database_url_for_slug(self, slug: str) -> str:
        template = os.getenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "").strip()
        if not template:
            return ""
        return template.replace("{slug}", slug)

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

    def _instance_env(self, slug: str, database_url: str, host: str) -> dict[str, str]:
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
            "CORS_ALLOWED_ORIGINS": self._cors_allowed_origins(host),
            "BASELINER_TOKEN_PEPPER": token_pepper,
            "SERVICE_API_KEY_PEPPER": service_key_pepper,
            "BASELINER_SESSION_SECRET": session_secret,
            "BASELINER_ADMIN_KEY": admin_key,
            "RATE_LIMIT_BACKEND": os.getenv("CONTROL_K8S_RATE_LIMIT_BACKEND", "memory"),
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
        database_url: str,
        api_image: str,
        ui_image: str,
    ) -> str:
        app_name = f"baseliner-{slug}"[:63].rstrip("-")
        base_labels = {"app.kubernetes.io/name": app_name, "app.kubernetes.io/part-of": "baseliner"}
        api_labels = {**base_labels, "app.kubernetes.io/component": "api"}
        ui_labels = {**base_labels, "app.kubernetes.io/component": "ui"}
        env_vars = self._instance_env(slug=slug, database_url=database_url, host=host)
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
                        "replicas": 1,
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
                        "replicas": 1,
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
        return "\n---\n".join(json.dumps(resource) for resource in resources) + "\n"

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
