#!/usr/bin/env bash
set -euo pipefail

# Param: command ($@) - what runs as the user nix in an empty HOME.

home="$(mktemp -d /tmp/pkgmgr-tests-XXXXXX)"
HOME="${home}" bash scripts/test/container/safe-directory.sh
chown -R nix: "${home}"

as_nix=(setpriv --reuid nix --regid nixbld --init-groups)
"${as_nix[@]}" test -r "$0" || {
  echo "[tests] the user nix cannot read this checkout: clone it again with umask 022" >&2
  exit 1
}

IFS=: read -ra folders <<< "${PATH}"
path_that_nix_may_enter=""
for folder in "${folders[@]}"; do
  [[ "${folder}" == /root/* ]] || path_that_nix_may_enter+="${path_that_nix_may_enter:+:}${folder}"
done

without_the_token=(-u NIX_CONFIG)
exec "${as_nix[@]}" env "${without_the_token[@]}" \
  HOME="${home}" USER=nix LOGNAME=nix PATH="${path_that_nix_may_enter}" \
  TMPDIR="${home}" TMP="${home}" TEMP="${home}" TEMPDIR="${home}" \
  "$@"
