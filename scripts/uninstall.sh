#!/usr/bin/env bash
set -euo pipefail

echo "[uninstall] Starting pkgmgr uninstall..."

VENV_DIR="${HOME}/.venvs/pkgmgr"
VENV_IN_RC="\"\\\$(HOME|\{HOME\})/\.venvs/pkgmgr"
OWN_LINE="^if \[ -d ${VENV_IN_RC}\" \]; then|^ *\. ${VENV_IN_RC}/bin/activate\"\$|^echo \"Global Python virtual environment '~/\.venvs/pkgmgr'"

echo "[uninstall] Removing global user virtual environment if it exists..."
if [[ -d "$VENV_DIR" ]]; then
    rm -rf "$VENV_DIR"
    echo "[uninstall] Removed: $VENV_DIR"
else
    echo "[uninstall] No venv found at: $VENV_DIR"
fi

echo "[uninstall] Cleaning up ~/.bashrc and ~/.zshrc entries..."
for rc in "$HOME/.bashrc" "$HOME/.zshrc"; do
    if [[ -f "$rc" ]]; then
        sed -E -i --follow-symlinks "\%${OWN_LINE}%d" "$rc"
        echo "[uninstall] Cleaned $rc"
    else
        echo "[uninstall] File not found: $rc (skipped)"
    fi
done

echo "[uninstall] The package that 'sudo make install' installed stays. Remove it with the package manager of the system, for example 'sudo apt remove package-manager'."
echo "[uninstall] Done. Restart your shell (or run 'exec bash' or 'exec zsh') to apply changes."
