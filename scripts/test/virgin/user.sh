#!/usr/bin/env bash
set -euo pipefail

make install

useradd -m dev
echo "dev ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/dev
chmod 0440 /etc/sudoers.d/dev
chown -R dev:dev /opt/src/pkgmgr

mkdir -p /nix/store /nix/var/nix /nix/var/log/nix /nix/var/nix/profiles
chown -R dev:dev /nix
chmod 0755 /nix
chmod 1777 /nix/store

sudo -H -u dev env \
  HOME=/home/dev \
  NIX_CONFIG="$NIX_CONFIG" \
  PKGMGR_DISABLE_NIX_FLAKE_INSTALLER=1 \
  bash -l /opt/src/pkgmgr/scripts/test/virgin/dev.sh
