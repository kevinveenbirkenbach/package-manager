#!/usr/bin/env bash
set -e

# Param: lines ($@) - shell lines, printed and run one after the other in this shell.
for line in "$@"; do
  echo "\$ ${line}"
  eval "${line}"
done
