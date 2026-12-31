#!/bin/sh
for last in "$@"; do :; done
case "${last}" in
git@github.com | git@ssh.github.com)
	for key in ${KEYS_TAKEN}; do
		echo "debug1: Server accepts key: ${HOME}/.ssh/${key} ED25519 SHA256:x explicit" >&2
	done
	echo "Hi ${PUSHER}! You've successfully authenticated, but GitHub does not provide shell access." >&2
	exit 1
	;;
esac
cd "${SERVERS}" && exec ./fakessh "$@"
