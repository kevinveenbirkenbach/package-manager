#!/usr/bin/env bash
set -euo pipefail

# Param: E2E_FOLDER - every_distro or only_<distribution>; empty runs both.
E2E_FOLDER="${E2E_FOLDER:-}"

echo "============================================================"
echo ">>> Running E2E tests: $PKGMGR_DISTRO ${E2E_FOLDER}"
echo "============================================================"

runtime_user="$(docker run --rm --entrypoint id "pkgmgr-${PKGMGR_DISTRO}" -un)"
if [[ "${runtime_user}" != "nix" ]]; then
  echo "[e2e] image pkgmgr-${PKGMGR_DISTRO} runs as '${runtime_user}', expected 'nix': rebuild it" >&2
  exit 1
fi

cd tests/e2e
unplaced="$(find . -name 'test_*.py' -not -path './every_distro/*/*' -not -path './only_*/*')"
if [[ -n "${unplaced}" ]]; then
  echo "[e2e] no distribution runs these tests, move them to every_distro/<suite> or only_<distribution>:" >&2
  echo "${unplaced}" >&2
  exit 1
fi
for folder in only_*; do
  if [[ ! -d "../../scripts/installation/${folder#only_}" ]]; then
    echo "[e2e] tests/e2e/${folder} names no known distribution, so nothing would run it" >&2
    exit 1
  fi
done
unseen="$(find every_distro only_* -mindepth 1 -type d -not -name __pycache__ -not -exec test -e '{}/__init__.py' ';' -print)"
if [[ -n "${unseen}" ]]; then
  echo "[e2e] unittest passes over these folders, give them an __init__.py:" >&2
  echo "${unseen}" >&2
  exit 1
fi
suites=()
for suite in every_distro/* "only_${PKGMGR_DISTRO}"; do
  [[ -d "${suite}" ]] || continue
  [[ -z "${E2E_FOLDER}" || "${suite%%/*}" == "${E2E_FOLDER}" ]] || continue
  [[ -n "$(find "${suite}" -name "${TEST_PATTERN}")" ]] && suites+=("${suite}")
done
cd ../..
if [[ ${#suites[@]} -eq 0 ]]; then
  echo "[e2e] no test for ${PKGMGR_DISTRO} ${E2E_FOLDER} matches '${TEST_PATTERN}'" >&2
  exit 1
fi

label="pkgmgr-e2e=$(</proc/sys/kernel/random/uuid)"
# Exception: the removal of all that Nix wrote takes as long as some tests, so
# it goes on in the background.
trap 'docker ps --all --quiet --filter "label=${label}" | xargs --no-run-if-empty docker rm --force >/dev/null 2>&1 &' EXIT

run_smoke() {
  docker run --label "${label}" -e NIX_CONFIG="${NIX_CONFIG}" "pkgmgr-${PKGMGR_DISTRO}" pkgmgr --help >/dev/null
}

run_suite() {
  local suite="$1"
  # Exception: the containers share one checkout, and each of them packages it:
  # a bytecode file that another one replaces meanwhile would break the copy.
  docker run \
    --label "${label}" \
    --user root \
    -v "$(pwd):/opt/src/pkgmgr" \
    -e PYTHONDONTWRITEBYTECODE=1 \
    -e REINSTALL_PKGMGR=1 \
    -e TESTS_MUST_RUN=1 \
    -e TEST_PATTERN="${TEST_PATTERN}" \
    -e NIX_CONFIG="${NIX_CONFIG}" \
    -e PIP_RETRIES=10 \
    -e PIP_DEFAULT_TIMEOUT=60 \
    --workdir /opt/src/pkgmgr \
    "pkgmgr-${PKGMGR_DISTRO}" \
    bash -l scripts/test/container/e2e.sh "tests/e2e/${suite}" 2>&1 | sed --unbuffered "s|^|[${suite}] |"
}

declare -A jobs
if [[ "${E2E_FOLDER}" == only_* ]]; then
  echo "[e2e] the first start as user nix is left to the job that runs every_distro"
else
  run_smoke &
  jobs[smoke]=$!
fi
for suite in "${suites[@]}"; do
  run_suite "${suite}" &
  jobs[${suite}]=$!
done

failed=0
for name in "${!jobs[@]}"; do
  wait "${jobs[${name}]}" || { echo "[e2e] ${name} failed on ${PKGMGR_DISTRO}" >&2; failed=1; }
done
exit "${failed}"
