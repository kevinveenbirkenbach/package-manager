#!/usr/bin/env bash
set -euo pipefail

# Param: suite ($1) - tests/unit, tests/integration or tests/docker.
# Param: TESTS_MUST_RUN - 1 lets a skipped test fail the run.
suite="$1"

echo "============================================================"
echo ">>> Running ${suite} on this machine: $(python3 --version)"
echo "============================================================"

secrets_that_a_red_test_could_print=(
  GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN NIX_CONFIG "${!PKGMGR_@}"
)
unset "${secrets_that_a_red_test_could_print[@]}"

scratch="$(mktemp -d)"
trap 'rm -rf "${scratch}"' EXIT
python3 -m venv "${scratch}/venv"
PATH="${scratch}/venv/bin:${PATH}"
copy_to_build_in="${scratch}/source"
mkdir "${copy_to_build_in}"
cp -R pyproject.toml README.md src "${copy_to_build_in}"
for_the_tests_without_tomllib="tomli==2.2.1"
for_the_tests_that_build_a_wheel="setuptools>=77"
python3 -m pip install --quiet "${copy_to_build_in}" \
  "${for_the_tests_without_tomllib}" "${for_the_tests_that_build_a_wheel}"

PYTHONPATH="$(pwd)/src" python3 -m tests.run discover -s "${suite}" -t .
