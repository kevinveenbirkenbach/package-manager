#!/usr/bin/env bash
set -euo pipefail

echo "============================================================"
echo ">>> Running E2E tests: $PKGMGR_DISTRO"
echo "============================================================"

runtime_user="$(docker run --rm --entrypoint id "pkgmgr-${PKGMGR_DISTRO}" -un)"
if [[ "${runtime_user}" != "nix" ]]; then
  echo "[e2e] image pkgmgr-${PKGMGR_DISTRO} runs as '${runtime_user}', expected 'nix': rebuild it" >&2
  exit 1
fi
docker run --rm -e NIX_CONFIG="${NIX_CONFIG}" "pkgmgr-${PKGMGR_DISTRO}" pkgmgr --help >/dev/null

docker run --rm \
  --user root \
  -v "$(pwd):/opt/src/pkgmgr" \
  -v "pkgmgr_nix_store_${PKGMGR_DISTRO}:/nix" \
  -v "pkgmgr_nix_cache_${PKGMGR_DISTRO}:/root/.cache/nix" \
  -e REINSTALL_PKGMGR=1 \
  -e TEST_PATTERN="${TEST_PATTERN}" \
  -e NIX_CONFIG="${NIX_CONFIG}" \
  -e PIP_RETRIES=10 \
  -e PIP_DEFAULT_TIMEOUT=60 \
  --workdir /opt/src/pkgmgr \
  "pkgmgr-${PKGMGR_DISTRO}" \
  bash -l scripts/test/container/e2e.sh
