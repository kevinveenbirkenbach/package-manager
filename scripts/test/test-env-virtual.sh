#!/usr/bin/env bash
set -euo pipefail

IMAGE="pkgmgr-${PKGMGR_DISTRO}"

echo
echo "------------------------------------------------------------"
echo ">>> Testing VENV: ${IMAGE}"
echo "------------------------------------------------------------"

echo "[test-env-virtual] Inspect image metadata:"
docker image inspect "${IMAGE}" | sed -n '1,40p'
echo

if OUTPUT=$(docker run --rm \
    --user root \
    -e REINSTALL_PKGMGR=1 \
    -v "$(pwd):/opt/src/pkgmgr" \
    -w /opt/src/pkgmgr \
    -e NIX_CONFIG="${NIX_CONFIG}" \
    "${IMAGE}" \
    bash -l scripts/test/container/env/virtual.sh 2>&1); then

    echo "$OUTPUT"
    echo
    echo "[test-env-virtual] SUCCESS: venv-based pkgmgr works in ${IMAGE}"

else
    echo "$OUTPUT"
    echo
    echo "[test-env-virtual] ERROR: venv-based pkgmgr failed in ${IMAGE}"
    exit 1
fi
