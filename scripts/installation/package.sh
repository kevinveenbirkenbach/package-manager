#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck disable=SC1091
source "${SCRIPT_DIR}/os_resolver.sh"

OS_ID="$(osr_get_os_id)"

echo "[package] Detected OS: ${OS_ID}"

if ! osr_is_supported "${OS_ID}"; then
  echo "[package] Unsupported OS: ${OS_ID}"
  exit 1
fi

PKG_SCRIPT="$(osr_script_path_for "${SCRIPT_DIR}" "${OS_ID}" "package")"

if [[ ! -f "${PKG_SCRIPT}" ]]; then
  echo "[package] Package script not found: ${PKG_SCRIPT}"
  exit 1
fi

echo "[package] Executing: ${PKG_SCRIPT}"
bash "${PKG_SCRIPT}"

echo "[package] Setting up Nix, which the installed pkgmgr runs through..."
if ! bash "${SCRIPT_DIR}/../nix/init.sh"; then
  echo "[package] ERROR: The package is installed, but the set-up of Nix failed. The lines above name the reason." >&2
  echo "[package] When it is solved, type again: sudo make install" >&2
  exit 1
fi

# Param: PKGMGR_BUILDS_IMAGE - when set, the first start is left out, because an image would keep all it loads.
if [[ ! -v PKGMGR_BUILDS_IMAGE ]]; then
  echo "[package] Starting pkgmgr for the first time..."
  /usr/bin/pkgmgr --version
fi
