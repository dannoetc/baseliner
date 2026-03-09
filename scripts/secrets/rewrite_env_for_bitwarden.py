#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import re
from pathlib import Path

SECRET_INCLUDE_RE = re.compile(
    r"(SECRET|PASSWORD|TOKEN|PEPPER|DATABASE_URL|_ADMIN_KEY$|_CLIENT_SECRET$|_API_KEY$|_KEY$)",
    re.IGNORECASE,
)
SECRET_EXCLUDE_RE = re.compile(
    r"(_SITE_KEY$|_KEY_PREFIX$|_SECRET_NAME$|^CONTROL_API_TOKENS$)",
    re.IGNORECASE,
)


def is_secret_key(key: str) -> bool:
    if SECRET_EXCLUDE_RE.search(key):
        return False
    return bool(SECRET_INCLUDE_RE.search(key))


def normalize_line(key: str, value: str) -> str:
    return f"{key}={value}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Blank .env secrets and enable Bitwarden prerunner"
    )
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--map-file", default="scripts/secrets/bitwarden-control-plane.map")
    parser.add_argument(
        "--token-file",
        default="/etc/baseliner/secrets/control_bitwarden_access_token",
    )
    parser.add_argument("--bws-bin", default="/usr/local/bin/bws")
    args = parser.parse_args()

    env_file = Path(args.env_file).resolve()
    lines = env_file.read_text(encoding="utf-8").splitlines()
    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup = env_file.with_suffix(env_file.suffix + f".bak.{timestamp}")
    backup.write_text("\n".join(lines) + "\n", encoding="utf-8")

    rewritten: list[str] = []
    seen: set[str] = set()
    blanked: list[str] = []

    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in raw:
            rewritten.append(raw)
            continue
        key, _ = raw.split("=", 1)
        key = key.strip()
        seen.add(key)
        if is_secret_key(key):
            rewritten.append(normalize_line(key, ""))
            blanked.append(key)
        else:
            rewritten.append(raw)

    required_pairs = {
        "CONTROL_BITWARDEN_ENABLED": "true",
        "CONTROL_BITWARDEN_CLI_BIN": args.bws_bin,
        "CONTROL_BITWARDEN_MAP_FILE": args.map_file,
        "CONTROL_BITWARDEN_ACCESS_TOKEN_FILE": args.token_file,
    }

    for idx, raw in enumerate(rewritten):
        if "=" not in raw:
            continue
        key = raw.split("=", 1)[0].strip()
        if key in required_pairs:
            rewritten[idx] = normalize_line(key, required_pairs[key])
            required_pairs.pop(key)

    if required_pairs:
        rewritten.append("")
        rewritten.append("# Bitwarden Secrets Manager runtime resolution")
        for key, value in required_pairs.items():
            rewritten.append(normalize_line(key, value))

    env_file.write_text("\n".join(rewritten) + "\n", encoding="utf-8")
    print(
        f"rewritten={env_file}\nbackup={backup}\nblanked_count={len(blanked)}\n"
        + "blanked_keys="
        + ",".join(sorted(blanked))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
