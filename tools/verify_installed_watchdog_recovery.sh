#!/usr/bin/env bash
# Provenance: moved from Sophia tools/verify_installed_watchdog_recovery.sh at a6edbbcad02ad9e9bb4c790e7cfd714cf333d30b (original copy; source unchanged at the pin de776c68) (Sophia rule 13).
set -euo pipefail

STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}"
SESSION_DIR="$STATE_HOME/sophia/managed-session"
SESSION_LOG="${1:-$SESSION_DIR/session.log}"
GUARD_LOG="${2:-$SESSION_DIR/input-guard.log}"
RECOVERY_LOG="${3:-$SESSION_DIR/recovery.log}"
LIFECYCLE_LOG="${4:-$SESSION_DIR/lifecycle.log}"

fail() {
    echo "installed watchdog recovery verification failed: $*" >&2
    exit 1
}
require_file() {
    [[ -s "$1" ]] || fail "missing or empty evidence file: $1"
}
field() {
    local line="$1" key="$2" token
    for token in $line; do
        if [[ "$token" == "$key="* ]]; then
            printf '%s\n' "${token#*=}"
            return 0
        fi
    done
    return 1
}
require_eq() {
    local line="$1" key="$2" expected="$3" actual
    actual="$(field "$line" "$key")" || fail "record is missing $key"
    [[ "$actual" == "$expected" ]] ||
        fail "$key is $actual, expected $expected"
}

for evidence in "$SESSION_LOG" "$GUARD_LOG" "$RECOVERY_LOG" "$LIFECYCLE_LOG"; do
    require_file "$evidence"
done

