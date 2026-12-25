#!/usr/bin/env bash
# run.sh RELEASE_DIR NEW_EVIDENCE_DIR: the command for tools/native_vt4/prepare.py.
# It must run on the isolated tty4 login that runner opens, never from a desktop.
set -euo pipefail
umask 077
exec /usr/bin/python3 -B "$(dirname "$(readlink -f "$0")")/run_session.py" "$@"
