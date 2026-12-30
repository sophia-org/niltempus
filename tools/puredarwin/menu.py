"""Preview Bemenu's CPU raster on a disposable full ARM64 guest. No application launch."""
import argparse
from contextlib import chdir
import hashlib
import json
from pathlib import Path
import shlex
import subprocess as sp
import sys
import tempfile
import time
import zlib

HERE = Path(__file__).resolve().parent
LABELS = ("Terminal", "Calculator", "Files", "Text Editor")


def build(repo):
    pin = json.loads((HERE.parents[1] / "flake.lock").read_text())["nodes"]["bemenu"]["locked"]["rev"]
    if sp.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip() != pin:
        raise ValueError(f"expected Niltempus's Bemenu revision {pin}")
    compile_menu(repo, "menu", [HERE / "menu.c"])
    guest_libraries("menu")
    print(f"Bemenu {pin}, menu SHA256 {hashlib.sha256(Path('menu').read_bytes()).hexdigest()}", flush=True)
    return Path("menu")


def compile_core(repo, executable, extra, flags=()):
    lib = repo / "lib"
    sources = [lib / f"{name}.c" for name in
               ("filter", "item", "library", "list", "menu", "vim", "util", "3rdparty/cdl")]
    sp.run(["clang", "-arch", "arm64", "-O2", "-std=c99", "-Wall", "-Wextra", "-Werror",
            "-Wno-unknown-warning-option", "-D_DARWIN_C_SOURCE", "-I", lib,
            '-DBM_VERSION="guest"', '-DBM_PLUGIN_VERSION="guest"', '-DINSTALL_LIBDIR="/usr/lib"',
            *flags, *sources, *extra, "-o", executable], check=True)


def compile_menu(repo, executable, extra):
    lib = repo / "lib"
    sources = [lib / "renderers/sophia" / f"{name}.c" for name in ("fonts", "input", "raster")]
    flags = sp.check_output(["pkg-config", "--cflags", "--libs-only-L", "pangocairo", "fontconfig"],
                            text=True)
    libraries = ["-lpangocairo-1.0", "-lpango-1.0", "-lcairo", "-lgobject-2.0", "-lglib-2.0",
                 "-lfontconfig", "-lz"]
    compile_core(repo, executable, [*sources, *extra, *libraries], shlex.split(flags))


def guest_libraries(executable):
    # Use the libraries already in virt-full. Only edit the temporary executable.
    changes = []
    for row in sp.check_output(["otool", "-L", executable], text=True).splitlines()[1:]:
        path = Path(row.strip().split(" (compatibility version")[0])
        if path.parent != Path("/usr/lib"):
            changes.extend(["-change", path, Path("/usr/lib") / path.name])
    if changes:
        sp.run(["install_name_tool", *changes, executable], check=True)
        sp.run(["codesign", "-f", "-s", "-", executable], check=True)


def read_pixels(ppm):
    magic, size, limit, data = ppm.split(b"\n", 3)
    if (magic, size, limit) != (b"P6", b"1280 800", b"255") or len(data) != 1280 * 800 * 3:
        raise ValueError("unexpected virtual head")
    pad = 40 * 1280 * 3
    if any(data[:pad]) or any(data[-pad:]):
        raise ValueError("unexpected letterbox pixels")
    stride = 1280 * 3
    pixels = bytearray(640 * 360 * 3)
    for y in range(360):
        start = pad + 2 * y * stride
        line = data[start:start + stride]
        if line != data[start + stride:start + 2 * stride]:
            raise ValueError("inconsistent doubled scanlines")
        for channel in range(3):
            samples = line[channel::6]
            if samples != line[channel + 3::6]:
                raise ValueError("inconsistent doubled pixels")
            offset = y * 640 * 3 + channel
            pixels[offset:offset + 640 * 3:3] = samples
    return pixels


def check_rows(pixels, selection):
    # All four labels must have ink and exactly one row must be highlighted.
    for i in range(len(LABELS)):
        start = (i + 1) * 72 * 640 * 3
        row = pixels[start:start + 72 * 640 * 3]
        background = bytes.fromhex("ffecb2" if i == selection else "202f40")
        foreground = bytes.fromhex("18232f" if i == selection else "f1f5fc")
        if not (row.count(background) > 640 * 60 and row.count(foreground) >= 20):
            raise ValueError(f"unexpected painted row {i}")


class Menu:
    def __init__(self, guest, capture):
        self.guest = guest
        self.capture = capture

    def stage(self, binary, profiles, desktop_files):
        # Select the ordinary virtual keyboard. No protected WM is started.
        return self.guest.stage(binary, self, lambda path, dbg, private: desktop_files(path, dbg, False))

    def files(self):
        # The full image's fixed boot hook copies these names for the WM test.
        # The standalone renderer neither loads nor executes them.
        Path("unused").touch()
        return [("unused", name) for name in ("wm", "desktop.kdl", "libxkbcommon.dylib")]

    def check(self, stream, wait, command, compare):
        def press(key):
            command(stream, "send-key", keys=[dict(type="qcode", data=key)], **{"hold-time": 50})
            time.sleep(.1)

        def frame(number, selected):
            prefix = f"MENU {number} ".encode()
            wait(prefix)
            line, = (line for line in Path("serial").read_bytes().splitlines() if line.startswith(prefix))
            crc, label = line[len(prefix):].split(b" ", 1)
            if label.decode() != LABELS[selected]:
                raise ValueError(f"unexpected selection {label!r}")
            deadline = time.monotonic() + 2
            while True:
                command(stream, "screendump", filename="screen.ppm")
                pixels = read_pixels(Path("screen.ppm").read_bytes())
                if zlib.crc32(pixels) == int(crc, 16):
                    break
                if time.monotonic() >= deadline:
                    raise ValueError("guest raster and virtual display disagree")
            check_rows(pixels, selected)
            print(f"Frame {number} matched {LABELS[selected]}", flush=True)
            return pixels

        first = frame(1, 0)
        press("spc")
        frame(2, 1)
        if self.capture:
            command(stream, "screendump", filename="selection.png", format="png")
        # Tablet coordinates include the 40-pixel top margin and 2x scale.
        for down in (True, False):
            command(stream, "input-send-event", events=[
                dict(type="abs", data=dict(axis="x", value=16384)),
                dict(type="abs", data=dict(axis="y", value=(40 + 2*324)*32768//800)),
                dict(type="btn", data=dict(button="left", down=down))])
            time.sleep(.06)
        frame(3, 3)
        press("r")
        if frame(4, 0) != first:
            raise ValueError("reset did not restore the first frame")
        press("esc")
        wait(b"EXIT=0")
        command(stream, "quit")
        if self.capture:
            with self.capture.open("xb") as output:
                output.write(Path("selection.png").read_bytes())
        print("PASS  Bemenu CPU preview, keyboard, tablet, reset and exit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--capture", type=Path, help="save the second checked frame as a new PNG")
    for name in ("sophia", "bemenu", "kernel", "bundle"):
        parser.add_argument(name, type=lambda a: Path(a).resolve(strict=True))
    args = parser.parse_args()
    capture = args.capture.absolute() if args.capture else None
    if capture and (not args.check or capture.exists() or capture.is_symlink()):
        parser.error("--capture requires --check and an unused output path")
    sys.path.insert(0, str(args.sophia / "tools/darwin"))
    from full_guest import FullGuest
    import puredarwin as pd

    demo = Menu(FullGuest(args.bundle, args.kernel, pd.verify), capture)
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
        binary = build(args.bemenu)
        pd.boot(binary, True if args.check else None, demo if args.check else None, demo)


if __name__ == "__main__":
    main()
