#!/usr/bin/env bash
set -e

# Param: lines ($@) - shell lines, printed and run one after the other in this shell.
# Param: descriptor 3 - takes what the lines print.
exec >&3 3>&-
for line in "$@"; do
  echo "\$ ${line}"
  eval "${line}"
done
