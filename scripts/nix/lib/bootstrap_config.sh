#!/usr/bin/env bash

# Prevent double-sourcing
if [[ -n "${PKGMGR_NIX_CONFIG_SH:-}" ]]; then
  return 0
fi
PKGMGR_NIX_CONFIG_SH=1

NIX_INSTALL_URL="${NIX_INSTALL_URL:-https://releases.nixos.org/nix/nix-2.36.1/install}"
export NIX_INSTALL_SHA256="70747cfedea7aa9306e0aed7344736d95602c7c85578a2d4b5f23e9a3f1bcd36"
NIX_DOWNLOAD_MAX_TIME="${NIX_DOWNLOAD_MAX_TIME:-300}"
NIX_DOWNLOAD_SLEEP_INTERVAL="${NIX_DOWNLOAD_SLEEP_INTERVAL:-20}"
