#!/usr/bin/env bash
# Provenance: moved from Sophia tools/check_installed_watchdog_recovery.sh at a6edbbcad02ad9e9bb4c790e7cfd714cf333d30b (original copy; source unchanged at the pin de776c68) (Sophia rule 13).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERIFY="$ROOT_DIR/tools/verify_installed_watchdog_recovery.sh"
SESSION="$ROOT_DIR/tools/fixtures/installed_watchdog_session_pass.log"
GUARD="$ROOT_DIR/tools/fixtures/installed_watchdog_guard_pass.log"
RECOVERY="$ROOT_DIR/tools/fixtures/installed_watchdog_recovery_pass.log"
LIFECYCLE="$ROOT_DIR/tools/fixtures/installed_lifecycle_watchdog_pass.log"
TEMP_FILE="$(mktemp)"
trap 'rm -f -- "$TEMP_FILE"' EXIT

"$VERIFY" "$SESSION" "$GUARD" "$RECOVERY" "$LIFECYCLE"

sed 's/deadline_seconds=45/deadline_seconds=44/' "$SESSION" >"$TEMP_FILE"
if "$VERIFY" "$TEMP_FILE" "$GUARD" "$RECOVERY" "$LIFECYCLE"; then
    echo "watchdog verifier accepted the wrong installed deadline" >&2
    exit 1
fi
cp "$GUARD" "$TEMP_FILE"
printf '%s\n' 'sophia_session_input_guard schema=1 status=triggered' >>"$TEMP_FILE"
if "$VERIFY" "$SESSION" "$TEMP_FILE" "$RECOVERY" "$LIFECYCLE"; then
    echo "watchdog verifier accepted a local emergency trigger" >&2
    exit 1
fi
sed 's/session_shutdown=watchdog_term/session_shutdown=graceful/' \
    "$RECOVERY" >"$TEMP_FILE"
if "$VERIFY" "$SESSION" "$GUARD" "$TEMP_FILE" "$LIFECYCLE"; then
    echo "watchdog verifier accepted a graceful-shutdown record" >&2
    exit 1
fi
sed 's/exit_status=124 emergency=true/exit_status=0 emergency=false/' \
    "$LIFECYCLE" >"$TEMP_FILE"
if "$VERIFY" "$SESSION" "$GUARD" "$RECOVERY" "$TEMP_FILE"; then
    echo "watchdog verifier accepted a normal lifecycle handoff" >&2
    exit 1
fi

# A managed watchdog attempt gets its measurements from Session alone.
trial=$(mktemp -d)
trap 'rm -rf -- "$trial"; rm -f -- "$TEMP_FILE"' EXIT
id=20261230T120000123456789Z
digest=$(printf 'a%.0s' {1..64})
printf 'sophia_installed_session schema=1 status=starting profile=hagia launch_id=%s desktop_profile_mode=explicit desktop_profile_sha256=%s\n' \
    "$id" "$digest" >"$trial/identity.log"
grep '^sophia_session_watchdog ' "$SESSION" >"$trial/session.log"
printf 'sophia_installed_watchdog schema=1 launch_id=%s finished_msec=1798632046000\n' \
    "$id" >>"$trial/session.log"
sed 's/profile=hagia/profile=managed/' "$RECOVERY" >"$trial/recovery.log"
printf '2\t1798632000400\t100\tsophia_live_desktop_profile schema=1 status=loaded mode=explicit generation=1 digest=%s root_sha256=%s sources=1\n' \
    "$digest" "$digest" >"$trial/valid"
printf '8\t1798632001900\t1600\t%s\n' "$(head -n 1 "$SESSION")" >>"$trial/valid"
verify_managed() {
    "$VERIFY" "$trial/session.log" "$GUARD" "$trial/recovery.log" "$LIFECYCLE" "$trial/startup.log"
}
cp "$trial/valid" "$trial/startup.log"
verify_managed
# Even a matching line from an application cannot stand in for a missing record.
head -n 1 "$SESSION" >>"$trial/session.log"
for change in '1d' '2d' '1p' '2p' 's/2\/2/1\/2/' 's/visual_detail=true/visual_detail=false/' \
    's/root_sha256=a/root_sha256=b/' 's/sources=1/sources=0/' 's/mode=explicit/mode=user/' \
    's/1798632000400/1798631999400/' 's/1798632001900/1798632051900/' 's/^8/1/'; do
    sed "$change" "$trial/valid" >"$trial/startup.log"
    if verify_managed; then
        echo "watchdog accepted invalid startup evidence ($change)" >&2
        exit 1
    fi
done
cp "$trial/valid" "$trial/startup.log"
sed 's/launch_id=2/launch_id=1/' "$trial/identity.log" >"$TEMP_FILE"
cp "$TEMP_FILE" "$trial/identity.log"
if verify_managed; then
    echo "watchdog accepted another launch's identity" >&2
    exit 1
fi

echo "installed watchdog recovery verifier fixtures passed"
