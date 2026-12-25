"""One installed session on tty4: launch, soak, log out over 9P, verify.

RELEASE names one installed release and is trusted; its files are checked
against its own hashes. The caller owns activation, PAM and the time bound.
Nothing here signals the session: if the 9P logout fails, the run fails and the
caller's runner cleans up tty4.
"""

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import time

import journal
from records import InvalidEvidence
import soak
import verify_soak
from verify import require

PREFIX = Path("/opt/sophia-niltempus-desktop/releases")
VT = "tty4"


def check_release(release, prefix=PREFIX, owner=0):
    require(release.is_absolute() and release.resolve(strict=True) == release and release.parent == prefix,
            "release must be one real directory under the installed releases")
    for path in (release, *release.rglob("*")):
        info = path.lstat()
        require(info.st_uid == owner and (path.is_symlink() or not info.st_mode & 0o022),
                f"release file can be changed by others: {path.name}")
    manifest = soak.pairs(release / "manifest")
    require(manifest["release_id"] == release.name, "release directory and manifest differ")
    subprocess.run(["/usr/bin/sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=release, check=True)
    return manifest


def panel_outputs(profile):
    """[(x, y, width)] of the enabled outputs in the release's own profile."""
    found = []
    for body in re.findall(r"^\s*named \S+ \{(.*?)^\s*\}", profile, re.M | re.S):
        body = re.sub(r"//.*", "", body)
        if not re.search(r"enabled #true", body):
            continue
        mode = re.search(r'^\s*mode "(\d+)x\d+@', body, re.M)
        position = re.search(r"^\s*position (\d+) (\d+)\s*$", body, re.M)
        require(mode and position and re.search(r"^\s*scale 1\s*$", body, re.M), "unsupported output profile")
        found.append((int(position[1]), int(position[2]), int(mode[1])))
    return found


def check_terminal(run=subprocess.check_output):
    require(os.getuid() != 0 and os.ttyname(0) == f"/dev/{VT}"
            and os.stat(0).st_rdev == os.makedev(4, int(VT[3:])), f"not started on {VT}")
    require(Path(os.environ["XDG_RUNTIME_DIR"]).stat().st_uid == os.getuid(), "no private runtime directory")
    require(soak.desktop.ACTIVE_VT.read_text().strip() == VT, f"{VT} is not in the foreground")
    facts = run(["loginctl", "show-session", os.environ["XDG_SESSION_ID"], "-p", "User", "-p", "Seat",
                 "-p", "VTNr", "-p", "Active"], text=True).split()
    require(set(facts) == {f"User={os.getuid()}", "Seat=seat0", f"VTNr={VT[3:]}", "Active=yes"},
            f"not the active login on {VT}")


def descends(pid, ancestor):
    while pid > 1:
        if pid == ancestor:
            return True
        pid = int(soak.stat_fields(pid)[1])
    return False


def find_session(state, child, manifest, binary_sha256):
    """The record of the session that `child` started, or None."""
    for path in state.glob("*/manifest"):
        record = soak.pairs(path)
        try:
            if "owner_pid" not in record or not descends(int(record["owner_pid"]), child):
                continue
        except OSError:
            continue  # An older record whose process is gone.
        require(record["release_commit"] == manifest["commit"]
                and record["sophia_binary_sha256"] == binary_sha256, "session runs another release")
        return path.parent
    return None


def control_socket(runtime, owner, binary, pattern="sophia-control-*/admin.9p"):
    """The one socket this session listens on, proved by kernel credentials."""
    found = []
    for path in runtime.glob(pattern):
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(2)
            try:
                probe.connect(str(path))
            except OSError:
                continue  # Left behind by an ended session.
            pid, uid, _ = struct.unpack("3i", probe.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        with contextlib.suppress(OSError):
            if uid == os.getuid() and descends(pid, owner) and Path(f"/proc/{pid}/exe").samefile(binary):
                found.append(path)
    require(len(found) == 1, f"no single {pattern} belongs to this session")
    return found[0]


def logout(binary, path):
    """Ask once and return Sophia's outcome. `unknown` means the reply was lost."""
    reply = subprocess.run([binary, "msg", "--socket", path, "--json", "session", "logout"],
                           capture_output=True, text=True, timeout=30)
    outcome = json.loads(reply.stdout or reply.stderr)["outcome"]
    require((reply.returncode == 0 and outcome == "completed") or outcome == "unknown",
            f"logout was not accepted: {outcome}")
    return outcome


def until(test, seconds, child, what):
    deadline = time.monotonic() + seconds
    while not (result := test()):
        require(child.poll() is None, f"the session ended before {what}")
        require(time.monotonic() < deadline, f"timed out waiting for {what}")
        time.sleep(0.5)
    return result


def ready(session, outputs, roles=verify_soak.ROLES):
    """The expected components are negotiated and the bar is on every output."""
    if not (session / "events.0.v1").exists():
        return False
    try:
        evidence = verify_soak.Evidence(journal.lines(session, live=True))
    except InvalidEvidence:
        return False  # The first record is still being written.
    grants = {r["role"]: int(r["content_grant_epoch"]) for r in evidence.rows["sophia_shell_component"]
              if r.get("status") == "negotiated"}
    shown = {f["output"] for f in evidence.frames
             if f["status"] == "presented" and f["content_grant_epoch"] == grants.get("bar")}
    return set(grants) == set(roles) and len(shown) == outputs


def clean_environment():
    """The login's own environment, with component output kept for the drivers."""
    environment = {k: v for k, v in os.environ.items()
                   if not k.startswith("SOPHIA_") and k not in ("BASH_ENV", "DISPLAY", "WAYLAND_DISPLAY")}
    return {**environment, "BASH_ENV": str(Path(__file__).with_name("keep_component_output.sh"))}


def output_arguments(outputs):
    return [word for o in outputs for word in ("--output", ",".join(map(str, o)))]


def visit(command, environment, evidence, manifest, binary, outputs, roles, work):
    """Start one session, let `work(session, result)` use it, log out over 9P and wait for it."""
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    state = Path(environment.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "sophia/sessions"
    result = {"release": manifest["release_id"], "commit": manifest["commit"]}
    child = subprocess.Popen(command, env=environment)
    session = None
    try:
        session = until(lambda: find_session(state, child.pid, manifest, digest), 30, child, "the session record")
        result["session_dir"] = str(session)
        until(lambda: ready(session, len(outputs), roles), 60, child, "the components")
        work(session, result)
    except (Exception, SystemExit) as error:
        result["error"] = str(error) or repr(error)
    finally:
        try:
            require(session is not None, "no session to log out")
            path = control_socket(Path(environment["XDG_RUNTIME_DIR"]),
                                  int(soak.pairs(session / "manifest")["owner_pid"]), binary)
            result["logout"] = logout(binary, path)
            result["session_exit"] = child.wait(timeout=60)
        except (Exception, SystemExit) as error:
            result["logout_error"] = str(error) or repr(error)
        (evidence / "session.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result), flush=True)
    return session, result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("evidence", type=Path, help="new private directory")
    args = parser.parse_args(argv)
    manifest = check_release(args.release)
    outputs = panel_outputs((args.release / "share/sophia-niltempus-desktop/desktop.kdl").read_text())
    check_terminal()
    binary = args.release / "target/release/sophia"
    args.evidence.mkdir(mode=0o700)

    def work(session, result):
        result["soak_status"] = soak.main(["--session-dir", str(session), "--vt", VT, "--evidence",
                                           str(args.evidence / "soak"), *output_arguments(outputs)])

    session, result = visit([args.release / "bin/sophia-niltempus-desktop-session", "--frame-history=full"],
                            clean_environment(), args.evidence, manifest, binary, outputs, verify_soak.ROLES, work)
    # verify_soak also requires Sophia's own record of a completed logout.
    if result.get("soak_status") != 0 or result.get("session_exit") != 0:
        return 1
    with (args.evidence / "verdict.json").open("x") as out, contextlib.redirect_stdout(out):
        status = verify_soak.main(["--session-dir", str(session), "--evidence", str(args.evidence / "soak")])
    print((args.evidence / "verdict.json").read_text(), flush=True)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
