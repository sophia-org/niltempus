# Sourced through BASH_ENV by an installed session's launch scripts.
#
# An ordinary installed session discards component output, which holds the
# lom_panel_candidate rows. The wrapper keeps it when this variable names a file
# in the diagnostic directory, and that directory is known only after Sophia's
# supervisor has created it. The file is private and unsanitized: it also holds
# whatever test applications print.
if [[ -n "${SOPHIA_DIAGNOSTIC_DIR:-}" ]]; then
    export SOPHIA_UNTRUSTED_SESSION_OUTPUT_LOG="$SOPHIA_DIAGNOSTIC_DIR/untrusted-session-output.log"
    unset BASH_ENV
fi
