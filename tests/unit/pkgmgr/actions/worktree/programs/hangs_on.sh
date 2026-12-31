#!/bin/sh
trap '' TERM
exec "$(dirname "$0")/hangs.sh"
