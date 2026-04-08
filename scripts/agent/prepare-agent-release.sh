#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/../.." && pwd)"

payload_dir="${BASELINER_AGENT_PAYLOAD_DIR:-${repo_root}/tmp/intune-src}"
manifest_path="${payload_dir}/manifest.txt"
hash_manifest_path="${payload_dir}/manifest.sha256"
updater_path="${BASELINER_AGENT_UPDATER_PATH:-${repo_root}/scripts/agent/Update-BaselinerAgent.ps1}"
version_file="${BASELINER_AGENT_VERSION_FILE:-${repo_root}/agent/src/baseliner_agent/__init__.py}"
repair_path="${repo_root}/agent/packaging/Repair-BaselinerAgent.ps1"

if [[ ! -d "${payload_dir}" ]]; then
  echo "missing payload directory: ${payload_dir}" >&2
  exit 1
fi
if [[ ! -f "${updater_path}" ]]; then
  echo "missing updater script: ${updater_path}" >&2
  exit 1
fi
if [[ ! -f "${repair_path}" ]]; then
  echo "missing repair script: ${repair_path}" >&2
  exit 1
fi

normalize_published_tree() {
  local target_dir="$1"
  chmod 755 "${target_dir}"
  find "${target_dir}" -type d -exec chmod 755 {} +
  find "${target_dir}" -type f -exec chmod 644 {} +
}

write_manifest_hashes() {
  local target_dir="$1"
  (
    cd "${target_dir}"
    find . -type f \
      ! -name "manifest.txt" \
      ! -name "manifest.sha256" \
      ! -name "baseliner-agent-bundle.zip" \
      ! -name "baseliner-agent-bundle.zip.sha256" \
      -printf "%P\n" | LC_ALL=C sort > "manifest.txt"
    while IFS= read -r rel; do
      [[ -n "${rel}" ]] || continue
      sha256sum "${rel}"
    done < "manifest.txt" > "manifest.sha256"
  )
}

pick_python() {
  if command -v python3 >/dev/null 2>&1; then
    echo "python3"
    return
  fi
  if command -v python >/dev/null 2>&1; then
    echo "python"
    return
  fi
  echo "missing python or python3 for bundle zip generation" >&2
  exit 1
}

create_bundle_zip() {
  local source_dir="$1"
  local output_path="$2"
  local pybin
  pybin="$(pick_python)"
  "${pybin}" - "$source_dir" "$output_path" <<'PY'
from pathlib import Path
import sys
import zipfile

source = Path(sys.argv[1])
output = Path(sys.argv[2])
output.parent.mkdir(parents=True, exist_ok=True)

with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        if path.name == output.name or path.name == output.name + ".sha256":
            continue
        zf.write(path, path.relative_to(source).as_posix())
PY
}

write_bundle_hash() {
  local bundle_path="$1"
  local bundle_hash
  bundle_hash="$(sha256sum "${bundle_path}" | awk '{print $1}')"
  printf '%s *%s\n' "${bundle_hash}" "$(basename "${bundle_path}")" > "${bundle_path}.sha256"
}

write_manifest_hashes "${payload_dir}"

agent_version="$(awk -F'"' '/^__version__ = "/ { print $2; exit }' "${version_file}")"
if [[ -z "${agent_version}" ]]; then
  echo "unable to parse agent version from ${version_file}" >&2
  exit 1
fi
release_version="${BASELINER_AGENT_RELEASE_VERSION:-${agent_version}}"

publish_root="${BASELINER_AGENT_PUBLISH_ROOT:-${repo_root}/feed-data/agent}"
latest_dir="${BASELINER_AGENT_LATEST_DIR:-${publish_root}/latest}"
versioned_dir="${BASELINER_AGENT_VERSIONED_DIR:-${publish_root}/releases/${release_version}}"
latest_stage_dir="${publish_root}/.latest-stage-${release_version}-$$"
latest_backup_dir="${publish_root}/.latest-backup-${release_version}-$$"

