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
python3 -I -m pip install --quiet --require-hashes --only-binary :all: \
  --requirement scripts/test/host/requirements.txt
for_the_tests_that_build_a_wheel="setuptools>=77"
python3 -m pip install --quiet --no-index --no-deps --no-build-isolation \
  "${for_the_tests_that_build_a_wheel}" \
  --editable "${copy_to_build_in}"
python3 -I -m pip check

if [[ -z "${DOCKER_CONFIG+set}" ]]; then
  export DOCKER_CONFIG="${HOME}/.docker"
fi
empty_home="${scratch}/home"
mkdir "${empty_home}"
export GIT_CONFIG_NOSYSTEM=1
unset XDG_CONFIG_HOME GIT_CONFIG_GLOBAL GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS GIT_TEMPLATE_DIR

HOME="${empty_home}" PYTHONPATH="$(pwd)/src" python3 -m tests.run discover -s "${suite}" -t .
