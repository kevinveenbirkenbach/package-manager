#!/bin/sh
[ "$1" = get ] && printf 'username=x\npassword=%s\n' "${PASSWORD}"
