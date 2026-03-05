#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/../.." && pwd)"

payload_dir="${repo_root}/tmp/intune-src"
manifest_path="${payload_dir}/manifest.txt"
updater_path="${repo_root}/scripts/agent/Update-BaselinerAgent.ps1"
version_file="${repo_root}/agent/src/baseliner_agent/__init__.py"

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
)

agent_version="$(awk -F'"' '/^__version__ = "/ { print $2; exit }' "${version_file}")"
if [[ -z "${agent_version}" ]]; then
  echo "unable to parse agent version from ${version_file}" >&2
  exit 1
fi
release_version="${BASELINER_AGENT_RELEASE_VERSION:-${agent_version}}"

commit_ref="${1:-$(git -C "${repo_root}" rev-parse HEAD)}"
repo_slug="${BASELINER_AGENT_REPO:-dannoetc/baseliner}"
download_url="https://raw.githubusercontent.com/${repo_slug}/${commit_ref}/scripts/agent/Update-BaselinerAgent.ps1"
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
