#!/usr/bin/env bash
set -euo pipefail

# Param: startdir ($1) - the folder of the PKGBUILD.
# Param: root ($2) - the folder that gets src and pkg.
startdir="$1"
srcdir="$2/src"
pkgdir="$2/pkg"
export CARCH=any startdir srcdir pkgdir
mkdir -p "${srcdir}" "${pkgdir}"

# shellcheck source=./packaging/arch/PKGBUILD
source "${startdir}/PKGBUILD"
prepare
package
