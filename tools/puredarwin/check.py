"""Run the host and disposable guest controls. A protected WM must still refuse."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess as sp
import sys
import tempfile
import time

from build import HERE, SUITES, nim_build, output, sophia_build

IMAGE_SHA = "2004c5a2c70ed3487934f074a4a5595b45a491f86c86ab92e66df589a125adcc"
KERNEL_SHA = "f9e7772e26cec5a12c0e6a00e7d69cb60a06338735a516221b1e7866f7f0f434"


def prepare(pd, payload):
    # Offsets apply only to this exact minimal ARM64 image.
    image = pd.fetch(f"{pd.ASSETS}/{pd.IMAGE}", IMAGE_SHA)
    kernel = pd.fetch(f"{pd.ASSETS}-kernel-fix/{pd.KERNEL}", KERNEL_SHA)
    pd.run("zstd", "-qd", image, "-o", "guest.img")
    with open("kernel", "wb") as out:
        pd.run("xz", "-dc", kernel, stdout=out)
    pd.run("mcopy", "-o", "-i", "guest.img@@1048576", "kernel", "::/EFI/BOOT/kernel")
    debugfs = Path(output("brew", "--prefix", "e2fsprogs")) / "sbin/debugfs"
    offset = 769 * 1024**2
    with open("guest.img", "r+b") as disk:
        disk.seek(offset)
        with open("root.ext4", "wb") as out:
            for _ in range(512):
                out.write(disk.read(1024**2))
        if Path("root.ext4").stat().st_size != 512 * 1024**2:
            raise ValueError("short guest root")
        for item in payload:
            name = item.name
            pd.run(debugfs, "-w", "-R", f"write bin/{name} /{name}", "root.ext4")
            pd.run(debugfs, "-R", f"dump /{name} verify-{name}", "root.ext4")
            if item.read_bytes() != Path("verify-" + name).read_bytes():
                raise ValueError(f"guest copy mismatch for {name}")
        disk.seek(offset)
        with open("root.ext4", "rb") as root:
            shutil.copyfileobj(root, disk)


def run_guest(log, commands):
    firmware = Path(output("brew", "--prefix", "qemu")) / "share/qemu/edk2-aarch64-code.fd"
    args = ["qemu-system-aarch64", "-machine", "virt,highmem=off,gic-version=3",
            "-cpu", "host", "-accel", "hvf", "-smp", "2", "-m", "2048", "-bios", firmware,
            "-device", "virtio-gpu-pci", "-drive", "file=guest.img,format=raw,if=none,snapshot=on,id=disk",
            "-device", "virtio-blk-pci,drive=disk", "-nic", "none", "-display", "none",
            "-serial", "stdio", "-no-reboot"]
    with log.open("xb") as out, sp.Popen(args, stdin=sp.PIPE, stdout=out, stderr=out) as vm:
        def wait(marker):
            deadline = time.monotonic() + 100
            while time.monotonic() < deadline:
                data = log.read_bytes()
                if marker in data:
                    return data
                if vm.poll() is not None or b"panic(cpu" in data or b"\nEXIT=" in data:
                    break
                time.sleep(.2)
            raise RuntimeError(f"guest failed, see {log}")

        try:
            wait(b"\x1b[?2004h")
            prefix = "uname -a; export TMPDIR=/tmp HAGIA_BINARY=/hagia NIMTEST_COLOR=never; "
            vm.stdin.write((prefix + " && ".join(commands) + "; echo EXIT=$?\r").encode())
            vm.stdin.flush()
            return wait(b"\nEXIT=0").decode(errors="replace")
        finally:
            if vm.poll() is None:
                vm.kill()
            vm.wait(timeout=8)


def receipt(path, policy):
    data = os.fsencode(path) + b"\0" + policy + b"\0"
    return "ok generation=1 digest=" + hashlib.sha256(data).hexdigest().upper()


def check(sophia, hagia, evidence):
    sys.path.insert(0, str(sophia / "tools/darwin"))
    import puredarwin as pd

    dest = Path.cwd() / "bin"
    dest.mkdir()
    sophia_build(sophia, dest)
    nim_build(hagia, dest)
    policy = (dest / "policy.kdl").read_bytes()
    payload = sorted(dest.iterdir())
    manifest = {"image": IMAGE_SHA, "kernel": KERNEL_SHA,
                "sdk": json.loads((hagia / "vendor/sophia-desktop-sdk/manifest.json").read_text())["revision"],
                "profile": hashlib.sha256((HERE / "desktop.kdl").read_bytes()).hexdigest(),
                "payload": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in payload}}
    for name, repo in [("sophia", sophia), ("hagia", hagia)]:
        manifest[name] = output("git", "rev-parse", "HEAD", cwd=repo)
        manifest[name + "_status"] = output("git", "status", "--short", cwd=repo)
    (evidence / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (evidence / "policy.kdl").write_bytes(policy)
    commands = ["/hagia config check --config=/policy.kdl", "/hagia config check-environment-contract",
                "/check_random", "/check_failure", *("/" + name for name in SUITES),
                "/tgraceful_stop", "/login login_run --test-threads=1", "/probe launch /hagia"]
    env = dict(os.environ, HAGIA_BINARY=str(dest / "hagia"), NIMTEST_COLOR="never", TMPDIR="/tmp")
    results = []
    with (evidence / "host.log").open("x") as log:
        for cmd in commands:
            args = cmd.replace("/policy.kdl", str(dest / "policy.kdl")).split()
            args = [str(dest / arg[1:]) if arg.startswith("/") else arg for arg in args]
            result = output(*args, env=env, timeout=30, stderr=sp.STDOUT)
            print(result, file=log, flush=True)
            results.append(result)
            if args[0].split("/")[-1] in SUITES and result.count("[OK]") != SUITES[Path(args[0]).name]:
                raise ValueError(cmd)
    if results[0] != receipt(dest / "policy.kdl", policy) or not results[1].startswith("hagia_environment_contract "):
        raise ValueError("host policy or environment contract")
    prepare(pd, payload)
    guest = run_guest(evidence / "serial", commands)
    if "DEBUG_ARM64_VIRT" not in guest or receipt("/policy.kdl", policy) not in guest:
        raise ValueError("guest image or policy")
    for report in ("\n".join(results), guest):
        for marker in (results[1], "OS random calls passed", "injected OS failure refused",
                       "2 passed; 0 failed; 1 ignored", "ProtectedLaunchRequired", "InvalidBubblewrap"):
            if marker not in report:
                raise ValueError(marker)
        if report.count("[OK]") != sum(SUITES.values()) + 5 or "[FAILED]" in report:
            raise ValueError("unexpected number of offline or shutdown checks")
    print("Host and guest controls passed. Protected WM launch remains unavailable.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sophia", type=Path)
    parser.add_argument("hagia", type=Path)
    parser.add_argument("evidence", type=Path)
    opts = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("requires Apple silicon macOS")
    os.umask(0o077)
    for var in ("DISPLAY", "WAYLAND_DISPLAY"):
        os.environ.pop(var, None)
    paths = opts.sophia.resolve(), opts.hagia.resolve(), opts.evidence.resolve()
    paths[2].mkdir()
    with tempfile.TemporaryDirectory() as work:
        os.chdir(work)
        check(*paths)
