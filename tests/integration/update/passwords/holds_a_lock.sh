#!/bin/sh
case "$*" in
-G*) exit 1 ;;
esac

ask() {
	stty -echo </dev/tty
	printf "Password for '%s': " "$1" >/dev/tty
	read -r _ </dev/tty
	stty echo </dev/tty
}

case "$*" in
*one.example*)
	until [ -e "${HOME}/taken" ]; do sleep 0.1; done
	ask "$1"
	flock "${HOME}/lock" true
	;;
*)
	exec 9>"${HOME}/lock"
	flock 9
	touch "${HOME}/taken"
	ask "$1"
	;;
esac
exit 255
