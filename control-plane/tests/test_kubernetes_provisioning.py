from __future__ import annotations

import json
from pathlib import Path

import pytest
from baseliner_control_plane.provisioning import ProvisioningExecutor


@pytest.fixture(autouse=True)
def _disable_db_provision(monkeypatch) -> None:
    monkeypatch.setenv("CONTROL_K8S_DATABASE_PROVISION", "false")


def test_kubernetes_backend_applies_manifests(monkeypatch, tmp_path: Path) -> None:
    kubectl_capture = tmp_path / "kubectl.stdin"
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "apply" ]; then\n'
        '  cat > "$KUBECTL_CAPTURE_FILE"\n'
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  echo "rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")
    monkeypatch.setenv("CONTROL_K8S_NAMESPACE_PREFIX", "tenant")
    monkeypatch.setenv("CONTROL_K8S_INGRESS_CLASS", "nginx")
    monkeypatch.setenv("CONTROL_K8S_UI_IMAGE", "ghcr.io/dannoetc/baseliner-ui:main")
    monkeypatch.setenv("CONTROL_K8S_API_HOST_PREFIX", "api")
    monkeypatch.setenv("CONTROL_K8S_ROUTE_ROOT_TO_API", "false")
    monkeypatch.setenv("KUBECTL_CAPTURE_FILE", str(kubectl_capture))

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="acme", base_url="https://acme.baseliner.online", dry_run=False, channel="stable"
    )

    assert result.ok is True
    assert "applied" in result.output
    rendered = kubectl_capture.read_text()
    assert '"kind": "Namespace"' in rendered
    assert '"name": "tenant-acme"' in rendered
    assert '"name": "baseliner-acme-ui"' in rendered
    assert '"name": "baseliner-acme-integration-worker"' in rendered
    assert '"name": "baseliner-acme-compliance-worker"' in rendered
    assert '"name": "baseliner-acme-remediation-worker"' in rendered
    assert '"RUN_EMBEDDED_WORKERS": "false"' in rendered
    assert "worker_runner --workers integration" in rendered
    assert "worker_runner --workers compliance" in rendered
    assert "worker_runner --workers remediation" in rendered

    docs = [json.loads(doc) for doc in rendered.strip().split("\n---\n")]
    ingress = next(doc for doc in docs if doc.get("kind") == "Ingress")
    assert ingress["metadata"]["annotations"] == {
        "nginx.ingress.kubernetes.io/hsts": "true",
        "nginx.ingress.kubernetes.io/hsts-max-age": "31536000",
        "nginx.ingress.kubernetes.io/hsts-include-subdomains": "true",
    }
    rules = {rule["host"]: rule["http"]["paths"] for rule in ingress["spec"]["rules"]}

    api_paths = rules["api-acme.baseliner.online"]
    assert any(path["path"] == "/" for path in api_paths)
    assert any(
        path["path"] == "/" and path["backend"]["service"]["name"] == "baseliner-acme-api"
        for path in api_paths
    )

    tenant_paths = rules["acme.baseliner.online"]
    assert any(
        path["path"] == "/" and path["backend"]["service"]["name"] == "baseliner-acme-ui"
        for path in tenant_paths
    )
    assert any(
        path["path"] == "/api" and path["backend"]["service"]["name"] == "baseliner-acme-api"
        for path in tenant_paths
    )


def test_kubernetes_backend_requires_database_template(monkeypatch) -> None:
    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.delenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", raising=False)

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="acme", base_url="https://acme.baseliner.online", dry_run=False, channel="stable"
    )

    assert result.ok is False
    assert result.error is not None
    assert "CONTROL_K8S_DATABASE_URL_TEMPLATE" in result.error


def test_kubernetes_backend_destroy_deletes_namespace(monkeypatch, tmp_path: Path) -> None:
    kubectl_stdout = tmp_path / "kubectl.stdout"
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        '#!/usr/bin/env bash\necho "$@" > "$KUBECTL_STDOUT_FILE"\necho deleted\n'
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_NAMESPACE_PREFIX", "tenant")
    monkeypatch.setenv("KUBECTL_STDOUT_FILE", str(kubectl_stdout))

    executor = ProvisioningExecutor.default()
    result = executor.destroy(
        slug="acme", base_url="https://acme.baseliner.online", keep_data=False
    )

    assert result.ok is True
    assert "deleted" in result.output
    args = kubectl_stdout.read_text()
    assert "delete namespace tenant-acme" in args


