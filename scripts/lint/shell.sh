#!/usr/bin/env bash
set -euo pipefail

shell_files="$(
  {
    git -c core.quotePath=false ls-files '*.sh'
    git -c core.quotePath=false grep -nIE '^#!.*[/ ](bash|sh|dash|ksh)( |$)' | sed -n 's/:1:#!.*//p'
  } | sort -u
)"
mapfile -t files <<<"${shell_files}"
shellcheck -x "${files[@]}"
