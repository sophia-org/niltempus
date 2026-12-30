#!/usr/bin/env bash
# Offline launch controls. The only executable peers are stubs in this fixture.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
mkdir -p base/tools/{installed,pull-login} host/tools bin target/release home/.config/sophia
cp "$root"/tools/installed/{sophia-session,sophia-recovery-proof,sophia-niltempus-desktop-session} base/tools/installed/
cp "$root"/tools/pull-login/enter.sh base/tools/pull-login/
: >host/Cargo.toml
cat >host/tools/run_sophia_session.sh <<'SH'
session_command=(
    "$SOPHIA_BIN"
)
"$SOPHIA_BIN" session check-launch
SH
bash "$root/tools/pull-login/stage.sh" "$PWD/base" "$PWD/host" /fixture/verify
grep -Fq '"$SOPHIA_BIN" session check-launch' session/tools/run_sophia_session.sh
grep -Fxq '    /fixture/verify' session/tools/run_sophia_session.sh
# Exercise the matched supervisor entry against the existing stub.
cp "$root/tools/check_installed_session_type.sh" repo/tools/
bash repo/tools/check_installed_session_type.sh
entry=bin/sophia-niltempus-desktop-session
cp repo/tools/installed/{sophia-niltempus-desktop-session,sophia-recovery-proof} bin/
# Redirect both the cgroup observation and every possible real launch.
sed -i "s|/proc/self/cgroup|$PWD/group|;s|/usr/bin/pkexec|$PWD/bin/no-launch|" "$entry"
! grep -q /usr/bin/pkexec "$entry" || exit 1
export HOME=$PWD/home XDG_CONFIG_HOME=$PWD/home/.config
unset SOPHIA_INSTALLED_ATTEMPT_MODE SOPHIA_SESSION_WATCHDOG_SECONDS
# Automatic logins are quiet. A manual guard and errors still reach the VT.
mkdir -p tools/lib
: >tools/lib/session_lifecycle.sh
printf 'version=fixture\ncommit=fake\n' >manifest
cat >target/release/sophia <<'SH'
#!/bin/bash
echo "guard=$SOPHIA_INPUT_GUARD_ARMING"
if [[ ${REFUSE:-0} == 1 ]]; then echo refused >&2; exit 17; fi
SH
chmod +x target/release/sophia
cp repo/tools/installed/sophia-session bin/
ordinary() {
    SOPHIA_TTY_PROFILE=hagia SOPHIA_INSTALLED_ATTEMPT_MODE=hagia \
        SOPHIA_TRUECOLOR_PROOF=false SOPHIA_DESKTOP_PROFILE_MODE=user \
        SOPHIA_INPUT_GUARD_ARMING=$1 REFUSE=$2 bin/sophia-session >out 2>err
}
ordinary automatic 0
[[ ! -s out && ! -s err ]]
ordinary manual 0
grep -Fxq guard=manual out
status=0
ordinary automatic 1 || status=$?
[[ $status == 17 && ! -s out ]]
grep -Fxq refused err
printf '%s\n' '#!/bin/bash' 'touch called; exit 97' >bin/no-launch
chmod +x bin/no-launch
cp bin/no-launch target/release/hagia
cp bin/no-launch bin/sophia-hagia-session
printf '0::/outside\n' >group
status=0
bin/sophia-recovery-proof >out 2>err || status=$?
[[ $status == 125 && ! -e called && ! -s out ]]
grep -Fq 'watchdog requires an existing managed login' err
printf '0::/sophia-pull/u1000/owner/session\n' >group
{ echo '#!/bin/bash'; sed -n '/^expected=/p' "$entry"; echo 'echo "$expected"'; } >target/release/hagia
cat >bin/sophia-hagia-session <<'SH'
#!/bin/bash
printf '%s\n' "$SOPHIA_INSTALLED_ATTEMPT_MODE" "${SOPHIA_SESSION_WATCHDOG_SECONDS:-}" "$@" >args
SH
bin/sophia-recovery-proof
grep -Fxq watchdog args
grep -Fxq 45 args
grep -Fxq -- --session-start=terminal args
grep -Fxq -- --startup-ready-timeout-ms=8000 args
rm args
if bin/sophia-recovery-proof extra 2>err; then exit 1; fi
[[ ! -e args ]]
touch "$XDG_CONFIG_HOME/sophia/config.native.kdl"
"$entry"
grep -Fxq hagia args
grep -Fxq -- "--config=$XDG_CONFIG_HOME/sophia/config.native.kdl" args
[[ ! -e called ]]
# The existing recovery proof checks the launch ID, visible frame and deadline.
bash "$root/tools/check_installed_watchdog_recovery.sh"
echo 'Managed entry controls passed'
