#!/usr/bin/env bash
set -euo pipefail

# Param: FAILS - the file name under which this step fails.
name="${0##*/}"
echo "step: ${name} $*"
[[ "${name}" != "${FAILS}" ]]
