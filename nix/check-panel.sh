#!/usr/bin/env bash
set -euo pipefail
[[ $# == 2 && $2 =~ ^[0-9a-f]{64}$ ]] || exit 1
[[ -f $1 && -x $1 && ! -L $1 && $(realpath -e "$1") == "$1" ]] || exit 1
size=$(stat -c %s "$1")
(( size > 0 && size <= 67108864 )) || exit 1
[[ $(sha256sum "$1") == "$2  $1" ]] || { echo 'Unreviewed panel executable' >&2; exit 1; }
