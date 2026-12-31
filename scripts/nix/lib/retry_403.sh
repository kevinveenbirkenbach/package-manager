#!/usr/bin/env bash
set -euo pipefail

if [[ -n "${PKGMGR_NIX_RETRY_403_SH:-}" ]]; then
  return 0
fi
PKGMGR_NIX_RETRY_403_SH=1

# Param: $1 - the output of a nix that failed.
is_github_rate_limit() {
  grep -qE 'HTTP error 403' "$1" && grep -qiE 'API rate limit exceeded|api\.github\.com' "$1"
}

# Param: $1 - the output of a nix that failed.
is_broken_download() {
  local follows="is required, but there is no substituter|^[[:space:]]*error: some substitutes for the outputs"
  local while_connecting="(Couldn't )?[^']*\((7|16|18|28|35|52|55|56|92)\)"
  local later='Timeout was reached|Transferred a partial file|Failure when receiving|[^()]*HTTP/?2 framing layer'
  grep -aE '^[[:space:]]*error: ' "$1" |
    grep -vE "${follows}" |
    tail -n 1 |
    grep -qE "unable to download '[^']*': (${while_connecting}|HTTP error 2[0-9]{2} \(curl error: (${later}))"
}

# Param: $@ - the nix command. It runs again after a pause when GitHub limits its
#   API or the connection of a download broke off. Every other failure ends it.
run_with_github_403_retry() {
  local -a limit_pauses=(10 30 50 80 130 210 420) download_pauses=(5 15 30)
  local limited=0 broken=0

  while true; do
    local err tmp reason
    tmp="$(mktemp -t nix-err.XXXXXX)" || { "$@"; return "$?"; }
    err=0

    { "$@" 2>&1 >&3 3>&- | tee "$tmp" >&2 || err="${PIPESTATUS[0]}"; } 3>&1
    if (( err == 0 )); then
      rm -f "$tmp"
      return 0
    fi

    local pause=""
    if is_github_rate_limit "$tmp"; then
      reason="GitHub API rate-limit (403)"
      pause="${limit_pauses[limited]:-}"
      limited=$((limited + 1))
    elif is_broken_download "$tmp"; then
      reason="The connection of a download broke off"
      pause="${download_pauses[broken]:-}"
      broken=$((broken + 1))
    fi
    rm -f "$tmp"
    [[ -n "$pause" ]] || return "$err"

    echo "[nix-retry] ${reason}. Next try in ${pause}s: $*" >&2
    sleep "$pause"
  done
}
