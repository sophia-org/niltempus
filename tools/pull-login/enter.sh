# Inserted in the matched desktop entry before any display or input work.
# Keep this unprivileged parent alive for polkit's caller lookup.
if [[ $(< /proc/self/cgroup) != '0::/sophia-pull/u1000/owner/session' ]]; then
    if [[ ${SOPHIA_INSTALLED_ATTEMPT_MODE:-} == watchdog || -n ${SOPHIA_SESSION_WATCHDOG_SECONDS:-} ]]; then
        echo "The recovery watchdog requires an existing managed login. Refusing to cross pkexec." >&2
        exit 125
    fi
    if (( $# != 0 || EUID != 1000 )) || [[ ! -t 0 ]]; then
        echo "Sophia needs the local login terminal." >&2
        exit 125
    fi
    /usr/bin/pkexec --disable-internal-agent "$release/bin/sophia-pull-login"
    exit $?
fi
# The final verify program checks the complete scope and limits again.
