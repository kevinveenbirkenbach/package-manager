#!/usr/bin/env bash

# Param: lib ($1) - the folder of the nix library.
# Param: container ($2) - yes inside a container.
# Param: uid ($3) - the id of the user.
# Param: call ($4) - the function to run.
container="$2"
uid="$3"

# shellcheck source=./scripts/nix/lib/detect.sh
source "$1/detect.sh"
# shellcheck source=./scripts/nix/lib/path.sh
source "$1/path.sh"
# shellcheck source=./scripts/nix/lib/users.sh
source "$1/users.sh"

is_container() { [[ "${container}" == yes ]]; }
id() { echo "${uid}"; }
answers() {
  resolve_nix_bin
  ensure_nix_on_path
  command -v tool
  echo "${PATH}"
}

"$4"