def test_kubernetes_backend_uses_channel_specific_images(monkeypatch, tmp_path: Path) -> None:
    kubectl_capture = tmp_path / "kubectl.stdin"
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "apply" ]; then\n'
        '  cat > "$KUBECTL_CAPTURE_FILE"\n'
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  echo "rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")
    monkeypatch.setenv("CONTROL_K8S_INSTANCE_IMAGE", "api:default")
    monkeypatch.setenv("CONTROL_K8S_INSTANCE_IMAGE_BETA", "api:beta")
    monkeypatch.setenv("CONTROL_K8S_UI_IMAGE", "ui:default")
    monkeypatch.setenv("CONTROL_K8S_UI_IMAGE_BETA", "ui:beta")
    monkeypatch.setenv("KUBECTL_CAPTURE_FILE", str(kubectl_capture))

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="beta-acme",
        base_url="https://beta-acme.baseliner.online",
        dry_run=False,
        channel="beta",
    )

    assert result.ok is True
    rendered = kubectl_capture.read_text()
    assert '"image": "api:beta"' in rendered
    assert '"image": "ui:beta"' in rendered


def test_kubernetes_backend_dry_run_defaults_to_client(monkeypatch, tmp_path: Path) -> None:
    kubectl_args = tmp_path / "kubectl.args"
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        '#!/usr/bin/env bash\necho "$@" > "$KUBECTL_ARGS_FILE"\ncat >/dev/null\necho applied\n'
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")
    monkeypatch.setenv("KUBECTL_ARGS_FILE", str(kubectl_args))

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="dryrun-acme",
        base_url="https://dryrun-acme.baseliner.online",
        dry_run=True,
        channel="stable",
    )

    assert result.ok is True
    assert "--dry-run=client" in kubectl_args.read_text()


def test_kubernetes_backend_verifies_rollout(monkeypatch, tmp_path: Path) -> None:
    kubectl_args = tmp_path / "kubectl.args"
    kubectl_capture = tmp_path / "kubectl.stdin"
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'echo "$@" >> "$KUBECTL_ARGS_FILE"\n'
        'if [ "$1" = "apply" ]; then\n'
        '  cat > "$KUBECTL_CAPTURE_FILE"\n'
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  echo "rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")
    monkeypatch.setenv("KUBECTL_ARGS_FILE", str(kubectl_args))
    monkeypatch.setenv("KUBECTL_CAPTURE_FILE", str(kubectl_capture))

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="verify-acme",
        base_url="https://verify-acme.baseliner.online",
        dry_run=False,
        channel="stable",
    )

    assert result.ok is True
    args = kubectl_args.read_text()
    assert "rollout status deployment/baseliner-verify-acme-api" in args
    assert "rollout status deployment/baseliner-verify-acme-ui" in args
    assert "rollout status deployment/baseliner-verify-acme-integration-worker" in args
    assert "rollout status deployment/baseliner-verify-acme-compliance-worker" in args
    assert "rollout status deployment/baseliner-verify-acme-remediation-worker" in args


def test_kubernetes_refresh_release_applies_and_rolls_worker_deployments(
    monkeypatch, tmp_path: Path
) -> None:
    kubectl_args = tmp_path / "kubectl.args"
    kubectl_capture = tmp_path / "kubectl.stdin"
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'echo "$@" >> "$KUBECTL_ARGS_FILE"\n'
        'if [ "$1" = "apply" ]; then\n'
        '  cat > "$KUBECTL_CAPTURE_FILE"\n'
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "set" ] && [ "$4" = "image" ]; then\n'
        '  echo "image updated"\n'
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  echo "rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_NAMESPACE_PREFIX", "tenant")
    monkeypatch.setenv("KUBECTL_ARGS_FILE", str(kubectl_args))
    monkeypatch.setenv("KUBECTL_CAPTURE_FILE", str(kubectl_capture))

    executor = ProvisioningExecutor.default()
    result = executor.refresh_instance_release(
        slug="refresh-acme",
        channel="stable",
        environment="prod",
        verify_rollout=True,
    )

    assert result.ok is True
    args = kubectl_args.read_text()
    assert "apply -f -" in args
    assert "set image deployment/baseliner-refresh-acme-integration-worker" in args
    assert "set image deployment/baseliner-refresh-acme-compliance-worker" in args
    assert "set image deployment/baseliner-refresh-acme-remediation-worker" in args
    assert "rollout status deployment/baseliner-refresh-acme-integration-worker" in args
    assert "rollout status deployment/baseliner-refresh-acme-compliance-worker" in args
    assert "rollout status deployment/baseliner-refresh-acme-remediation-worker" in args

    worker_manifests = [
        json.loads(doc) for doc in kubectl_capture.read_text().strip().split("\n---\n")
    ]
    worker_names = {manifest["metadata"]["name"] for manifest in worker_manifests}
    assert worker_names == {
        "baseliner-refresh-acme-integration-worker",
        "baseliner-refresh-acme-compliance-worker",
        "baseliner-refresh-acme-remediation-worker",
    }
    worker_commands = {
        manifest["spec"]["template"]["spec"]["containers"][0]["name"]: manifest["spec"]["template"][
            "spec"
        ]["containers"][0]["command"][-1]
        for manifest in worker_manifests
    }
    assert worker_commands["integration-worker"].endswith("--workers integration")
    assert worker_commands["compliance-worker"].endswith("--workers compliance")
    assert worker_commands["remediation-worker"].endswith("--workers remediation")


