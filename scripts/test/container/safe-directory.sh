#!/usr/bin/env bash
set -euo pipefail

if command -v git >/dev/null 2>&1; then
  git config --global --add safe.directory /opt/src/pkgmgr || true
  git config --global --add safe.directory /opt/src/pkgmgr/.git || true
  git config --global --add safe.directory "*" || true
fi
