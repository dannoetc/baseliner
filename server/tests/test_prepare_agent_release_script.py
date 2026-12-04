from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path


def test_prepare_agent_release_publishes_versioned_and_latest(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "agent" / "prepare-agent-release.sh"

    payload_dir = tmp_path / "payload"
    payload_dir.mkdir(parents=True, exist_ok=True)
    (payload_dir / "baseliner-agent.exe").write_bytes(b"MZ-test-agent")
    (payload_dir / "runtime.dll").write_bytes(b"runtime")
    nested_dir = payload_dir / "_internal"
    nested_dir.mkdir()
    (nested_dir / "helper.bin").write_bytes(b"helper")
    payload_dir.chmod(0o700)
    nested_dir.chmod(0o700)
    (payload_dir / "baseliner-agent.exe").chmod(0o600)
    (payload_dir / "runtime.dll").chmod(0o600)
    (nested_dir / "helper.bin").chmod(0o600)

    updater_path = tmp_path / "Update-BaselinerAgent.ps1"
    updater_path.write_text("Write-Host 'update'\n", encoding="utf-8")

    version_file = tmp_path / "__init__.py"
    version_file.write_text('__version__ = "9.9.9"\n', encoding="utf-8")

    publish_root = tmp_path / "feed-data" / "agent"
    env = {
        **os.environ,
        "BASELINER_AGENT_PAYLOAD_DIR": str(payload_dir),
        "BASELINER_AGENT_UPDATER_PATH": str(updater_path),
        "BASELINER_AGENT_VERSION_FILE": str(version_file),
        "BASELINER_AGENT_PUBLISH_ROOT": str(publish_root),
        "BASELINER_AGENT_FEED_BASE_URL": "https://feed.example.com/agent",
    }

    result = subprocess.run(
        ["bash", str(script_path)],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )

    payload = json.loads(result.stdout)
    assert payload["version"] == "9.9.9"
    assert payload["artifact_storage_key"] == (
        "https://feed.example.com/agent/releases/9.9.9/Update-BaselinerAgent.ps1"
    )
    assert (
        payload["metadata"]["payload_base_url"] == "https://feed.example.com/agent/releases/9.9.9"
    )
    assert payload["metadata"]["latest_payload_base_url"] == "https://feed.example.com/agent/latest"
    assert payload["metadata"]["versioned_artifact_url"] == (
        "https://feed.example.com/agent/releases/9.9.9/Update-BaselinerAgent.ps1"
    )

    assert (publish_root / "latest" / "manifest.txt").exists()
    assert (publish_root / "latest" / "manifest.sha256").exists()
    assert (publish_root / "latest" / "Update-BaselinerAgent.ps1").exists()
    assert (publish_root / "latest" / "baseliner-agent.exe").exists()

    assert (publish_root / "releases" / "9.9.9" / "manifest.txt").exists()
    assert (publish_root / "releases" / "9.9.9" / "manifest.sha256").exists()
    assert (publish_root / "releases" / "9.9.9" / "Update-BaselinerAgent.ps1").exists()
    assert (publish_root / "releases" / "9.9.9" / "baseliner-agent.exe").exists()
    assert stat.S_IMODE((publish_root / "latest").stat().st_mode) == 0o755
    assert stat.S_IMODE((publish_root / "latest" / "_internal").stat().st_mode) == 0o755
    assert stat.S_IMODE((publish_root / "latest" / "baseliner-agent.exe").stat().st_mode) == 0o644
    assert (
        stat.S_IMODE((publish_root / "latest" / "_internal" / "helper.bin").stat().st_mode) == 0o644
    )
    assert stat.S_IMODE((publish_root / "releases" / "9.9.9").stat().st_mode) == 0o755
    assert stat.S_IMODE((publish_root / "releases" / "9.9.9" / "_internal").stat().st_mode) == 0o755
    assert (
        stat.S_IMODE((publish_root / "releases" / "9.9.9" / "baseliner-agent.exe").stat().st_mode)
        == 0o644
    )