def test_kubernetes_backend_fails_when_rollout_fails(monkeypatch, tmp_path: Path) -> None:
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "apply" ]; then\n'
        "  cat >/dev/null\n"
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  if echo "$@" | grep -q "baseliner-failroll-ui"; then\n'
        '    echo "ui rollout failed" >&2\n'
        "    exit 1\n"
        "  fi\n"
        '  echo "api rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="failroll",
        base_url="https://failroll.baseliner.online",
        dry_run=False,
        channel="stable",
    )

    assert result.ok is False
    assert result.error is not None
    assert "ui rollout failed" in result.error


def test_kubernetes_backend_records_external_dns_step(monkeypatch, tmp_path: Path) -> None:
    kubectl_script = tmp_path / "kubectl"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "apply" ]; then\n'
        "  cat >/dev/null\n"
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  echo "rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    kubectl_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")
    monkeypatch.setenv("CONTROL_DNS_UPSERT_HOOK", "none")

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="dns-external",
        base_url="https://dns-external.baseliner.online",
        dry_run=False,
        channel="stable",
    )

    assert result.ok is True
    assert any(
        step["name"] == "dns_upsert" and step["status"] == "ok" for step in result.steps or []
    )


def test_kubernetes_backend_fails_when_dns_hook_fails(monkeypatch, tmp_path: Path) -> None:
    kubectl_script = tmp_path / "kubectl"
    dns_hook_script = tmp_path / "dns-hook"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "apply" ]; then\n'
        "  cat >/dev/null\n"
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  echo "rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    dns_hook_script.write_text("#!/usr/bin/env bash\nexit 1\n")
    kubectl_script.chmod(0o755)
    dns_hook_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")
    monkeypatch.setenv("CONTROL_DNS_UPSERT_HOOK", str(dns_hook_script))
    monkeypatch.setenv("CONTROL_DNS_RETRY_ATTEMPTS", "2")
    monkeypatch.setenv("CONTROL_DNS_RETRY_BACKOFF_SECONDS", "1")

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="dns-fail",
        base_url="https://dns-fail.baseliner.online",
        dry_run=False,
        channel="stable",
        environment="prod",
    )

    assert result.ok is False
    assert result.error is not None
    assert any(
        step["name"] == "dns_upsert" and step["status"] == "error" for step in result.steps or []
    )


def test_kubernetes_backend_dev_non_strict_allows_dns_failure(monkeypatch, tmp_path: Path) -> None:
    kubectl_script = tmp_path / "kubectl"
    dns_hook_script = tmp_path / "dns-hook"
    kubectl_script.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "apply" ]; then\n'
        "  cat >/dev/null\n"
        "  echo applied\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$3" = "rollout" ] && [ "$4" = "status" ]; then\n'
        '  echo "rollout ok"\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n"
    )
    dns_hook_script.write_text("#!/usr/bin/env bash\nexit 1\n")
    kubectl_script.chmod(0o755)
    dns_hook_script.chmod(0o755)

    monkeypatch.setenv("CONTROL_PROVISION_BACKEND", "kubernetes")
    monkeypatch.setenv("CONTROL_K8S_KUBECTL_PATH", str(kubectl_script))
    monkeypatch.setenv("CONTROL_K8S_DATABASE_URL_TEMPLATE", "postgresql://db/{slug}")
    monkeypatch.setenv("CONTROL_DNS_UPSERT_HOOK", str(dns_hook_script))
    monkeypatch.setenv("CONTROL_DNS_RETRY_ATTEMPTS", "1")
    monkeypatch.setenv("CONTROL_PROVISION_READINESS_POLICY", "prod_strict")
    monkeypatch.setenv("CONTROL_K8S_VERIFY_ENDPOINTS", "false")

    executor = ProvisioningExecutor.default()
    result = executor.provision(
        slug="dns-dev-soft",
        base_url="https://dns-dev-soft.baseliner.online",
        dry_run=False,
        channel="stable",
        environment="dev",
    )

    assert result.ok is True
    assert any(
        step["name"] == "dns_upsert" and step["status"] == "error" for step in result.steps or []
    )
    assert any(
        step["name"] == "readiness_gate" and step["status"] == "ok" for step in result.steps or []
    )
