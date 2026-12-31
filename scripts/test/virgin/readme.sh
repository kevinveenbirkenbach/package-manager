#!/usr/bin/env bash
set -euo pipefail

# Param: number ($1) - which bash block of README.md is run, counted from 1.
# Param: published ($2) - what the block loads from the web.
# Param: built ($3) - the absolute path that takes its place.
number="$1"
published="$2"
built="$3"

NEW_TERMINAL="# open a new terminal"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readme="${here}/../../../README.md"

block="$(awk -v wanted="${number}" '
  /^```/ {
    inside = !inside
    shown = inside && $0 == "```bash" && ++count == wanted
    next
  }
  shown
' "${readme}")"

if [[ "${block}" != *"${published}"* ]]; then
  echo "[readme] ERROR: bash block ${number} of README.md does not load ${published}." >&2
  exit 1
fi

mapfile -t lines <<<"${block//"${published}"/"${built@Q}"}"

first=()
second=()
in_new_terminal=0
for line in "${lines[@]}"; do
  if [[ "${line}" == "${NEW_TERMINAL}" ]]; then
    in_new_terminal=1
  elif [[ "${in_new_terminal}" == "1" ]]; then
    second+=("${line}")
  else
    first+=("${line}")
  fi
done

cd "$(mktemp -d)"
bash "${here}/show-and-run.sh" "${first[@]}" 3>&1
if [[ "${in_new_terminal}" == "1" ]]; then
  echo "[readme] A new terminal opens."
  bash -i "${here}/show-and-run.sh" "${second[@]}" 3>&1 >&2
fi
