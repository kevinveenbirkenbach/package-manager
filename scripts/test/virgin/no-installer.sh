#!/usr/bin/env bash
set -euo pipefail

unreachable="https://nix.invalid/install"
scratch="$(mktemp -d)"
trap 'rm -rf "${scratch}"' EXIT

fail() {
  echo "[no-installer] ERROR: $1" >&2
  exit 1
}

echo "[no-installer] Installing while the installer of Nix cannot be loaded..."
code=0
NIX_INSTALL_URL="${unreachable}" NIX_DOWNLOAD_MAX_TIME=1 \
  bash scripts/test/virgin/make.sh >"${scratch}/install" 2>&1 || code=$?
cat "${scratch}/install"
[[ "${code}" != "0" ]] || fail "The installation reports a success without Nix."
grep -qF "could not be loaded from ${unreachable}" "${scratch}/install" \
  || fail "The installation does not name the reason."

halves="$(sudo dpkg --audit)"
[[ -z "${halves}" ]] || fail "dpkg reports: ${halves}"
[[ "$(dpkg-query --show --showformat '${db:Status-Status}' package-manager)" == "installed" ]] \
  || fail "The package is not installed."

echo "[no-installer] Starting pkgmgr without Nix, with a sudo that leaves a trace..."
mkdir "${scratch}/bin"
printf '#!/bin/sh\n: >%q\n' "${scratch}/sudo-was-called" >"${scratch}/bin/sudo"
chmod +x "${scratch}/bin/sudo"
code=0
PATH="${scratch}/bin:${PATH}" /usr/bin/pkgmgr list >"${scratch}/list" 2>&1 </dev/null || code=$?
cat "${scratch}/list"
[[ "${code}" == "1" ]] || fail "pkgmgr list ends with ${code} instead of 1."
grep -qF "sudo make install" "${scratch}/list" || fail "pkgmgr does not name the command to type."
[[ ! -e "${scratch}/sudo-was-called" ]] || fail "pkgmgr calls sudo, which may ask for a password."
[[ ! -e /nix ]] || fail "pkgmgr has installed Nix."

echo "[no-installer] Installing again, now with the installer of Nix..."
bash scripts/test/virgin/make.sh
/usr/bin/pkgmgr --version
