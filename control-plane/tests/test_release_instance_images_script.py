from __future__ import annotations

import os
import subprocess
from pathlib import Path


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _write_fake_jq(path: Path) -> None:
    _write_executable(
        path,
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "args = sys.argv[1:]\n"
        "data = sys.stdin.read()\n"
        "if args[:2] == ['-R', '.']:\n"
        "    for line in data.splitlines():\n"
        "        print(json.dumps(line))\n"
        "    raise SystemExit(0)\n"
        "if args[:2] == ['-s', '.']:\n"
        "    print(json.dumps([json.loads(line) for line in data.splitlines() if line]))\n"
        "    raise SystemExit(0)\n"
        "payload = json.loads(data) if data else {}\n"
        "if args[:2] == ['-r', '.name']:\n"
        "    print(payload.get('name', ''))\n"
        "elif args[:2] == ['-r', '.services.api.image // empty']:\n"
        "    print(((payload.get('services') or {}).get('api') or {}).get('image', ''))\n"
        "elif args[:2] == ['-r', '.services.ui.image // empty']:\n"
        "    print(((payload.get('services') or {}).get('ui') or {}).get('image', ''))\n"
        "elif args[:2] == ['-r', '.failed // 0']:\n"
        "    print((payload.get('failed') if isinstance(payload, dict) else 0) or 0)\n"
        "else:\n"
        "    print(json.dumps(payload))\n",
    )


