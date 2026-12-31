#!/usr/bin/env bash
set -euo pipefail

# Param: lib ($1) - the folder of the nix library.
# Param: NIX_INSTALL_URL ($2) - the installer.
# Param: user ($3) - who runs the installer, empty for the current user.
lib="$1"
export NIX_INSTALL_URL="$2"
user="$3"

# shellcheck source=./scripts/nix/lib/bootstrap_config.sh
source "${lib}/bootstrap_config.sh"
# shellcheck source=./scripts/nix/lib/install.sh
source "${lib}/install.sh"

su() { bash -c "${*: -1}"; }
sha256sum() { cat >/dev/null; }

install_nix_with_retry no-daemon "${user}"
