#!/usr/bin/env bash
set -euo pipefail

mode="$1"
distro="$2"

case "$mode" in
  root) volumes=(-v pkgmgr_repos:/root/Repositories -v pkgmgr_pip_cache:/root/.cache/pip) ;;
  user) volumes=() ;;
  *)
    echo "usage: $0 root|user <distro>" >&2
    exit 2
    ;;
esac

docker run --rm \
  -v "$PWD":/opt/src/pkgmgr \
  "${volumes[@]}" \
  -e NIX_CONFIG="${NIX_CONFIG}" \
  -w /opt/src/pkgmgr \
  "ghcr.io/kevinveenbirkenbach/base-${distro}:latest" \
  bash -l "scripts/test/virgin/${mode}.sh"
