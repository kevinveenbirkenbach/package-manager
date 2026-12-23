#!/usr/bin/env bash
set -euo pipefail

DOCKERFILE="$(dirname "${BASH_SOURCE[0]}")/../../Dockerfile"

pinned_image() {
  local distro="$1" instruction image as stage
  while read -r instruction image as stage; do
    if [[ "${instruction} ${as} ${stage}" == "FROM AS ${distro}" && "${image}" == *@sha256:* ]]; then
      echo "${image}"
      return 0
    fi
  done < "${DOCKERFILE}"
  echo "ERROR: Unknown distro '${distro}', the Dockerfile pins no base image for it" >&2
  exit 1
}

# Platforms each distribution's base offers; see base-images/scripts/build/distros.sh.
resolve_platforms() {
  local PKGMGR_DISTRO="$1"
  case "$PKGMGR_DISTRO" in
    arch|manjaro|debian|ubuntu|fedora|centos) echo "linux/amd64,linux/arm64" ;;
    *) echo "ERROR: Unknown distro '$PKGMGR_DISTRO'" >&2; exit 1 ;;
  esac
}

package_set_cmd() {
  local PKGMGR_DISTRO="$1"
  case "$PKGMGR_DISTRO" in
    arch|manjaro) echo 'pacman -Q' ;;
    debian|ubuntu) echo 'dpkg-query -W' ;;
    fedora|centos) echo 'rpm -qa | sort' ;;
    *) echo "ERROR: Unknown distro '$PKGMGR_DISTRO'" >&2; exit 1 ;;
  esac
}

version_prefixes() {
  local -a parts
  IFS=. read -ra parts <<< "$1"
  local acc="${parts[0]}" i
  echo "${acc}"
  for ((i = 1; i < ${#parts[@]}; i++)); do
    acc+=".${parts[i]}"
    echo "${acc}"
  done
}
