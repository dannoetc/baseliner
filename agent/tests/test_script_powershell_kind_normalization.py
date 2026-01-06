import hashlib
from pathlib import Path

from baseliner_agent.agent import _hydrate_powershell_script_refs


class _Resp:
    def __init__(self, status_code: int, data: dict, headers: dict | None = None):
        self.status_code = status_code
        self.data = data
        self.headers = headers or {}


class _Client:
    def __init__(self):
        self.seen = []

    def request_json(self, method: str, path: str, payload=None, timeout_s: int | None = None):
        # Record what the agent asked for so we can assert kind normalization.
        self.seen.append((method, path))

        # Expect:
        # - detect_ref id=det kind=detect
        # - remediate_ref id=rem kind=install (even if policy says kind=remediate)
        if "items/det/script?kind=detect" in path:
            script = "Write-Output 'detect'"
        elif "items/rem/script?kind=install" in path:
            script = "Write-Output 'remediate'"
        else:
            raise AssertionError(f"Unexpected request path: {path}")

        sha = hashlib.sha256(script.encode("utf-8")).hexdigest()
        return _Resp(200, {"script": script, "sha256": sha}, headers={})


def test_script_powershell_ref_kind_normalization(tmp_path: Path):
    client = _Client()

    run_log = tmp_path / "run.jsonl"
    # Create file so appends work on Windows too.
    run_log.write_text("", encoding="utf-8")

    resources = [
        {
            "type": "script.powershell",
            "resource_id": "s1",
            "detect_ref": {"id": "det", "kind": "detect"},
            # Historical UI bug: kind was sent as "remediate"; agent should treat as "install"
            "remediate_ref": {"id": "rem", "kind": "remediate"},
        }
    ]

    hydrated, swlib_cache_changed, scriptlib_cache_changed = _hydrate_powershell_script_refs(
        client=client,
        server="https://example.invalid",
        state_dir=tmp_path,
        resources=resources,
        local_run_id="run-1",
        run_log=run_log,
        http_log_fn=None,
    )

    assert swlib_cache_changed is False
    assert scriptlib_cache_changed is True

    assert hydrated[0]["type"] == "script.powershell"
    assert "detect" in hydrated[0]
    assert "remediate" in hydrated[0]

    # Strong assertion: we never hit kind=remediate on the wire.
    paths = [p for _, p in client.seen]
    assert any("items/det/script?kind=detect" in p for p in paths)
    assert any("items/rem/script?kind=install" in p for p in paths)
    assert not any("kind=remediate" in p for p in paths)
