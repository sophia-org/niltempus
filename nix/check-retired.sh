#!/usr/bin/env bash
# Refuse Lom or Bemenu anywhere in this desktop: a file name, a symbolic link's
# target, a path or name in a text file, or a store path in the closure list
# given as a second argument. Anything that cannot be read is an error too.
# usage: check-retired.sh DIRECTORY [CLOSURE-LIST]
set -euo pipefail
stop() { echo "check-retired: $*" >&2; exit 2; }
[[ -d $1 ]] || stop "no directory $1"
[[ -z ${2:-} || -s $2 ]] || stop "empty closure list $2"
retired='(^|[^[:alnum:]])(lom|bemenu)([^[:alnum:]]|$)'
# grep: 0 found, 1 not found, anything else is a failure to read.
search() { local rc=0; grep -E "$@" || rc=$?; ((rc < 2)) || stop "cannot search ${*: -1}"; }
names=$(find "$1" -mindepth 1 -printf '%P %l\n') || stop "cannot list $1"
[[ -n $names ]] || stop "nothing in $1"
found=$(search "$retired" <<< "$names") || exit 2
found+=$(search -rIi "$retired" "$1") || exit 2
[[ -z ${2:-} ]] || found+=$(search "$retired" "$2") || exit 2
[[ -z $found ]] || { printf 'retired client in the desktop:\n%s\n' "${found:0:2000}" >&2; exit 1; }
