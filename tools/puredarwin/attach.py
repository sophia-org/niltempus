"""Check two protected launcher logins on macOS and the full development guest."""
import argparse
from contextlib import chdir
import hashlib
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from launcher import prepare


class Attach:
    def files(self):
        # The full control hook copies the client to /channel-probe. Procage
        # compiles its own profile, so the second input is unused.
        Path("unused").touch()
        return [("session", "rust-launch"), ("client", "channel-probe"), ("unused", "probe.sb")]

    def check(self, log):
        expected = [b"SHELL admitted 1 api", b"SHELL retired 1",
                    b"SHELL admitted 2 api", b"SHELL retired 2"]
        records = [line for line in log.splitlines() if line.startswith(b"SHELL ")]
        if records != expected or b"cs_invalid_page" in log:
            raise ValueError(f"protected launcher check failed {log[-1200:]!r}")


def build(args):
    test = "tests/sophia/private.c"
    libs = prepare(args.bemenu, args.sdk, test)
    sp.run(["clang", "-arch", "arm64", "-std=c99", "-D_DARWIN_C_SOURCE", "-O2",
            "-Wall", "-Wextra", "-Werror", "-Ilib", test, "lib/renderers/sophia/files_login.c",
            *libs, "-o", "client"], check=True)
    sp.run(["codesign", "--verify", "client"], check=True)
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
    for name in ("client", "host", "session"):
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
        probe.check(sp.check_output(["./host", Path("client").resolve()], timeout=30))
        print("PASS  macOS protected launcher attach, restart and retirement", flush=True)
        pd.boot(None, None, probe, guest)
        print("PASS  PureDarwin protected launcher attach, restart and retirement")


if __name__ == "__main__":
    main()
