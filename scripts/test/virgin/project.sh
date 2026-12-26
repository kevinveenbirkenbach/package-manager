#!/usr/bin/env bash
set -euo pipefail

# Param: project ($1) - the folder that 'pkgmgr create' has made.
project="$1"
name="$(basename "${project}")"

unset PIPX_HOME PIPX_BIN_DIR
PATH="${HOME}/.local/bin:/usr/bin:/bin"

mkdir "${project}/src"
echo "def main(): print('${name} runs')" >"${project}/src/${name}.py"
printf '\n[project.scripts]\n%s = "%s:main"\n' "${name}" "${name}" >>"${project}/pyproject.toml"

pkgmgr install "${name}"
"${HOME}/.local/bin/${name}"

beside_pkgmgr="$(pipx runpip kpmx list)"
echo "${beside_pkgmgr}"
grep -q "^kpmx " <<<"${beside_pkgmgr}"
if grep -q "^${name} " <<<"${beside_pkgmgr}"; then
  echo "[project] ERROR: ${name} lies in the environment of pkgmgr." >&2
  exit 1
fi
