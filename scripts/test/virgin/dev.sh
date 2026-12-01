#!/usr/bin/env bash
set -euo pipefail

cd /opt/src/pkgmgr
make setup-venv

# shellcheck source=/dev/null
. "$HOME/.venvs/pkgmgr/bin/activate"

pkgmgr version pkgmgr

export NIX_REMOTE=local
nix run /opt/src/pkgmgr#pkgmgr -- version pkgmgr
