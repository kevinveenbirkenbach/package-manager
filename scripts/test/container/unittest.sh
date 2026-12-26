#!/usr/bin/env bash
set -euo pipefail

# Param: suite ($1) - the test folder to discover, tests/unit or tests/integration.
suite="$1"

bash scripts/test/container/safe-directory.sh

export TESTS_MUST_RUN=1
nix develop .#tests --no-write-lock-file -c \
  bash scripts/test/container/normal-user.sh \
  python3 -m tests.run discover \
    -s "$suite" \
    -t /opt/src/pkgmgr \
    -p "$TEST_PATTERN"
