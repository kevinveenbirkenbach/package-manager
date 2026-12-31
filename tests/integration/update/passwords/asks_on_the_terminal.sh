#!/bin/sh
case "$*" in
-G*) exit 1 ;;
esac
for word in "$@"; do
  case "${word}" in
  *@*) host="${word}" ;;
  esac
done
before="$(stty -g </dev/tty)"
stty -echo </dev/tty
printf "Password for '%s': " "${host}" >/dev/tty
read -r typed </dev/tty
stty "${before}" </dev/tty
echo "${host} got ${typed}" >>"${HOME}/got"
echo "Permission denied (publickey,password)." >&2
exit 255
