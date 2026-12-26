#!/bin/sh
# t018-start NAME READS: open one terminal. All but the first wait to be told,
# so each window is placed and shown before the next one covers it.
[ -p "$2.$1" ] && read -r _ <"$2.$1"
# With renderFont xterm draws through RENDER, as it does on a desktop whose
# ~/.Xdefaults sets it. A guest has no such file and would use core requests
# only, which hid Sophia t419. Without the file, ask for it here.
[ -e "$HOME/.Xdefaults" ] || set -- "$1" "$2" -fa monospace -fs 12
name=$1 reads=$2; shift 2
[ -e "$reads.draw" ] && exec /usr/bin/xterm "$@" -title "$name" -e "${0%/*}/t018_draw.sh" "$name" "$reads"
exec /usr/bin/xterm "$@" -title "$name" -e "${0%/*}/t018_read.sh" "$name" "$reads"
