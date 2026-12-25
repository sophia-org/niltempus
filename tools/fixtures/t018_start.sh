#!/bin/sh
# t018-start NAME READS: open one terminal. All but the first wait to be told,
# so each window is placed and shown before the next one covers it.
[ -p "$2.$1" ] && read -r _ <"$2.$1"
[ -e "$2.draw" ] && exec /usr/bin/xterm -title "$1" -e "${0%/*}/t018_draw.sh" "$1" "$2"
exec /usr/bin/xterm -title "$1" -e "${0%/*}/t018_read.sh" "$1" "$2"
