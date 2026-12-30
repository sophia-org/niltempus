"""Check protected launcher allocations on macOS and the full development guest."""
import argparse
from contextlib import chdir
import hashlib
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from launcher import prepare
from menu import compile_core


class Attach:
    def files(self):
        # The control hook copies both inputs to /. Procage compiles its
        # own profile, so the second slot can hold the owned-ring client.
        return [("session", "rust-launch"), ("client7", "channel-probe"), ("client10", "probe.sb")]

    def check(self, log):
        expected = [b"SHELL acknowledged 1 r7 limits", b"SHELL allocated 1 640x180", b"SHELL retired 1",
                    b"SHELL acknowledged 2 r7 limits", b"SHELL allocated 2 480x160", b"SHELL retired 2",
                    b"SHELL refused 3 owned-ring", b"SHELL retired 3"]
        records = [line for line in log.splitlines() if line.startswith(b"SHELL ")]
        if records != expected or b"cs_invalid_page" in log:
            raise ValueError(f"protected launcher check failed {log[-1200:]!r}")


def build(args):
    test = "tests/sophia/private.c"
    libs = prepare(args.bemenu, args.sdk, test)
    renderer = Path("lib/renderers/sophia")
    sources = [renderer / f"{name}.c" for name in
               ("files_login", "files_objects", "files_allocation", "catalog")]
    for name, flags in (("client7", ["-DBM_SOPHIA_PRIVATE_TEST_R7"]), ("client10", [])):
        compile_core(Path("."), name, [test, *sources, *libs], flags)
        sp.run(["codesign", "--verify", name], check=True)
    cargo = Path(sp.check_output(["rustup", "which", "cargo"], cwd=args.sophia, text=True).strip())
    env = dict(os.environ, PATH=f"{cargo.parent}:{os.environ['PATH']}", CARGO_SLOTS="1",
               LIBRARY_PATH=sp.check_output(["brew", "--prefix", "libxkbcommon"], text=True).strip() + "/lib")

    def slot(*cmd):
        sp.run(["cargo-slot", "sophia-procage", "bash", *cmd], env=env, cwd=args.sophia, check=True)

    slot("-ec", 'cargo build --locked --offline -p sophia-launch-authentication '
         '--features experimental-private-wm-test --example private_shell_session\n'
         'cp "$CARGO_TARGET_DIR/debug/examples/private_shell_session" "$1/host"',
         "build-host", Path.cwd())
    slot("tools/darwin/build-private-session", args.puredarwin, args.procage, Path.cwd(), "shell")
    for name in ("client7", "client10", "host", "session"):
        print(name, "SHA256", hashlib.sha256(Path(name).read_bytes()).hexdigest(), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sophia", "bemenu", "sdk", "puredarwin", "procage", "kernel", "bundle"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve(strict=True))
    args = parser.parse_args()
    sys.path.insert(0, str(args.sophia / "tools/darwin"))
    from full_guest import FullGuest
    import puredarwin as pd

    guest = FullGuest(args.bundle, args.kernel, pd.verify, development_control=True)
    probe = Attach()
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
        build(args)
        probe.check(sp.check_output(["./host", Path("client7").resolve(), Path("client10").resolve()], timeout=30))
        print("PASS  macOS protected launcher r7 catalog and allocation, restart and r10 refusal", flush=True)
        pd.boot(None, None, probe, guest)
        print("PASS  PureDarwin protected launcher r7 catalog and allocation, restart and r10 refusal")


if __name__ == "__main__":
    main()
