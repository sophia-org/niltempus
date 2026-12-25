#!/bin/sh
# t018-read TITLE FILE: record which terminal received each line; "t" retitles it.
name=$1
while IFS= read -r line; do
    read -r uptime _ </proc/uptime
    case "$line" in
        "") echo "t018 $uptime $name" >>"$2" ;;
        t) echo "t018 $uptime $name retitle" >>"$2"; printf '\033]0;%s Renamed\007' "$name" ;;
        *) echo "t018 $uptime $name unexpected" >>"$2" ;;
    esac
done
