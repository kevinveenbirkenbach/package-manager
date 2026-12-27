#!/usr/bin/env bash
set -euo pipefail

echo "[ubuntu/package] Building Ubuntu (Debian-style) package..."

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"

# shellcheck source=./scripts/installation/sources.sh
source "${SCRIPT_DIR}/../sources.sh"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT
BUILD_ROOT="${WORK_DIR}/package-manager"

echo "[ubuntu/package] Syncing project sources to ${BUILD_ROOT}..."
mkdir "${BUILD_ROOT}"
copy_sources "${PROJECT_ROOT}" "${BUILD_ROOT}"

echo "[ubuntu/package] Moving packaging/debian to debian/..."
mv "${BUILD_ROOT}/packaging/debian" "${BUILD_ROOT}/debian"

cd "${BUILD_ROOT}"

echo "[ubuntu/package] Running dpkg-buildpackage..."
dpkg-buildpackage -us -uc -b

echo "[ubuntu/package] Installing generated DEB package..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y ./../package-manager_*.deb
rm -rf /var/lib/apt/lists/*

echo "[ubuntu/package] Done."
