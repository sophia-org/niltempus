"""Bounded component reference run, inside the isolated tty4 PAM runner only."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import desktop_navigation
import t101_components as components
from check_desktop_candidate import digest, require
from uinput_desktop import Desktop


def verify_installed(release, expected):
    require(release.name == expected["release"] and release.parent ==
            Path("/opt/sophia-niltempus-desktop/releases"), "wrong installation")
    require(release.stat().st_uid == 0 and not release.stat().st_mode & 0o022
            and digest(release / "manifest") == expected["manifest"]
            and digest(release / "SHA256SUMS") == expected["sums"], "wrong package")
    subprocess.run(["sha256sum", "--strict", "--quiet", "-c", "SHA256SUMS"], cwd=release, check=True)
    for name, sha in expected["private_config"].items():
        cfg = Path.home() / ".config" / name / "config.kdl"
        st = cfg.lstat()
        require(st.st_uid == os.getuid() and st.st_mode == 0o100600 and digest(cfg) == sha,
                "private config changed")


def session_pid(wrapper, binary, log):
    # The metadata broker runs the same executable. Require the session argv.
    pending, matches = [wrapper], []
    while pending:
        proc = Path("/proc") / str(pending.pop())
        try:
            for task in (proc / "task").iterdir():
                pending.extend(map(int, (task / "children").read_text().split()))
            if ((proc / "cmdline").read_bytes().split(b"\0")[1:3] == [b"session", b"run"]
                    and (proc / "exe").samefile(binary) and (proc / "fd/1").samefile(log)):
                matches.append(int(proc.name))
        except (FileNotFoundError, ProcessLookupError):
            continue
    require(len(matches) <= 1, "ambiguous Session")
    return matches[0] if matches else None


def admin_socket(pid, log):
    # Never trust a socket name printed by a child. Match the listener to
    # this exact Session before asking its authenticated 9P endpoint to exit.
    paths = re.findall(r"^sophia_control schema=1 status=enabled access=host-admin "
                       r"transport=9p2000.L socket=(/\S+/admin\.9p)$", log.read_text(errors="replace"), re.M)
    require(len(paths) == 1, "missing or ambiguous admin endpoint")
    proc = Path("/proc") / str(pid)
    sockets = set()
    for fd in (proc / "fd").iterdir():
        try:
            sockets.add(os.readlink(fd))
        except FileNotFoundError:
            pass
    for line in (proc / "net/unix").read_text().splitlines():
        fields = line.split(maxsplit=7)
        if (len(fields) == 8 and fields[7] == paths[0] and fields[3] == "00010000"
                and "socket:[" + fields[6] + "]" in sockets):
            return paths[0]
    raise RuntimeError("Session does not hold the admin listener")


def session_args(root, bins):
    return ["session", "run", "--session-mode=normal", "--display=:94", "--input-seat=seat0",
            "--native-scanout", "--max-runtime-ms=150000", "--experimental-native-frame-transaction",
            "--experimental-native-frame-terminal-only", "--experimental-native-frame-lean",
            f"--config={root}/core.kdl", f"--desktop-profile={root}/desktop.kdl",
            f"--wm-process={bins}/hagia", "--wm-transport=9p2000.L",
            f"--factotum-agent={bins}/sophia-factotum", f"--factotum-pam-helper={bins}/sophia-factotum-pam"]


def check_logout(reply, output):
    # The verified admin socket can close before the reply arrives. The wrapper
    # must also have exited cleanly and returned the VT, regardless of reply.
    outcome = json.loads(reply.stdout or reply.stderr)["outcome"]
    require((reply.returncode, outcome) in ((0, "completed"), (2, "unknown")), "logout refused")
    reasons = re.findall(r"^sophia_live_session_quiescence schema=3 status=complete reason=(\S+)", output, re.M)
    require(reasons == ["logout_complete"], "unconfirmed logout")
    return outcome


def run(root, release, drive):
    require(os.getuid() == 1000 and os.ttyname(0) == "/dev/tty4"
            and Path("/sys/class/tty/tty0/active").read_text().strip() == "tty4", "wrong seat")
    require(root.stat().st_mode & 0o077 == 0 and root.stat().st_uid == os.getuid()
            and (root / "release").read_text() == str(release), "wrong prepared directory")
    components.check_fixture(root, release)
    manifest = dict(line.split("=", 1) for line in (release / "manifest").read_text().splitlines() if line)
    state = root / "state"
    state.mkdir(mode=0o700)
    log = state / "sophia/t101-session/untrusted-session-output.log"
    bins = release / "target/release"
    binary = bins / "sophia"
    env = dict(os.environ, SOPHIA_RUN_REAL_ATOMIC_SCANOUT_SMOKE="1", SOPHIA_BIN=str(binary), SOPHIA_TTY_PROFILE="t101", XDG_STATE_HOME=str(state),
               SOPHIA_UNTRUSTED_SESSION_OUTPUT_LOG=str(log), SOPHIA_SESSION_WATCHDOG_SECONDS="180",
               SOPHIA_SESSION_PREFLIGHT=str(bins / "active-session-preflight"), SOPHIA_INPUT_GUARD_ARMING="automatic",
               SOPHIA_INSTALLED_COMMIT=manifest["commit"], SOPHIA_INSTALLED_VERSION=manifest["version"],
               SOPHIA_INSTALLED_SESSION="true", SOPHIA_REQUIRE_RUNTIME_DIR="true", SOPHIA_REQUIRE_LOCAL_VT="true",
               SOPHIA_MANAGE_KEYD="false", SOPHIA_BUILD_SESSION="false", XDG_SESSION_TYPE="x11")
    for name in ("SOPHIA_DIAGNOSTIC_DIR", "SOPHIA_SESSION_CONSOLE_DISCARDED", "BASH_ENV", "DISPLAY", "WAYLAND_DISPLAY"):
        env.pop(name, None)
    command = session_args(root, bins)
    subprocess.run([binary, *command, "--validate-session-args"], env=env, timeout=15, check=True)
    wrapper = subprocess.Popen([release / "tools/run_sophia_session.sh", "--", *command], env=env)

    def ready():
        require(wrapper.poll() is None, "wrapper exited early")
        if log.exists() and "sophia_live_session_input_pipeline schema=4 status=poller_ready" in log.read_text(errors="replace"):
            return session_pid(wrapper.pid, binary, log)

    try:
        pid = components.eventually(ready, "input poller")
        start = components.identity(pid)[1]
        components.check_session(pid, start, root, binary, log)
        with Desktop("tty4") as device:
            time.sleep(2)  # Let libinput enumerate the new device before the first shortcut.
            result = drive(root, log, pid, device)
        components.check_session(pid, start, root, binary, log)
        socket = admin_socket(pid, log)
        reply = subprocess.run([binary, "msg", "--socket", socket, "--json", "session", "logout"],
                               capture_output=True, text=True, timeout=10)
        require(wrapper.wait(timeout=25) == 0, "session exit")
    finally:
        if wrapper.poll() is None:
            # Let the installed wrapper run its own watchdog and VT cleanup.
            wrapper.wait(timeout=200)
    output = log.read_text(errors="replace")
    outcome = check_logout(reply, output)
    require(output.count("status=clean app_groups=0 frontend_workers=0 namespace=revoked xauthority=removed") == 1
            and "sophia_shell_components_shutdown schema=1 status=quiescent" in output,
            "missing clean component shutdown")
    require("status=returned phase=handoff installed=true exit_status=0 emergency=false" in
            log.with_name("lifecycle.log").read_text(), "failed VT return")
    with (root / "component-results.json").open("x") as stream:
        json.dump(dict(result, logout=outcome, log_sha256=digest(log)), stream, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--navigation", action="store_true", help="drive focus and overview, not replacement")
    args = parser.parse_args()
    os.umask(0o077)
    release = components.CURRENT.resolve(strict=True)
    verify_installed(release, json.loads(args.candidate.read_text()))
    run(args.root.resolve(strict=True), release,
        desktop_navigation.drive if args.navigation else components.drive)


if __name__ == "__main__":
    main()