# Schema 5 records Session's bounded identity journal in the same attempt
# as the guard and deadline. Child console output is never readiness evidence.
verify_startup() {
    local journal=$1 identity="${1%/*}/identity.log" launch mode digest started finished line
    local -a profiles ready markers
    require_file "$journal"
    require_file "$identity"
    mapfile -t markers < <(grep '^sophia_installed_watchdog ' "$SESSION_LOG")
    (( ${#markers[@]} == 1 )) || fail "expected one watchdog launch marker"
    line=$(cat "$identity")
    [[ "$line" == "sophia_installed_session schema=1 status=starting profile=hagia "* &&
        "$line" != *$'\n'* ]] || fail "invalid launch identity"
    launch=$(field "$line" launch_id) || fail "missing launch ID"
    mode=$(field "$line" desktop_profile_mode) || fail "missing desktop profile mode"
    digest=$(field "$line" desktop_profile_sha256) || fail "missing desktop profile digest"
    [[ "$launch" =~ ^([0-9]{8})T([0-9]{2})([0-9]{2})([0-9]{2})([0-9]{9})Z$ ]] ||
        fail "invalid launch ID"
    started=$(date -u -d "${BASH_REMATCH[1]} ${BASH_REMATCH[2]}:${BASH_REMATCH[3]}:${BASH_REMATCH[4]}.${BASH_REMATCH[5]}" +%s%3N) ||
        fail "invalid launch time"
    require_eq "${markers[0]}" launch_id "$launch"
    finished=$(field "${markers[0]}" finished_msec) || fail "missing finish time"
    [[ "$finished" =~ ^[1-9][0-9]{12}$ ]] || fail "invalid finish time"

    mapfile -t profiles < <(grep $'\tsophia_live_desktop_profile ' "$journal")
    mapfile -t ready < <(grep $'\tsophia_live_session_startup ' "$journal")
    (( ${#profiles[@]} == 1 && ${#ready[@]} == 1 )) ||
        fail "expected exactly one loaded profile and one visible startup"
    local stamp=$'^([1-9][0-9]{0,17})\t([1-9][0-9]{12})\t[0-9]+\t' pattern seq loaded
    pattern="${stamp}sophia_live_desktop_profile schema=1 status=loaded mode=(user|system|explicit|packaged-fallback|packaged-promotion) generation=[1-9][0-9]* digest=[0-9a-f]{64} root_sha256=([0-9a-f]{64}) sources=[1-9][0-9]*$"
    [[ "${profiles[0]}" =~ $pattern ]] || fail "malformed desktop profile"
    seq=${BASH_REMATCH[1]} loaded=${BASH_REMATCH[2]}
    [[ "${BASH_REMATCH[3]}" == "$mode" && "${BASH_REMATCH[4]}" == "$digest" ]] ||
        fail "loaded profile differs from launch identity"
    pattern="${stamp}sophia_live_session_startup schema=2 status=ready elapsed_msec=[0-9]+ surface=true visual_detail=true presented=true outputs_ready=([1-9][0-9]*)/([1-9][0-9]*) recovery_attempts=[01]$"
    [[ "${ready[0]}" =~ $pattern ]] || fail "missing visible startup evidence"
    [[ "${BASH_REMATCH[3]}" == "${BASH_REMATCH[4]}" ]] || fail "some outputs were not ready"
    (( seq < BASH_REMATCH[1] && started <= loaded && loaded <= BASH_REMATCH[2] &&
        BASH_REMATCH[2] <= finished )) || fail "startup records outside the attempt or out of order"
}

profile=hagia
if (( $# == 5 )); then
    profile=managed
    verify_startup "$5"
elif (( $# <= 4 )); then
    # Historical schema 4 used an unprefixed record and a Hagia TTY label.
    grep -Eq '^sophia_live_session_startup schema=2 status=ready .*outputs_ready=[1-9][0-9]*/[1-9][0-9]*' \
        "$SESSION_LOG" || fail "the installed session did not reach visible startup readiness"
else
    fail "unexpected arguments"
fi
mapfile -t watchdog_records < <(
    grep -E '^sophia_session_watchdog schema=1 result=deadline_exceeded ' "$SESSION_LOG"
)
(( ${#watchdog_records[@]} == 1 )) ||
    fail "expected one deadline record, found ${#watchdog_records[@]}"
watchdog="${watchdog_records[0]}"
require_eq "$watchdog" deadline_seconds 45
require_eq "$watchdog" action terminate_process_group
session_pid="$(field "$watchdog" session_pid)" || fail "deadline record is missing session_pid"
[[ "$session_pid" =~ ^[1-9][0-9]*$ ]] || fail "invalid session_pid: $session_pid"

grep -Fxq 'sophia_session_input_guard schema=1 status=armed' "$GUARD_LOG" ||
    fail "the independent input guard did not arm"
if grep -Fq 'status=triggered' "$GUARD_LOG"; then
    fail "the local emergency chord, not the watchdog, ended the session"
fi

mapfile -t recoveries < <(grep '^sophia_tty_recovery ' "$RECOVERY_LOG")
(( ${#recoveries[@]} == 1 )) || fail "expected one recovery record"
recovery="${recoveries[0]}"
require_eq "$recovery" schema 3
require_eq "$recovery" profile "$profile"
require_eq "$recovery" termios_restored true
require_eq "$recovery" emergency true
require_eq "$recovery" session_shutdown watchdog_term
require_eq "$recovery" session_exit_status none
kd_before="$(field "$recovery" kd_mode_before)" || fail "recovery is missing kd_mode_before"
kd_after="$(field "$recovery" kd_mode_after)" || fail "recovery is missing kd_mode_after"
[[ "$kd_before" == "$kd_after" ]] ||
    fail "KD mode was not restored: before=$kd_before after=$kd_after"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERIFY_LIFECYCLE="${SOPHIA_VERIFY_LIFECYCLE_BIN:-$SCRIPT_DIR/sophia-verify-lifecycle}"
if [[ ! -x "$VERIFY_LIFECYCLE" && -x "$SCRIPT_DIR/verify_installed_session_lifecycle.sh" ]]; then
    VERIFY_LIFECYCLE="$SCRIPT_DIR/verify_installed_session_lifecycle.sh"
fi
[[ -x "$VERIFY_LIFECYCLE" ]] || fail "installed lifecycle verifier is unavailable"
"$VERIFY_LIFECYCLE" "$LIFECYCLE_LOG" watchdog

echo "installed Sophia watchdog recovery verified: $SESSION_LOG"
