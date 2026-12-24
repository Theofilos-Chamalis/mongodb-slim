#!/usr/bin/env bash
#
# Healthcheck: send mongod a ping and expect { ok: 1 } back.
#
# It speaks the wire protocol through bash's /dev/tcp instead of starting
# mongosh, which costs a noticeable amount of CPU when it runs every few seconds.
# Ping needs no credentials, so this works with and without --auth.
#
set -euo pipefail

# First-run initialization uses a temporary mongod. The entrypoint is still
# running then (it execs the real mongod when done), so we are not healthy yet.
# The pattern is anchored so it doesn't match tini, whose arguments name the
# entrypoint for the whole life of the container.
if pgrep -f '^bash .*/docker-entrypoint\.sh' >/dev/null; then
	echo "still initializing"
	exit 1
fi

# Follow a custom --port or --port=N from the running server's command line.
port=27017
previous=
while IFS= read -r -d '' arg; do
	case "$arg" in
		--port=*) port="${arg#*=}" ;;
		*) [ "$previous" != --port ] || port="$arg" ;;
	esac
	previous="$arg"
done < "/proc/$(pgrep -o -x mongod)/cmdline"

exec 3<> "/dev/tcp/127.0.0.1/$port"

# OP_MSG { ping: 1, $db: "admin" }: a 16-byte header (length 51, opcode 2013),
# flags, section kind 0, then the BSON document.
printf '%b' \
	'\x33\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\xdd\x07\x00\x00' \
	'\x00\x00\x00\x00\x00' \
	'\x1e\x00\x00\x00\x10ping\x00\x01\x00\x00\x00\x02$db\x00\x06\x00\x00\x00admin\x00\x00' >&3

# The reply starts with "ok" as a double: 21 bytes of framing, then 17 of BSON.
reply="$(timeout 3 head -c 38 <&3 | od -An -v -tx1 | tr -d ' \n')"
[[ "$reply" == *016f6b00000000000000f03f* ]]
