#!/usr/bin/env bash

# Param: from ($1) - the checkout to package.
# Param: target ($2) - an existing folder. It gets the files that git tracks, or every file when git cannot list them.
copy_sources() {
  local from="$1" target="$2" listed
  listed="$(mktemp)"
  if [[ -e "${from}/.git" ]] && git -C "${from}" -c safe.directory="${from}" ls-files -z >"${listed}"; then
    rsync -a --from0 --files-from="${listed}" --ignore-missing-args "${from}/" "${target}/"
  else
    echo "[sources] git lists no files in ${from}, so the package takes every file there."
    rsync -a --exclude '.git' "${from}/" "${target}/"
  fi
  rm -f "${listed}"
}
