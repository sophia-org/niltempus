#!/usr/bin/env bash
# Transform a private staging directory only. Keep check-launch unwrapped.
set -euo pipefail
[[ $# == 3 && $1 == /* && $2 == /* && $3 == /* && ! -e repo && ! -e session ]]
src=$1
host=$2
verify=$3
mkdir session
cp -r "$host"/{Cargo.toml,tools} session/
chmod u+w session/tools
awk -v verify="$verify" '
    /^session_command=\($/ { inside = 1 }
    /^\)$/ { inside = 0 }
    inside && $0 == "    \"$SOPHIA_BIN\"" { print "    " verify; count++ }
    { print }
    END { if (count != 1) exit 1 }
' "$host/tools/run_sophia_session.sh" > wrapped
bash -n wrapped
mv -f wrapped session/tools/run_sophia_session.sh

cp -r "$src" repo
chmod u+w repo repo/tools
entry=repo/tools/installed/sophia-niltempus-desktop-session
session=repo/tools/installed/sophia-session
chmod u+w repo/tools/installed "$entry" "$session"
sed -i -e "/^release=/r $src/tools/pull-login/enter.sh" \
    -e '/^export PATH=/i native_config="${XDG_CONFIG_HOME:-$HOME/.config}/sophia/config.native.kdl"\n[[ ! -f "$native_config" ]] || set -- "--config=$native_config" "$@"' "$entry"
sed -i '/^    export SOPHIA_INPUT_GUARD_ARMING=/a\    if [[ "$SOPHIA_INPUT_GUARD_ARMING" == automatic ]]; then exec >/dev/null; fi' "$session"
grep -Fq 'pkexec --disable-internal-agent' "$entry"
grep -Fq 'config.native.kdl' "$entry"
grep -Fq '== automatic ]]; then exec >/dev/null' "$session"
if grep -q -- '--experimental-native-frame-' "$entry"; then exit 1; fi
bash -n "$entry"
bash -n "$session"
