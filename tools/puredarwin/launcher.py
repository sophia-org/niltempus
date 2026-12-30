"""Check Bemenu's shell authentication refusal on macOS and stock virt-full."""
import argparse
from contextlib import chdir
import hashlib
from pathlib import Path
import subprocess as sp
import sys
import tarfile
import tempfile

from menu import compile_menu, guest_libraries

BEMENU = "0e02174a0c69f1643773e3c918132a1d67ea59e0"
SDK = "331c4aa5a4bec4f17d2890932aff62fe652289e8"
PASSED = b"Bemenu shell/launcher Tauth refused, no retry, stop passed"


def export(repo, revision, dest, *paths):
    with tempfile.TemporaryFile() as archive:
        sp.run(["git", "archive", revision, "--", *paths], cwd=repo, stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tree:
            tree.extractall(dest, filter="data")


def prepare(bemenu, sdk, test):
    # Neither checkout is modified. The launcher uses relative SDK includes.
    export(bemenu, BEMENU, ".", "lib", test)
    source = Path("vendor/sophia-desktop-sdk/source")
    export(sdk, SDK, source, "GNUmakefile", "src")
    output = Path.cwd() / "build"
    libs = [output / f"libsophia-{name}.a" for name in ("desktop", "9p")]
    sp.run(["make", "-s", "-j2", "-C", source, "WITH_IPC=0", f"BUILD={output}",
            "CFLAGS=-arch arm64 -O2 -fPIC", *libs], check=True)
    print(f"Bemenu {BEMENU}, C SDK {SDK}", flush=True)
    return libs


def build(bemenu, sdk):
    libs = prepare(bemenu, sdk, "tests/sophia/launcher.c")
    renderer = Path("lib/renderers/sophia")
    compile_menu(Path("."), "bemenu-sophia",
                 [renderer / "main.c", renderer / "view.c", renderer / "catalog.c",
                  *sorted(renderer.glob("files*.c")), *libs])
    sp.run(["clang", "-arch", "arm64", "-std=c99", "-D_DARWIN_C_SOURCE", "-O2",
            "-Wall", "-Wextra", "-Werror", "tests/sophia/launcher.c", "-o", "launcher-test"],
           check=True)


class Refusal:
    def files(self):
        # The fixed control hook copies these two unused names before calling
        # ./rust-launch pinned. The peer starts ./bemenu-sophia in /test-input.
        Path("unused").touch()
        return [("unused", "channel-probe"), ("unused", "probe.sb"),
                ("launcher-test", "rust-launch"), ("bemenu-sophia", "bemenu-sophia")]

    def check(self, log):
        if log.splitlines().count(PASSED) != 1:
            raise ValueError(f"missing or repeated refusal result in {log[-800:]!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sophia", "bemenu", "sdk", "kernel", "bundle"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve(strict=True))
    args = parser.parse_args()
    sys.path.insert(0, str(args.sophia / "tools/darwin"))
    from full_guest import FullGuest
    import puredarwin as pd

    guest = FullGuest(args.bundle, args.kernel, pd.verify)
    probe = Refusal()
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
        build(args.bemenu, args.sdk)
        probe.check(sp.check_output(["./launcher-test"], timeout=25))
        print("PASS  macOS", PASSED.decode(), flush=True)
        guest_libraries("bemenu-sophia")
        for name in ("bemenu-sophia", "launcher-test"):
            print(name, "SHA256", hashlib.sha256(Path(name).read_bytes()).hexdigest(), flush=True)
        pd.boot(None, None, probe, guest)
        print("PASS  PureDarwin", PASSED.decode())


if __name__ == "__main__":
    main()
