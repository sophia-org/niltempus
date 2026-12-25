#!/bin/sh
# t018-draw TITLE FILE: draw 400 lines, fill the terminal with this terminal's
# colour, say so, then read as t018_read.sh does (t407).
if [ "$(cat "$2.draw")" = shown ]; then
    # Control: be shown and answer one line first, then draw when all are.
    IFS= read -r _
    read -r uptime _ </proc/uptime
    echo "t018 $uptime $1" >>"$2"
    while [ ! -e "$2.go" ]; do sleep 0.1; done
fi
if [ "$(cat "$2.draw")" = small ]; then
    # Diagnosis: fill at once, in whatever size the terminal starts with,
    # then record the size again at every line read after it is revealed.
    echo "$1 before $(stty size)" >>"$2.size"
    case "$1" in Left) colour=41 ;; Right) colour=42 ;; *) colour=44 ;; esac
    printf '\033[%sm\033[2J\033[H' "$colour"
    sleep 0.5
    read -r uptime _ </proc/uptime
    echo "t018 $uptime $1 drawn" >>"$2"
    while IFS= read -r _; do
        echo "$1 after $(stty size)" >>"$2.size"
        read -r uptime _ </proc/uptime
        echo "t018 $uptime $1" >>"$2"
    done
    exit
fi
i=0
while [ $i -lt 400 ]; do
    i=$((i + 1))
    echo "$1 $i"
    sleep 0.01
done
# The size xterm believes it has when it fills: a late resize leaves the
# fill only in these cells.
echo "$1 $(stty size)" >>"$2.size"
case "$1" in Left) colour=41 ;; Right) colour=42 ;; *) colour=44 ;; esac
printf '\033[%sm\033[2J\033[H' "$colour"
sleep 0.5
read -r uptime _ </proc/uptime
echo "t018 $uptime $1 drawn" >>"$2"
exec "${0%/*}/t018_read.sh" "$1" "$2"
