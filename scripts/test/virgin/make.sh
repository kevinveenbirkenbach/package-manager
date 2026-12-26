#!/usr/bin/env bash
set -euo pipefail

echo 'Defaults env_keep += "NIX_CONFIG NIX_INSTALL_URL NIX_DOWNLOAD_MAX_TIME"' \
  | sudo tee /etc/sudoers.d/pkgmgr-test >/dev/null

bash scripts/test/virgin/readme.sh 2 \
  https://github.com/kevinveenbirkenbach/package-manager.git "${PWD}"
