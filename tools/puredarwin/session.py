"""Start a private Hagia session in Sophia's disposable ARM64 guest."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from build import HERE, nim_build


def check_launch(wm, policy_9p=False):
    """Refuse ambiguous launches before opening any endpoint."""
    cases = [
        ({"SOPHIA_WM_9P_SOCKET": "/unused"}, "cannot select a socket path"),
        ({"PROBE_ROLE_FD": "3"}, "needs two distinct streams"),
        ({"PROBE_ROLE_FD": "0"}, "must not name standard IO"),
    ]
    if policy_9p:
        for key in ("SOPHIA_WM_POLICY_CANDIDATE", "SOPHIA_WM_POLICY_CHECKPOINT",
                    "SOPHIA_WM_POLICY_PROFILE_ACTIVATION"):
            # Hagia still reads each name from before the rename. It refuses both.
            for name in (key, key.replace("SOPHIA_WM_", "HAGIA_")):
                cases.append(({name: ""}, "cannot select policy files"))
    for values, expected in cases:
        child = subprocess.run([wm], env={"SOPHIA_LAUNCH_AUTH_FD": "3", **values},
                               capture_output=True, text=True, timeout=5)
        if child.returncode != 1 or expected not in child.stderr:
            raise RuntimeError(f"expected {expected!r}, got {child.stderr!r}")
    print("PASS  Conflicting socket, aliased channels and standard I/O refused", flush=True)


def check_policy(press, click, frame):
    """The replacement reads policy again and has no checkpoint to restore."""
    def check_frame(epoch, serial, focus):
        windows, active = frame(epoch, serial)
        # The logical columns and focus survive. Without a checkpoint the
        # replacement can choose a different initial scroll position.
        x = windows[0][0]
        expected = {0: (x, 8, 308, 344), 1: (x + 316, 8, 308, 344)}
        if not 0 <= x <= 16 or windows != expected or active != focus:
            raise ValueError("expected two visible half-width columns with an eight-pixel gap")

    check_frame(1, 1, 0)
    press("meta_l", "l")
    check_frame(1, 2, 1)
    press("r")
    check_frame(2, 1, 1)
    press("meta_l", "h")
    check_frame(2, 2, 0)
    print("PASS  Policy over 9P on two fresh launches", flush=True)


def fixture_sdk(path):
    root = Path(path).resolve()
    if not all((root / "src/wm_session" / f"fixture_checkpoint.{ext}").is_file()
               for ext in ("c", "h")):
        raise argparse.ArgumentTypeError("expected a C SDK checkout with the private WM checkpoint fixture")
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--checkpoint-check", type=fixture_sdk,
                        metavar="C_SDK", help="restore a private checkpoint over the same WM connection")
    checks.add_argument("--checkpoint-rejection-check", type=fixture_sdk,
                        metavar="C_SDK", help="restart immediately after a rejected projection")
    checks.add_argument("--policy-check", action="store_true", help="read policy over 9P without any file grants")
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
    checkpoint_sdk = args.checkpoint_check or args.checkpoint_rejection_check
    reject = args.rejection_check or bool(args.checkpoint_rejection_check)
    policy_9p = args.policy_check or bool(checkpoint_sdk)
    if policy_9p and not args.full:
        parser.error("private 9P resource checks require --full BUNDLE")
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "bin"
        dest.mkdir()
        nim_build(args.hagia, dest, private_wm=True, rejection_peer=reject,
                  policy_9p=policy_9p, checkpoint_sdk=checkpoint_sdk)
        wm = dest / "hagia"
        custom = policy_9p or args.scroll_check or args.workspace_check or args.rejection_check
        if args.check or custom:
            check_launch(wm, policy_9p)
        profile = dest / "desktop.kdl"
        original = (HERE / profile.name).read_text()
        entry = 'window-manager "/hagia"'
        if original.count(entry) != 1:
            raise ValueError("expected one guest WM entry")
        profile.write_text(original.replace(entry, 'window-manager "/wm"'))
        if custom:
            # Use the same guest and confinement checks as the two-window run.
            # Keep the desktop's policy expectations in this repository.
            from scroll import check_rejected_restart, check_rejection, check_scroll, check_workspaces
            sys.path.insert(0, str(args.sophia / "tools/darwin"))
            from private_session import PrivateSession
            from puredarwin import run_wm

            scenario = check_workspaces if args.workspace_check or args.checkpoint_check else check_scroll
            if reject:
                scenario = check_rejected_restart if checkpoint_sdk else check_rejection
            if args.policy_check:
                scenario = check_policy
            session = PrivateSession(args.puredarwin, args.procage, args.kernel, wm, profile,
                                     scenario=scenario, policy_9p=policy_9p,
                                     checkpoint_9p=bool(checkpoint_sdk))
            run_wm(session, args.full, checking=True)
            return
        image = ["--full", args.full.resolve(strict=True)] if args.full else []
        subprocess.run([args.sophia / "tools/darwin/run", "wm-check" if args.check else "wm",
                        args.puredarwin, args.procage, args.kernel, wm, profile, *image], check=True)


if __name__ == "__main__":
    main()
