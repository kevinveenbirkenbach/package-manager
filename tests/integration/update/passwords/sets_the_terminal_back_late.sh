#!/bin/sh
case "$*" in
-G*) exit 1 ;;
esac

set_back() {
	trap '' TTOU
	sleep 0.1
	stty -echo </dev/tty
	echo "$1" >>"${HOME}/set_back"
	exit 1
}

trap 'set_back "$1"' INT QUIT
stty -echo </dev/tty
printf "Password for '%s': " "$1" >/dev/tty
read -r _ </dev/tty