rm -rf "${versioned_dir}"
mkdir -p "${versioned_dir}"
cp -a "${payload_dir}/." "${versioned_dir}/"
cp -f "${updater_path}" "${versioned_dir}/Update-BaselinerAgent.ps1"
cp -f "${repair_path}" "${versioned_dir}/Repair-BaselinerAgent.ps1"
write_manifest_hashes "${versioned_dir}"
create_bundle_zip "${versioned_dir}" "${versioned_dir}/baseliner-agent-bundle.zip"
write_bundle_hash "${versioned_dir}/baseliner-agent-bundle.zip"
normalize_published_tree "${versioned_dir}"

rm -rf "${latest_stage_dir}" "${latest_backup_dir}"
mkdir -p "${latest_stage_dir}"
cp -a "${payload_dir}/." "${latest_stage_dir}/"
cp -f "${updater_path}" "${latest_stage_dir}/Update-BaselinerAgent.ps1"
cp -f "${repair_path}" "${latest_stage_dir}/Repair-BaselinerAgent.ps1"
write_manifest_hashes "${latest_stage_dir}"
create_bundle_zip "${latest_stage_dir}" "${latest_stage_dir}/baseliner-agent-bundle.zip"
write_bundle_hash "${latest_stage_dir}/baseliner-agent-bundle.zip"
normalize_published_tree "${latest_stage_dir}"
mkdir -p "$(dirname "${latest_dir}")"
if [[ -d "${latest_dir}" ]]; then
  mv "${latest_dir}" "${latest_backup_dir}"
fi
mv "${latest_stage_dir}" "${latest_dir}"
rm -rf "${latest_backup_dir}"

feed_base_url="${BASELINER_AGENT_FEED_BASE_URL:-https://feed.baseliner.online/agent}"
latest_payload_base_url="${BASELINER_AGENT_LATEST_BASE_URL:-${feed_base_url}/latest}"
versioned_payload_base_url="${BASELINER_AGENT_VERSIONED_BASE_URL:-${feed_base_url}/releases/${release_version}}"
latest_artifact_url="${latest_payload_base_url}/Update-BaselinerAgent.ps1"
versioned_artifact_url="${versioned_payload_base_url}/Update-BaselinerAgent.ps1"
latest_bundle_url="${latest_payload_base_url}/baseliner-agent-bundle.zip"
versioned_bundle_url="${versioned_payload_base_url}/baseliner-agent-bundle.zip"
download_url="${BASELINER_AGENT_ARTIFACT_URL:-${versioned_artifact_url}}"
sha256="$(sha256sum "${updater_path}" | awk '{print $1}')"
size_bytes="$(wc -c < "${updater_path}" | tr -d ' ')"

cat <<EOF
{
  "version": "${release_version}",
  "channel": "stable",
  "artifact_storage_key": "${download_url}",
  "sha256": "${sha256}",
  "size_bytes": ${size_bytes},
  "installer_kind": "powershell_installer",
  "metadata": {
    "payload_base_url": "${versioned_payload_base_url}",
    "manifest_url": "${versioned_payload_base_url}/manifest.txt",
    "hash_manifest_url": "${versioned_payload_base_url}/manifest.sha256",
    "versioned_payload_base_url": "${versioned_payload_base_url}",
    "versioned_manifest_url": "${versioned_payload_base_url}/manifest.txt",
    "versioned_hash_manifest_url": "${versioned_payload_base_url}/manifest.sha256",
    "latest_payload_base_url": "${latest_payload_base_url}",
    "latest_manifest_url": "${latest_payload_base_url}/manifest.txt",
    "latest_hash_manifest_url": "${latest_payload_base_url}/manifest.sha256",
    "latest_artifact_url": "${latest_artifact_url}",
    "versioned_artifact_url": "${versioned_artifact_url}",
    "latest_bundle_url": "${latest_bundle_url}",
    "latest_bundle_hash_url": "${latest_bundle_url}.sha256",
    "versioned_bundle_url": "${versioned_bundle_url}",
    "versioned_bundle_hash_url": "${versioned_bundle_url}.sha256"
  },
  "active": true
}
EOF
