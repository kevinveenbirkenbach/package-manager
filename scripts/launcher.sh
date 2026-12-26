#!/usr/bin/env bash
set -euo pipefail

FLAKE_DIR="/usr/lib/package-manager"
NIX_LIB_DIR="${FLAKE_DIR}/nix/lib"
RETRY_LIB="${NIX_LIB_DIR}/retry_403.sh"

# ---------------------------------------------------------------------------
# Hard requirement: retry helper must exist (fail if missing)
# ---------------------------------------------------------------------------
if [[ ! -f "${RETRY_LIB}" ]]; then
  echo "[launcher] ERROR: Required retry helper not found: ${RETRY_LIB}" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# Try to ensure that "nix" is on PATH (common locations + container user)
# ---------------------------------------------------------------------------
if ! command -v nix >/dev/null 2>&1; then
  CANDIDATES=(
    "/nix/var/nix/profiles/default/bin/nix"
    "${HOME:-/root}/.nix-profile/bin/nix"
    "/home/nix/.nix-profile/bin/nix"
  )

  for candidate in "${CANDIDATES[@]}"; do
    if [[ -x "$candidate" ]]; then
      PATH="$(dirname "$candidate"):${PATH}"
      export PATH
      break
    fi
  done
fi

if ! command -v nix >/dev/null 2>&1; then
  echo "[launcher] ERROR: This pkgmgr runs through Nix, and Nix is missing. Nothing was changed." >&2
  echo "[launcher] To set Nix up, type in the folder package-manager that you cloned: sudo make install" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# Primary path: use Nix flake if available (with GitHub 403 retry)
# ---------------------------------------------------------------------------
# shellcheck source=./scripts/nix/lib/retry_403.sh
source "${RETRY_LIB}"
built="$(run_with_github_403_retry nix build "${FLAKE_DIR}#pkgmgr^out" --no-link --print-out-paths)"
exec "${built}/bin/pkgmgr" "$@"