def test_release_script_fails_on_control_plane_http_error(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "compose" ]; then\n'
        '  printf \'{"name":"baseliner","services":{"api":{"image":"baseliner-api"},"ui":{"image":"baseliner-ui"}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_fake_jq(bin_dir / "jq")
    _write_executable(
        bin_dir / "curl",
        "#!/usr/bin/env bash\n"
        "echo 'curl: (22) The requested URL returned error: 401' >&2\n"
        "exit 22\n",
    )
    _write_executable(
        bin_dir / "k3s",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "ctr" ] && [ "$2" = "images" ] && [ "$3" = "ls" ] && [ "$4" = "-q" ]; then\n'
        "  printf 'baseliner-api:release-known-good\\n'\n"
        "  printf 'baseliner-ui:release-known-good\\n'\n"
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["CONTROL_URL"] = "https://control.example/api"
    env["CONTROL_ADMIN_KEY"] = "bad-key"

    result = subprocess.run(
        [
            "bash",
            str(repo_root / "scripts" / "release_instance_images.sh"),
            "--skip-build",
            "--skip-import",
            "--tag-suffix",
            "known-good",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "curl: (22)" in result.stderr


def test_release_script_fails_when_sync_reports_failed_instances(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "compose" ]; then\n'
        '  printf \'{"name":"baseliner","services":{"api":{"image":"baseliner-api"},"ui":{"image":"baseliner-ui"}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_fake_jq(bin_dir / "jq")
    _write_executable(
        bin_dir / "curl",
        "#!/usr/bin/env bash\n"
        'args=("$@")\n'
        "output_file=''\n"
        "write_out=''\n"
        "url=''\n"
        "for ((i=0; i<${#args[@]}; i++)); do\n"
        '  case "${args[$i]}" in\n'
        '    -o) output_file="${args[$((i+1))]}" ;;\n'
        '    -w) write_out="${args[$((i+1))]}" ;;\n'
        '    http*) url="${args[$i]}" ;;\n'
        "  esac\n"
        "done\n"
        'if [[ "$url" == *"/settings/rollout" ]]; then\n'
        '  printf \'{"stable":{"apiImage":"ok"}}\' > "$output_file"\n'
        "  printf '200'\n"
        "  exit 0\n"
        "fi\n"
        'printf \'{"environment":"prod","targeted":1,"updated":0,"failed":1,"failureReasons":{"inst-1":"boom"}}\' > "$output_file"\n'
        "printf '200'\n"
        "exit 0\n",
    )
    _write_executable(
        bin_dir / "k3s",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "ctr" ] && [ "$2" = "images" ] && [ "$3" = "ls" ] && [ "$4" = "-q" ]; then\n'
        "  printf 'baseliner-api:release-known-good\\n'\n"
        "  printf 'baseliner-ui:release-known-good\\n'\n"
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["CONTROL_URL"] = "https://control.example/api"
    env["CONTROL_ADMIN_KEY"] = "good-key"

    result = subprocess.run(
        [
            "bash",
            str(repo_root / "scripts" / "release_instance_images.sh"),
            "--skip-build",
            "--skip-import",
            "--tag-suffix",
            "known-good",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "environment sync reported failed=1" in result.stderr


def test_release_script_requires_explicit_tag_suffix_when_skipping_import(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "compose" ]; then\n'
        '  printf \'{"name":"baseliner","services":{"api":{"image":"baseliner-api"},"ui":{"image":"baseliner-ui"}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_fake_jq(bin_dir / "jq")
    _write_executable(bin_dir / "curl", "#!/usr/bin/env bash\nexit 0\n")
    _write_executable(bin_dir / "k3s", "#!/usr/bin/env bash\nexit 0\n")

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["CONTROL_URL"] = "https://control.example/api"
    env["CONTROL_ADMIN_KEY"] = "good-key"

    result = subprocess.run(
        [
            "bash",
            str(repo_root / "scripts" / "release_instance_images.sh"),
            "--skip-build",
            "--skip-import",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "--tag-suffix is required" in result.stderr


def test_release_script_requires_existing_k3s_images_when_skipping_import(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "compose" ]; then\n'
        '  printf \'{"name":"baseliner","services":{"api":{"image":"baseliner-api"},"ui":{"image":"baseliner-ui"}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_fake_jq(bin_dir / "jq")
    _write_executable(bin_dir / "curl", "#!/usr/bin/env bash\nexit 0\n")
    _write_executable(
        bin_dir / "k3s",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "ctr" ] && [ "$2" = "images" ] && [ "$3" = "ls" ] && [ "$4" = "-q" ]; then\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["CONTROL_URL"] = "https://control.example/api"
    env["CONTROL_ADMIN_KEY"] = "good-key"

    result = subprocess.run(
        [
            "bash",
            str(repo_root / "scripts" / "release_instance_images.sh"),
            "--skip-build",
            "--skip-import",
            "--tag-suffix",
            "known-good",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "k3s image not found for baseliner-api:release-known-good" in result.stderr


def test_release_script_skip_build_reuses_compose_project_images(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tag_log = tmp_path / "docker-tags.log"

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"tag_log={tag_log!s}\n"
        'if [ "$1" = "compose" ]; then\n'
        '  printf \'{"name":"review-run","services":{"api":{},"ui":{}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        'if [ "$1" = "image" ] && [ "$2" = "inspect" ]; then\n'
        '  case "$3" in\n'
        "    review-run-api) printf 'sha256:new-api\\n' ;;\n"
        "    review-run-ui) printf 'sha256:new-ui\\n' ;;\n"
        "    *) exit 1 ;;\n"
        "  esac\n"
        "  exit 0\n"
        "fi\n"
        'if [ "$1" = "tag" ]; then\n'
        '  printf \'%s -> %s\\n\' "$2" "$3" >> "$tag_log"\n'
        "  exit 0\n"
        "fi\n"
        'if [ "$1" = "save" ]; then\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_fake_jq(bin_dir / "jq")
    _write_executable(
        bin_dir / "curl",
        "#!/usr/bin/env bash\n"
        'args=("$@")\n'
        "output_file=''\n"
        "for ((i=0; i<${#args[@]}; i++)); do\n"
        '  if [ "${args[$i]}" = "-o" ]; then output_file="${args[$((i+1))]}"; fi\n'
        "done\n"
        "printf '{}' > \"$output_file\"\n"
        "printf '200'\n",
    )
    _write_executable(bin_dir / "k3s", "#!/usr/bin/env bash\nexit 0\n")

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["CONTROL_URL"] = "https://control.example/api"
    env["CONTROL_ADMIN_KEY"] = "good-key"

    result = subprocess.run(
        [
            "bash",
            str(repo_root / "scripts" / "release_instance_images.sh"),
            "--skip-build",
            "--skip-sync",
            "--tag-suffix",
            "known-good",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert tag_log.read_text(encoding="utf-8").splitlines() == [
        "sha256:new-api -> baseliner-api:release-known-good",
        "sha256:new-ui -> baseliner-ui:release-known-good",
    ]


def test_release_script_accepts_prefixed_k3s_image_names_when_skipping_import(
    tmp_path: Path,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "compose" ]; then\n'
        '  printf \'{"name":"baseliner","services":{"api":{"image":"baseliner-api"},"ui":{"image":"baseliner-ui"}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_fake_jq(bin_dir / "jq")
    _write_executable(
        bin_dir / "curl",
        "#!/usr/bin/env bash\n"
        'args=("$@")\n'
        "output_file=''\n"
        "for ((i=0; i<${#args[@]}; i++)); do\n"
        '  if [ "${args[$i]}" = "-o" ]; then output_file="${args[$((i+1))]}"; fi\n'
        "done\n"
        "printf '{}' > \"$output_file\"\n"
        "printf '200'\n",
    )
    _write_executable(
        bin_dir / "k3s",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "ctr" ] && [ "$2" = "images" ] && [ "$3" = "ls" ] && [ "$4" = "-q" ]; then\n'
        "  printf 'docker.io/library/baseliner-api:release-known-good\\n'\n"
        "  printf 'docker.io/library/baseliner-ui:release-known-good\\n'\n"
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["CONTROL_URL"] = "https://control.example/api"
    env["CONTROL_ADMIN_KEY"] = "good-key"

    result = subprocess.run(
        [
            "bash",
            str(repo_root / "scripts" / "release_instance_images.sh"),
            "--skip-build",
            "--skip-import",
            "--tag-suffix",
            "known-good",
            "--skip-sync",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_release_script_uses_sudo_fallback_for_k3s_permission_denied(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    _write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "compose" ]; then\n'
        '  printf \'{"name":"baseliner","services":{"api":{"image":"baseliner-api"},"ui":{"image":"baseliner-ui"}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_fake_jq(bin_dir / "jq")
    _write_executable(
        bin_dir / "curl",
        "#!/usr/bin/env bash\n"
        'args=("$@")\n'
        "output_file=''\n"
        "for ((i=0; i<${#args[@]}; i++)); do\n"
        '  if [ "${args[$i]}" = "-o" ]; then output_file="${args[$((i+1))]}"; fi\n'
        "done\n"
        "printf '{}' > \"$output_file\"\n"
        "printf '200'\n",
    )
    _write_executable(
        bin_dir / "k3s",
        "#!/usr/bin/env bash\n"
        'if [ "${K3S_ALLOW:-0}" != "1" ]; then\n'
        '  echo "ctr: connection error: desc = \\"transport: Error while dialing: dial unix /run/k3s/containerd/containerd.sock: connect: permission denied\\"" >&2\n'
        "  exit 1\n"
        "fi\n"
        'if [ "$1" = "ctr" ] && [ "$2" = "images" ] && [ "$3" = "ls" ] && [ "$4" = "-q" ]; then\n'
        "  printf 'baseliner-api:release-known-good\\n'\n"
        "  printf 'baseliner-ui:release-known-good\\n'\n"
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
    )
    _write_executable(
        bin_dir / "sudo",
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'if [ "$1" = "-n" ]; then\n'
        "  shift\n"
        "fi\n"
        'if [ "$1" = "true" ]; then\n'
        "  exit 0\n"
        "fi\n"
        "K3S_ALLOW=1 exec \"$@\"\n",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["CONTROL_URL"] = "https://control.example/api"
    env["CONTROL_ADMIN_KEY"] = "good-key"

    result = subprocess.run(
        [
            "bash",
            str(repo_root / "scripts" / "release_instance_images.sh"),
            "--skip-build",
            "--skip-import",
            "--tag-suffix",
            "known-good",
            "--skip-sync",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
