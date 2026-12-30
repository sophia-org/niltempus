"""Compare two supervised Hagia launches on a disposable Linux X display."""
import argparse
import ctypes as c
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time


# No connector assignments on an Engine output without a physical connector.
PROFILE = """schema 1
policy {{
    layout scroller
    gaps 8
    default-column-width {{
        proportion 0.5
    }}
    always-center-single-column #true
}}
shell {{ enabled #false; }}
session {{
    window-manager "{wm}"
    control "host-admin"
    startup "windows"
}}
"""


def windows(sophia, home):
    """Run as the Session's startup client, using only its X display and control."""
    control = Path(os.environ["SOPHIA_CONTROL_SOCKET"]).resolve(strict=True)
    if not control.is_relative_to(home) or not control.is_socket():
        raise RuntimeError("refusing to control a different Session")
    x = c.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = c.c_void_p
    display = c.c_void_p(x.XOpenDisplay(None))
    if not display:
        raise RuntimeError("could not open the test display")
    x.XDefaultRootWindow.restype = c.c_ulong
    root = c.c_ulong(x.XDefaultRootWindow(display))
    x.XCreateSimpleWindow.restype = c.c_ulong
    x.XCreateGC.restype = c.c_void_p
    ids = []

    def geometry(window):
        parent = c.c_ulong()
        values = [c.c_int(), c.c_int()] + [c.c_uint() for _ in range(4)]
        if not x.XGetGeometry(display, window, c.byref(parent), *map(c.byref, values)):
            raise RuntimeError("window disappeared")
        return tuple(value.value for value in values[:4])

    def snapshot():
        focus, revert = c.c_ulong(), c.c_int()
        x.XGetInputFocus(display, c.byref(focus), c.byref(revert))
        return [geometry(window) for window in ids], focus.value

    def wait_for(condition):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            bounds, focus = snapshot()
            if condition(bounds, focus):
                return bounds, focus
            time.sleep(0.02)
        raise RuntimeError(f"unexpected X geometry or focus: {bounds}, {focus}")

    for color in (0x336699, 0x55AA66):
        window = c.c_ulong(x.XCreateSimpleWindow(
            display, root, 0, 0, 300, 200, 0, 0, color
        ))
        ids.append(window)
        gc = c.c_void_p(x.XCreateGC(display, window, 0, None))
        x.XSetForeground(display, gc, c.c_ulong(color))
        x.XMapWindow(display, window)
        x.XFillRectangle(display, window, gc, 0, 0, 300, 200)
        x.XFreeGC(display, gc)
        before = wait_for(lambda bounds, focus: (
            focus == window.value and bounds[-1][2] > 300
            and len({rect[0] for rect in bounds}) == len(ids)
        ))

    def command(name):
        subprocess.run(
            [sophia, "msg", "--socket", control, "session", name], timeout=8, check=True
        )

    command("restart-wm")
    after = wait_for(lambda bounds, focus: (bounds, focus) == before)
    focused = [window.value for window in ids].index(after[1]) + 1
    print(f"paired-wm {after[0]} focused_window={focused}", flush=True)
    command("logout")


def run(bin_dir, profile, launcher, backend, home):
    env = {k: v for k, v in os.environ.items() if not k.startswith("SOPHIA_")}
    env.update(HOME=str(home), XDG_RUNTIME_DIR=str(home), XDG_CONFIG_HOME=str(home),
               LOGNAME="nobody")
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
        env.pop(name, None)
    sophia = bin_dir / "sophia"
    result = subprocess.run([
        sophia, "session", "run", "--session-mode=normal", "--no-input",
        f"--display=:{35000 + secrets.randbelow(10000)}", "--max-runtime-ms=24000",
        f"--config={home / 'core.kdl'}", f"--desktop-profile={profile}",
        f"--wm-launch={launcher}", f"--factotum-agent={bin_dir / 'sophia-factotum'}",
        "--factotum-pam-helper=/usr/bin/false", "--factotum-pam-service=other",
        f"--session-app=windows={sys.executable}",
        f"--session-app-arg=windows={Path(__file__).resolve()}",
        "--session-app-arg=windows=--windows",
        f"--session-app-arg=windows={sophia}", f"--session-app-arg=windows={home}",
        "--session-action-app=terminal=windows",
    ], cwd=home, env=env, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=35)
    log = result.stdout
    observations = [line for line in log.splitlines() if line.startswith("paired-wm ")]
    required = [
        f"sophia_private_wm schema=1 stream=inherited backend={backend}",
        "status=activated role=wm epoch=2", "epoch=2 restarts=1 preserved_layout=true",
        "reason=logout_complete", "sophia_live_session_cleanup schema=1 status=clean",
    ]
    # Check that the replacement actually accepted the two surfaces. The
    # X server can still report the previous geometry during replacement.
    restarted = log.split(" status=restarted ")[-1]
    if (result.returncode or len(observations) != 1 or log.count(" status=restarted ") != 1
            or "surfaces=2 minimized=0 unassigned=0" not in restarted
            or "status=focus_reconciled" not in restarted
            or any(token not in log for token in required)):
        raise RuntimeError(f"{launcher} failed\n{log}")
    print(launcher, observations[0])
    return observations[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin_dir", type=Path, help="directory with sophia and sophia-factotum")
    parser.add_argument("hagia", type=Path, help="paired Linux Hagia executable")
    args = parser.parse_args()
    wm = args.hagia.resolve(strict=True)
    if not str(wm).isprintable() or '"' in str(wm) or '\\' in str(wm):
        parser.error("choose a plain executable path for the test profile")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="wm-", dir="/tmp") as directory:
        root = Path(directory)
        profile = root / "desktop.kdl"
        profile.write_text(PROFILE.format(wm=wm))
        results = []
        for launcher, backend in (("native", "LinuxWmProbe"), ("private-bubblewrap", "Bubblewrap")):
            home = root / launcher
            home.mkdir()
            (home / "core.kdl").write_text("schema 2\n")
            results.append(run(args.bin_dir.resolve(), profile, launcher, backend, home))
        if results[0] != results[1]:
            raise RuntimeError("launchers disagree on window bounds or focus")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--windows":
        windows(sys.argv[2], Path(sys.argv[3]))
    else:
        main()
