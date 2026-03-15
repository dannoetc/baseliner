#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/../.." && pwd)"

payload_dir="${repo_root}/tmp/intune-src"
manifest_path="${payload_dir}/manifest.txt"
hash_manifest_path="${payload_dir}/manifest.sha256"
updater_path="${repo_root}/scripts/agent/Update-BaselinerAgent.ps1"
version_file="${repo_root}/agent/src/baseliner_agent/__init__.py"
publish_dir="${BASELINER_AGENT_PUBLISH_DIR:-${repo_root}/feed-data/agent/latest}"

if [[ ! -d "${payload_dir}" ]]; then
  echo "missing payload directory: ${payload_dir}" >&2
  exit 1
fi
if [[ ! -f "${updater_path}" ]]; then
  echo "missing updater script: ${updater_path}" >&2
  exit 1
fi

(
  cd "${payload_dir}"
  find . -type f ! -name "manifest.txt" -printf "%P\n" | LC_ALL=C sort > "${manifest_path}"
  while IFS= read -r rel; do
    [[ -n "${rel}" ]] || continue
    sha256sum "${rel}"
  done < "${manifest_path}" > "${hash_manifest_path}"
)

rm -rf "${publish_dir}"
mkdir -p "${publish_dir}"
cp -a "${payload_dir}/." "${publish_dir}/"
cp -f "${updater_path}" "${publish_dir}/Update-BaselinerAgent.ps1"

agent_version="$(awk -F'"' '/^__version__ = "/ { print $2; exit }' "${version_file}")"
if [[ -z "${agent_version}" ]]; then
  echo "unable to parse agent version from ${version_file}" >&2
  exit 1
fi
release_version="${BASELINER_AGENT_RELEASE_VERSION:-${agent_version}}"

feed_domain="${BASELINER_AGENT_FEED_DOMAIN:-baselinerops.com}"
artifact_path="${BASELINER_AGENT_ARTIFACT_PATH:-agent/latest/Update-BaselinerAgent.ps1}"
download_url="${BASELINER_AGENT_ARTIFACT_URL:-https://${feed_domain}/${artifact_path}}"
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
  "active": true
}
EOF
