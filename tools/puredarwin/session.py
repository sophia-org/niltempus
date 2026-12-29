"""Start a private Hagia session in Sophia's disposable ARM64 guest."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from build import HERE, nim_build


def check_launch(wm):
    """Refuse ambiguous launches before opening any endpoint."""
    for values, expected in [
        ({"SOPHIA_WM_9P_SOCKET": "/unused"}, "cannot select a socket path"),
        ({"PROBE_ROLE_FD": "3"}, "needs two distinct streams"),
        ({"PROBE_ROLE_FD": "0"}, "must not name standard IO"),
    ]:
        child = subprocess.run([wm], env={"SOPHIA_LAUNCH_AUTH_FD": "3", **values},
                               capture_output=True, text=True, timeout=5)
        if child.returncode != 1 or expected not in child.stderr:
            raise RuntimeError(f"expected {expected!r}, got {child.stderr!r}")
    print("PASS  Conflicting socket, aliased channels and standard I/O refused", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--scroll-check", action="store_true", help="add a third window and check scrolling")
    checks.add_argument("--workspace-check", action="store_true", help="switch workspaces and restart on an empty one")
    checks.add_argument("--rejection-check", action="store_true", help="reject one test layout and retry")
    checks.add_argument("--check", action="store_true", help="drive the guest via QMP and exit")
    images = parser.add_mutually_exclusive_group()
    images.add_argument("--full", type=Path, metavar="BUNDLE", help="prepared ARM64 virt-full guest")
    images.add_argument("--minimal", action="store_true", help="use the pinned minimal guest")
    for name in ("sophia", "hagia", "puredarwin", "procage", "kernel"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve(strict=True))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "bin"
        dest.mkdir()
        nim_build(args.hagia, dest, private_wm=True, rejection_peer=args.rejection_check)
        wm = dest / "hagia"
        custom = args.scroll_check or args.workspace_check or args.rejection_check
        if args.check or custom:
            check_launch(wm)
        profile = dest / "desktop.kdl"
        original = (HERE / profile.name).read_text()
        entry = 'window-manager "/hagia"'
        if original.count(entry) != 1:
            raise ValueError("expected one guest WM entry")
        profile.write_text(original.replace(entry, 'window-manager "/wm"'))
        if custom:
            # Use the same guest and confinement checks as the two-window run.
            # Keep the desktop's policy expectations in this repository.
            from scroll import check_rejection, check_scroll, check_workspaces
            sys.path.insert(0, str(args.sophia / "tools/darwin"))
            from private_session import PrivateSession
            from puredarwin import run_wm

            scenario = check_workspaces if args.workspace_check else check_scroll
            if args.rejection_check:
                scenario = check_rejection
            session = PrivateSession(args.puredarwin, args.procage, args.kernel, wm, profile,
                                     scenario=scenario)
            run_wm(session, args.full, checking=True)
            return
        image = ["--full", args.full.resolve(strict=True)] if args.full else []
        subprocess.run([args.sophia / "tools/darwin/run", "wm-check" if args.check else "wm",
                        args.puredarwin, args.procage, args.kernel, wm, profile, *image], check=True)


if __name__ == "__main__":
    main()
