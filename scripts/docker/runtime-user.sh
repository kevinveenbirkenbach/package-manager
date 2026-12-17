#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=./scripts/nix/lib/users.sh
source "${SCRIPT_DIR}/../nix/lib/users.sh"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "[docker-runtime-user] ERROR: must run as root during the image build." >&2
  exit 1
fi

echo "[docker-runtime-user] Handing /nix to the runtime user 'nix'..."
if ! getent group nixbld >/dev/null 2>&1; then
  ensure_nix_build_group
fi
ensure_nix_user
align_nix_ids
require_fixed_nix_ids
ensure_nix_store_dir_for_container_user
ensure_container_profile_perms
echo "[docker-runtime-user] Done."
