#!/usr/bin/env bash
set -euo pipefail

echo "[debian/package] Building Debian package..."

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"

# shellcheck source=./scripts/installation/sources.sh
source "${SCRIPT_DIR}/../sources.sh"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT
BUILD_ROOT="${WORK_DIR}/package-manager"

echo "[debian/package] Syncing project sources to ${BUILD_ROOT}..."
mkdir "${BUILD_ROOT}"
copy_sources "${PROJECT_ROOT}" "${BUILD_ROOT}"

echo "[debian/package] Moving packaging/debian to debian/..."
mv "${BUILD_ROOT}/packaging/debian" "${BUILD_ROOT}/debian"

cd "${BUILD_ROOT}"

echo "[debian/package] Running dpkg-buildpackage..."
dpkg-buildpackage -us -uc -b

echo "[debian/package] Installing generated DEB package..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y ./../package-manager_*.deb
rm -rf /var/lib/apt/lists/*

echo "[debian/package] Done."
