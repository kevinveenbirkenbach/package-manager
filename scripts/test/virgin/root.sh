#!/usr/bin/env bash
set -euo pipefail

git config --global --add safe.directory /opt/src/pkgmgr

make install
make setup

# shellcheck source=/dev/null
. "$HOME/.venvs/pkgmgr/bin/activate"

pkgmgr update pkgmgr --clone-mode shallow --no-verification
pkgmgr version pkgmgr

nix run /opt/src/pkgmgr#pkgmgr -- version pkgmgr
