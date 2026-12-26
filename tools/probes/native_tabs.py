"""Run the t018, t039 and t020 sessions, one after another, on the current terminal.

native_tabs.py RELEASE CAPTURE_SOPHIA PROFILE RUN MAIN SECOND [SESSION...]

RELEASE is the installed release. CAPTURE_SOPHIA is the same program in the Nix
store, where the capture sandbox can see it. MAIN and SECOND are the names of
the two outputs. Every session starts through the release's own wrapper with
fresh private state. One failing session does not stop the next.
"""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import desktop_target
import tab_matrix

LAYOUTS = ("frame-tree", "notion", "i3", "split-tree")
SESSIONS = ("reference", *LAYOUTS, "workload", "pressure", "pressure-shown", "pressure-small", "lock", "row3")
KLEIS_CONFIG = Path.home() / ".config" / "kleis" / "config.kdl"
START = Path(__file__).resolve().parents[1] / "fixtures" / "t018_start.sh"
LIMIT = 420  # seconds for one session; the wrapper's watchdog follows it


def core(outputs):
    captures = "\n".join(f'      capture-output "{name}"' for name in outputs)
    return ('schema 2\nsession {\n  application-catalog "shell-timing" launch-policy="trusted-host" '
            '{ application "probe"; }\n  namespace-policy {\n'
            f'    recipe "capture" profile="observer" developer-launch=#true {{\n{captures}\n    }}\n  }}\n}}\n')


def render(text, name, narthex, reads):
    layout = name if name in LAYOUTS else "frame-tree"
    # Only the lock session can lock. A rehearsal has no provider: Engine's fill covers.
    bind = 'bind "Super+Escape" "session:lock"' if name == "lock" else ""
    provider = ""
    if name == "lock" and not tab_matrix.REHEARSAL:
        provider = (f'lock-provider {{ executable "{narthex.parent / "kleis"}"; '
                    f'config "{KLEIS_CONFIG}"; gpu "direct"; }}')
    for old, new in (("// @LOCK_BIND@", bind), ("// @LOCK_PROVIDER@", provider), ('layout "scroller"', f'layout "{layout}"'),
                     ('layout-cycle "scroller" "frame-tree" "notion" "i3"', f'layout-cycle "{layout}"'),
                     ("@NARTHEX@", str(narthex)), ("@START@", str(START)), ("@READS@", str(reads))):
        if old not in text:
            raise SystemExit(f"the profile has no {old}")
        text = text.replace(old, new)
    return text


def private(path, text):
    path.write_text(text)
    path.chmod(0o600)


def session(name, release, confined, profile, run, outputs, vt, limit=LIMIT):
    here = run / name
    here.mkdir(mode=0o700)
    programs = release / "target" / "release"
    private(here / "core.kdl", core(outputs))
    private(here / "desktop.kdl", render(profile, name, programs / "narthex", here / "reads"))
    # "pressure" starts every terminal at once and has each draw; the others
    # hold all but the first until told.
    held = [] if name in ("pressure", "pressure-small") else [here / f"reads.{client}" for client in tab_matrix.CLIENTS[1:]]
    for fifo in held:
        os.mkfifo(fifo, 0o600)
    if name.startswith("pressure"):
        private(here / "reads.draw", "shown\n" if held else "small\n" if name == "pressure-small" else "")
    # Every socket below this directory belongs to this session.
    runtime = Path(os.environ["XDG_RUNTIME_DIR"]) / f"t018-{name}-{os.getpid()}"
    runtime.mkdir(mode=0o700)
    logs = here / "state" / "sophia" / f"t018-{name}-session"
    log = logs / "untrusted-session-output.log"
    manifest = dict(row.split("=", 1) for row in (release / "manifest").read_text().splitlines() if "=" in row)
    environment = {k: v for k, v in os.environ.items() if not k.startswith("SOPHIA_")} | {
        "SOPHIA_BIN": str(programs / "sophia"),
        "SOPHIA_SESSION_PREFLIGHT": str(programs / "active-session-preflight"),
        "SOPHIA_TTY_MODE_HELPER": str(release / "tools" / "sophia_tty_mode.py"),
        "SOPHIA_TTY_PROFILE": f"t018-{name}",
        "SOPHIA_INSTALLED_SESSION": "true",
        "SOPHIA_INSTALLED_VERSION": manifest["version"],
        "SOPHIA_INSTALLED_COMMIT": manifest["commit"],
        "SOPHIA_REQUIRE_LOCAL_VT": "true",
        "SOPHIA_REQUIRE_RUNTIME_DIR": "true",
        "SOPHIA_BUILD_SESSION": "false",
        "SOPHIA_MANAGE_KEYD": "false",
        "SOPHIA_INPUT_GUARD_ARMING": "automatic",  # nobody is there to press the chord
        "SOPHIA_SESSION_WATCHDOG_SECONDS": str(limit + 15),
        "SOPHIA_UNTRUSTED_SESSION_OUTPUT_LOG": str(log),
        "XDG_STATE_HOME": str(here / "state"),
        "XDG_RUNTIME_DIR": str(runtime),
    }
    command = [
        "/usr/bin/bash", str(release / "tools" / "run_sophia_session.sh"), "--", "session", "run",
        "--session-mode=normal", "--display=:94", "--input-seat=seat0", "--native-scanout",
        f"--max-runtime-ms={limit * 1000}", f"--config={here / 'core.kdl'}",
        f"--desktop-profile={here / 'desktop.kdl'}", f"--wm-process={programs / 'hagia'}",
        f"--factotum-agent={programs / 'sophia-factotum'}",
        f"--factotum-pam-helper={programs / 'sophia-factotum-pam'}",
        *(["--shell-proof-restart-after-visible=1"] if name == "reference" else []),
    ]
    private(here / "command.json", json.dumps(command, indent=1) + "\n")
    with (here / "wrapper.log").open("x") as out:
        wrapper = subprocess.Popen(command, env=environment, stdout=out, stderr=subprocess.STDOUT)
        target = desktop_target.Native(str(programs / "sophia"), str(confined), log, wrapper, runtime, vt)
        failures = 1
        try:
            with tab_matrix.Matrix(target, here, str(here / "reads")) as matrix:
                failures = matrix.session(name)
        except Exception as error:  # recorded; the session still has to be ended below
            (here / "driver-error").write_text(repr(error) + "\n")
        finally:
            target.close()
            for fifo in held:
                fifo.unlink()
            try:
                status = wrapper.wait(20)
            except subprocess.TimeoutExpired:
                wrapper.send_signal(signal.SIGTERM)
                status = f"stopped: {wrapper.wait(30)}"
    result = dict(name=name, failures=failures, exit_status=status)
    private(here / "result.json", json.dumps(result) + "\n")
    print(json.dumps(result), flush=True)
    return failures == 0 and status == 0


def main(argv):
    if len(argv) < 6:
        raise SystemExit(__doc__)
    release, confined, profile, run = (Path(a).resolve() for a in argv[:4])
    names = argv[6:] or SESSIONS
    if set(names) - set(SESSIONS):
        raise SystemExit(f"sessions are {', '.join(SESSIONS)}")
    text, vt = profile.read_text(), Path(os.ttyname(0)).name
    good = True
    for name in names:
        # The lock run waits for a person three times.
        good &= session(name, release, confined, text, run, argv[4:6], vt, 900 if name == "lock" else LIMIT)
        time.sleep(2)
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
