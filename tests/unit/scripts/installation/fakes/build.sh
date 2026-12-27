#!/usr/bin/env bash
set -euo pipefail

# Param: SEEN - the file that lists what a program building a package finds.
# Param: INSTALLED - the file that gets a copy of the RPM that is installed.
list_files() {
  find . -type f | sort >"${SEEN}"
}

build_rpm() {
  local rpms="../RPMS" word
  for word; do
    if [[ "${word}" == "_rpmdir "* ]]; then
      rpms="${word#_rpmdir }"
    fi
  done
  mkdir -p "${rpms}/noarch"
  echo new >"${rpms}/noarch/package-manager-2.noarch.rpm"
  tar xzf ../SOURCES/*.tar.gz -C ..
  cd ../package-manager-*
  list_files
}

case "${0##*/}" in
  dpkg-buildpackage)
    list_files
    touch ../package-manager_2_all.deb
    ;;
  makepkg)
    touch package-manager-2.pkg.tar.zst
    cd ../..
    list_files
    ;;
  rpm) cp "${!#}" "${INSTALLED}" ;;
  rpmbuild) build_rpm "$@" ;;
  runuser)
    shift 3
    exec "$@"
    ;;
esac
