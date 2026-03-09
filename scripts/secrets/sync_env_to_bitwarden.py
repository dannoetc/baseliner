#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SECRET_INCLUDE_RE = re.compile(
    r"(SECRET|PASSWORD|TOKEN|PEPPER|DATABASE_URL|_ADMIN_KEY$|_CLIENT_SECRET$|_API_KEY$|_KEY$)",
    re.IGNORECASE,
)
SECRET_EXCLUDE_RE = re.compile(
    r"(_SITE_KEY$|_KEY_PREFIX$|_SECRET_NAME$|^CONTROL_API_TOKENS$)",
    re.IGNORECASE,
)


@dataclass
class SecretCandidate:
    key: str
    value: str


def _run(cmd: list[str], *, retries: int = 8) -> str:
    attempt = 0
    while True:
        proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
        if proc.returncode == 0:
            return proc.stdout
        stderr = proc.stderr or ""
        # Bitwarden service occasionally returns 429 while creating many secrets.
        if "429 Too Many Requests" in stderr and attempt < retries:
            sleep_seconds = min(1 + attempt, 5)
            time.sleep(sleep_seconds)
            attempt += 1
            continue
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{stderr}")


def _parse_env(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in raw_line:
            continue
        key, value = raw_line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if (value.startswith('"') and value.endswith('"')) or (
            value.startswith("'") and value.endswith("'")
        ):
            value = value[1:-1]
        result[key] = value
    return result


def _is_secret_key(key: str) -> bool:
    if SECRET_EXCLUDE_RE.search(key):
        return False
    return bool(SECRET_INCLUDE_RE.search(key))


def _collect_secrets(env_values: dict[str, str]) -> list[SecretCandidate]:
    out: list[SecretCandidate] = []
    for key, value in env_values.items():
        if not value:
            continue
        if not _is_secret_key(key):
            continue
        out.append(SecretCandidate(key=key, value=value))
    return out


def _load_token(token_file: Path) -> str:
    token = token_file.read_text(encoding="utf-8").strip()
    if not token:
        raise RuntimeError(f"empty access token file: {token_file}")
    return token


def _bws_json(bws_bin: str, token: str, args: list[str]) -> Any:
    stdout = _run([bws_bin, *args, "--access-token", token, "--output", "json"])
    return json.loads(stdout)


def _ensure_project_id(bws_bin: str, token: str, project_name: str, project_id: str | None) -> str:
    if project_id:
        return project_id
    projects = _bws_json(bws_bin, token, ["project", "list"])
    for item in projects:
        if str(item.get("name", "")).strip() == project_name:
            found = str(item.get("id", "")).strip()
            if found:
                return found
    created = _bws_json(bws_bin, token, ["project", "create", project_name])
    created_id = str(created.get("id", "")).strip()
    if not created_id:
        raise RuntimeError("failed to create Bitwarden project")
    return created_id


def _secret_map_by_key(bws_bin: str, token: str, project_id: str) -> dict[str, dict[str, Any]]:
    listed = _bws_json(bws_bin, token, ["secret", "list", project_id])
    mapped: dict[str, dict[str, Any]] = {}
    for item in listed:
        key = str(item.get("key", "")).strip()
        sid = str(item.get("id", "")).strip()
        if key and sid:
            mapped[key] = item
    return mapped


def _upsert_secrets(
    bws_bin: str,
    token: str,
    project_id: str,
    candidates: list[SecretCandidate],
) -> tuple[list[dict[str, str]], int, int]:
    existing = _secret_map_by_key(bws_bin, token, project_id)
    created = 0
    updated = 0
    mapped_rows: list[dict[str, str]] = []
    for cand in candidates:
        current = existing.get(cand.key)
        if current:
            sid = str(current["id"])
            _run(
                [
                    bws_bin,
                    "secret",
                    "edit",
                    sid,
                    "--value",
                    cand.value,
                    "--access-token",
                    token,
                    "--output",
                    "none",
                ]
            )
            updated += 1
        else:
            created_payload = _bws_json(
                bws_bin,
                token,
                [
                    "secret",
                    "create",
                    cand.key,
                    cand.value,
                    project_id,
                    "--note",
                    "synced-from-.env",
                ],
            )
            sid = str(created_payload.get("id", "")).strip()
            if not sid:
                raise RuntimeError(f"failed to create secret for key {cand.key}")
            created += 1
        mapped_rows.append({"env": cand.key, "secret_id": sid})
    return mapped_rows, created, updated


def _write_map_file(map_file: Path, rows: list[dict[str, str]]) -> None:
    map_file.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Baseliner env -> Bitwarden secret id map",
        "# Generated by scripts/secrets/sync_env_to_bitwarden.py",
    ]
    for row in rows:
        lines.append(f"{row['env']}={row['secret_id']}")
    map_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_export_json(
    export_file: Path, project_id: str, rows: list[dict[str, str]], env_values: dict[str, str]
) -> None:
    export_file.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": "bitwarden-secrets-v1",
        "projectId": project_id,
        "secrets": [
            {
                "key": row["env"],
                "value": env_values[row["env"]],
                "secretId": row["secret_id"],
                "note": "synced-from-.env",
            }
            for row in rows
        ],
    }
    export_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(export_file, 0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync .env secrets to Bitwarden Secrets Manager")
    parser.add_argument("--env-file", default=".env")
    parser.add_argument(
        "--token-file",
        default="/etc/baseliner/secrets/control_bitwarden_access_token",
    )
    parser.add_argument("--bws-bin", default="bws")
    parser.add_argument("--project-name", default="baseliner-control-plane")
    parser.add_argument("--project-id", default="")
    parser.add_argument("--map-file", default="scripts/secrets/bitwarden-control-plane.map")
    parser.add_argument(
        "--export-json",
        default="/etc/baseliner/secrets/bitwarden-control-plane-export.json",
    )
    args = parser.parse_args()

    env_file = Path(args.env_file).resolve()
    token_file = Path(args.token_file).resolve()
    map_file = Path(args.map_file).resolve()
    export_file = Path(args.export_json).resolve()

    env_values = _parse_env(env_file)
    candidates = _collect_secrets(env_values)
    if not candidates:
        print("No candidate secrets discovered in .env")
        return 0

    token = _load_token(token_file)
    project_id = _ensure_project_id(args.bws_bin, token, args.project_name, args.project_id or None)
    rows, created, updated = _upsert_secrets(args.bws_bin, token, project_id, candidates)
    rows.sort(key=lambda item: item["env"])
    _write_map_file(map_file, rows)
    _write_export_json(export_file, project_id, rows, env_values)

    print(
        json.dumps(
            {
                "project_id": project_id,
                "secret_count": len(rows),
                "created": created,
                "updated": updated,
                "map_file": str(map_file),
                "export_json": str(export_file),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
