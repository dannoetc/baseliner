import hashlib
import uuid
from pathlib import Path

from baseliner_agent.agent import _hydrate_powershell_script_refs

DETECT_SCRIPT = "Write-Output 'detect'"
REMEDIATE_SCRIPT = "Write-Output 'remediate'"
DETECT_SHA256 = '1937fb7e1fa148cc67323ade3ecac5b12ae6069da27d647ebf3b749e768ed0a9'
REMEDIATE_SHA256 = 'ab2954f5e37f94c3f16907225c4241e6e823182c9eda59539fe66e7a4020d3b3'


class _Resp:
    def __init__(self, status_code: int, data: dict, headers: dict | None = None):
        self.status_code = status_code
        self.data = data
        self.headers = headers or {}


class _Client:
    def __init__(self, det_id: str, rem_id: str):
        self.det_id = det_id
        self.rem_id = rem_id
        self.seen: list[tuple[str, str]] = []

    def request_json(self, method: str, path: str, payload=None, timeout_s: int | None = None, **kwargs):
        self.seen.append((method, path))

        det_suffix = f"items/{self.det_id}/script?kind=detect"
        rem_suffix = f"items/{self.rem_id}/script?kind=install"

        if det_suffix in path:
            body = DETECT_SCRIPT
            sha = DETECT_SHA256
        elif rem_suffix in path:
            body = REMEDIATE_SCRIPT
            sha = REMEDIATE_SHA256
        else:
            raise AssertionError(f"Unexpected request path: {path}")

        return _Resp(200, {"script": body, "sha256": sha}, headers={})


def test_script_powershell_ref_kind_normalization(tmp_path: Path):
    det_id = str(uuid.uuid4())
    rem_id = str(uuid.uuid4())
    client = _Client(det_id=det_id, rem_id=rem_id)

    run_log = tmp_path / "run.jsonl"
    run_log.write_text("", encoding="utf-8")

    resources = [
        {
            "type": "script.powershell",
            "resource_id": "s1",
            "detect_ref": {"id": det_id, "kind": "detect", "sha256": DETECT_SHA256},
            # Historical UI bug: kind was sent as "remediate"; agent should treat as "install"
            "remediate_ref": {"id": rem_id, "kind": "remediate", "sha256": REMEDIATE_SHA256},
        }
    ]

    hydrated = _hydrate_powershell_script_refs(
        client=client,
        server="https://example.invalid",
        state_dir=tmp_path,
        resources=resources,
        local_run_id="run-1",
        run_log=run_log,
        http_log_fn=None,
    )

    assert isinstance(hydrated, list)
    assert hydrated[0]["type"] == "script.powershell"
    assert hydrated[0]["detect"].strip() == DETECT_SCRIPT
    assert hydrated[0]["remediate"].strip() == REMEDIATE_SCRIPT

    paths = [p for _, p in client.seen]
    assert any(f"items/{det_id}/script?kind=detect" in p for p in paths)
    assert any(f"items/{rem_id}/script?kind=install" in p for p in paths)
    assert not any("kind=remediate" in p for p in paths)
