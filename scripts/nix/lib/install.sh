#!/usr/bin/env bash

if [[ -n "${PKGMGR_NIX_INSTALL_SH:-}" ]]; then
  return 0
fi
PKGMGR_NIX_INSTALL_SH=1

# Requires: NIX_INSTALL_URL, NIX_INSTALL_SHA256, NIX_DOWNLOAD_MAX_TIME, NIX_DOWNLOAD_SLEEP_INTERVAL

# Download and run Nix installer with retry
#   Usage: install_nix_with_retry daemon|no-daemon [run_as_user]
install_nix_with_retry() {
  local mode="$1"
  local run_as="${2:-}"
  local installer elapsed=0
  local options=()

  case "$mode" in
    daemon)    options=(--daemon) ;;
    no-daemon) options=(--no-daemon) ;;
    *)
      echo "[init-nix] ERROR: Invalid mode '$mode' (expected 'daemon' or 'no-daemon')."
      exit 1
      ;;
  esac
  if [[ -v PKGMGR_BUILDS_IMAGE ]]; then
    options+=(--no-channel-add)
  fi

  installer="$(mktemp -t nix-installer.XXXXXX)"
  chmod 0644 "$installer"

  echo "[init-nix] Downloading Nix installer from $NIX_INSTALL_URL (max ${NIX_DOWNLOAD_MAX_TIME}s)..."

  while true; do
    if curl -fL "$NIX_INSTALL_URL" -o "$installer"; then
      echo "[init-nix] Successfully downloaded installer to $installer"
      break
    fi

    elapsed=$((elapsed + NIX_DOWNLOAD_SLEEP_INTERVAL))
    echo "[init-nix] WARNING: Download failed. Retrying in ${NIX_DOWNLOAD_SLEEP_INTERVAL}s (elapsed ${elapsed}s)..."

    if (( elapsed >= NIX_DOWNLOAD_MAX_TIME )); then
      echo "[init-nix] ERROR: The installer of Nix could not be loaded from $NIX_INSTALL_URL." >&2
      rm -f "$installer"
      exit 1
    fi

    sleep "$NIX_DOWNLOAD_SLEEP_INTERVAL"
  done

  if ! sha256sum --check --status <<<"$NIX_INSTALL_SHA256  $installer"; then
    echo "[init-nix] ERROR: The file from $NIX_INSTALL_URL is not the installer that package-manager knows (SHA-256 $NIX_INSTALL_SHA256) and is not run." >&2
    rm -f "$installer"
    exit 1
  fi

  if [[ -n "$run_as" ]]; then
    echo "[init-nix] Running installer as user '$run_as' (${options[*]})..."
    su - "$run_as" -s /bin/bash -c "bash -lc \"sh '$installer' ${options[*]}\""
  else
    echo "[init-nix] Running installer as current user (${options[*]})..."
    sh "$installer" "${options[@]}"
  fi

  rm -f "$installer"
}
