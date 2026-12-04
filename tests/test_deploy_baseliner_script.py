from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _prepare_repo(tmp_path: Path) -> Path:
    repo_root = Path(__file__).resolve().parents[1]
    temp_repo = tmp_path / "repo"
    temp_repo.mkdir()

    script_path = temp_repo / "deploy_baseliner.sh"
    script_path.write_text(
        (repo_root / "deploy_baseliner.sh").read_text(encoding="utf-8"), encoding="utf-8"
    )
    script_path.chmod(0o755)

    for name in (
        "docker-compose.yml",
        "docker-compose.deploy.yml",
        "docker-compose.control-plane.yml",
        "docker-compose.nginx-certbot.yml",
        "docker-compose.nginx-certbot.control-plane.yml",
    ):
        (temp_repo / name).write_text("services: {}\n", encoding="utf-8")

    return temp_repo


def test_deploy_script_enables_oidc_profile_for_control_plane_status(tmp_path: Path) -> None:
    repo = _prepare_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    args_log = tmp_path / "docker-args.txt"
    env_log = tmp_path / "vite-control-api.txt"

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' \"$@\" > {shlex.quote(str(args_log))}\n"
        f"printf '%s' \"${{VITE_CONTROL_API_BASE_URL-}}\" > {shlex.quote(str(env_log))}\n"
        "exit 0\n",
    )

    (repo / ".env").write_text(
        "CONTROL_OIDC_ENABLED=true\n"
        "BASELINER_DOMAIN=example.test\n"
        "VITE_CONTROL_API_BASE_URL=https://${BASELINER_DOMAIN}/api\n",
        encoding="utf-8",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"

    result = subprocess.run(
        ["bash", str(repo / "deploy_baseliner.sh"), "--mode", "control-plane", "--status"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    args = args_log.read_text(encoding="utf-8").splitlines()
    assert "--profile" in args
    assert "oidc" in args
    assert env_log.read_text(encoding="utf-8") == "https://example.test/api"
