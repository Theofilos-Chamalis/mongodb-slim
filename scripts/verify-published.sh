#!/usr/bin/env bash
#
# Check that published multi-arch images can really be pulled.
# Usage: scripts/verify-published.sh <image:tag>...
#
# A tag can exist while the per-platform images behind it are gone, and then
# every pull fails. So this follows each index down to the manifests it lists.
#
set -euo pipefail

[ "$#" -gt 0 ] || { echo "usage: $0 <image:tag>..." >&2; exit 2; }

verify() {
	local ref="$1" repo="${1%:*}" index digests digest
	index="$(docker buildx imagetools inspect --raw "$ref")" || return 1
	digests="$(jq -r '.manifests[].digest' <<< "$index")" || return 1
	[ -n "$digests" ] || return 1
	for digest in $digests; do
		docker buildx imagetools inspect --raw "${repo}@${digest}" >/dev/null || return 1
	done
}

failed=0
for ref in "$@"; do
	if verify "$ref"; then
		echo "ok: $ref"
	else
		echo "not pullable: $ref" >&2
		failed=1
	fi
done
exit "$failed"
