#!/usr/bin/env python3
"""Run a command on tty4 of a throwaway two-monitor guest.

boot.py [--share DIR]... [--limit SECONDS] [--monitors SIZES] --release STORE_PATH RUN -- COMMAND [ARGUMENT...]

The guest sees, read-only: the release's own Nix closure, the host's public
runtime (/usr/bin, /usr/lib, /usr/share and the font configuration) and each
--share, mounted at /share/NAME. Nothing from the host is writable, and no
home directory is visible. There is no network. The release is also copied to
its installed path under /opt, owned by root.

The command runs as the calling user's number with tty4 on stdin and /work as
its directory, so a script meant for tools/native_vt4 runs unchanged. At the
end /work comes back over a serial port and is unpacked into RUN/work. Its
output is guest.out there, and its exit status is boot.py's own.
"""

import argparse
import grp
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import tarfile
import tempfile

MODULES = ("virtio_pci", "9pnet_virtio", "9p")  # enough to mount the host's /usr
PUBLIC = ("/usr/bin", "/usr/lib", "/usr/libexec", "/usr/share")
MONITORS = "2560x1440,1920x1080"

FIRST = """#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
for module in $(cat /modules/order); do insmod /modules/$module; done
mount -t tmpfs -o mode=755 root /new
{mounts}
cp /second /new/second; cp /command /new/command; cp -a /etc /new/etc; cp -a /var /new/var
for link in bin sbin lib lib64; do ln -s "$(cat /links/$link)" /new/$link; done
mkdir -p /new/proc /new/sys /new/dev /new/run /new/tmp /new/root
mount --move /proc /new/proc; mount --move /sys /new/sys; mount --move /dev /new/dev
exec switch_root /new /second
"""

SECOND = """#!/usr/bin/sh
export PATH=/usr/bin LC_ALL=C
# Shared files have no owner here, and the release refuses helpers root does not
# own. Stage it where an installation puts it, owned by root.
mkdir -p {installed}; cp -r {release}/. {installed}
mkdir -p /dev/pts /dev/shm
mount -t devpts devpts /dev/pts; mount -t tmpfs -o mode=1777 shm /dev/shm
mount -t tmpfs -o mode=755 run /run; mount -t tmpfs -o mode=1777 tmp /tmp
mkdir -p -m 1777 /tmp/.X11-unix
mkdir -p /home/guest /work /run/user/{uid}; chown {uid}:{gid} /home/guest /work /run/user/{uid}; chmod 700 /run/user/{uid}
modprobe -a virtio_gpu virtio_input evdev uinput virtio_console
udevd --daemon; udevadm trigger --action=add; udevadm settle --timeout=20
(ls -ln /dev/input /dev/dri; udevadm info --export-db | grep -E '^N|ID_INPUT|ID_SEAT') >/work/devices.txt 2>&1
chown {uid}:{gid} /dev/tty4 /dev/uinput
chvt 4
openvt -c 4 -f -w -- setpriv --reuid {uid} --regid {gid} --init-groups /command
tar -C /work -cf /dev/vport*p1 .
sync
echo b >/proc/sysrq-trigger
"""


def modules(directory, kernel):
    """Unpack the modules needed before /usr is mounted, in load order."""
    order = []
    for name in MODULES:
        listed = subprocess.run(["modprobe", "-S", kernel, "--show-depends", name],
                                capture_output=True, text=True, check=True).stdout
        for row in listed.splitlines():
            if row.startswith("insmod "):
                path = Path(row.split()[1])
                plain = path.name.removesuffix(".zst")
                if plain not in order:
                    subprocess.run(["zstd", "-dqo", str(directory / plain), str(path)], check=True)
                    order.append(plain)
    (directory / "order").write_text("\n".join(order) + "\n")


def script(path, text):
    path.write_text(text)
    path.chmod(0o755)


def installed(release):
    """The path `tools/desktop install` would use for this release."""
    for row in (release / "manifest").read_text().splitlines():
        if row.startswith("release_id="):
            return f"/opt/sophia-niltempus-desktop/releases/{row.partition('=')[2]}"
    raise SystemExit(f"{release} has no release_id")


def accounts():
    """Only the caller's number and the device groups udev and libinput need."""
    groups = [f"{g.gr_name}:x:{g.gr_gid}:guest" for g in grp.getgrall()
              if g.gr_name in ("input", "video", "tty", "render", "kvm", "disk", "audio", "cdrom", "dialout",
                               "floppy", "optical", "storage", "lp", "tape", "kmem", "scanner")]
    return (f"root:x:0:0::/root:/usr/bin/sh\nguest:x:{os.getuid()}:{os.getgid()}::/home/guest:/usr/bin/sh\n",
            "\n".join(["root:x:0:", f"guest:x:{os.getgid()}:", *groups]) + "\n")


def image(work, kernel, release, shares, command):
    root = work / "root"
    for name in ("bin", "modules", "links", "proc", "sys", "dev", "new", "etc"):
        (root / name).mkdir(parents=True)
    shutil.copy("/usr/bin/busybox.static", root / "bin" / "busybox")
    modules(root / "modules", kernel)
    for link in ("bin", "sbin", "lib", "lib64"):
        (root / "links" / link).write_text(os.readlink(f"/{link}"))
    shutil.copytree("/etc/fonts", root / "etc" / "fonts", symlinks=True)
    # Without the host's cache an Xft client scans every font over 9p before
    # it maps a window, which takes longer than the drivers wait.
    shutil.copytree("/var/cache/fontconfig", root / "var" / "cache" / "fontconfig")
    shutil.copy("/etc/ld.so.cache", root / "etc")
    (root / "etc" / "udev" / "rules.d").mkdir(parents=True)
    for name in ("hwdb.bin", "udev.conf"):
        shutil.copy(f"/etc/udev/{name}", root / "etc" / "udev")
    (root / "etc" / "pam.d").mkdir()
    shutil.copy("/etc/pam.d/sophia-lock", root / "etc" / "pam.d")
    passwd, group = accounts()
    (root / "etc" / "passwd").write_text(passwd)
    (root / "etc" / "group").write_text(group)
    mounts = []
    for name in ("usr", "nix/store", *(f"share/{s.name}" for s in shares)):
        mounts += [f"mkdir -p /new/{name}",
                   f"mount -t 9p -o trans=virtio,version=9p2000.L,msize=262144,ro,nosuid,cache=loose "
                   f"{name.replace('/', '-')} /new/{name}"]
    script(root / "init", FIRST.format(mounts="\n".join(mounts)))
    script(root / "second", SECOND.format(uid=os.getuid(), gid=os.getgid(), release=release,
                                           installed=installed(release)))
    environment = ["HOME=/home/guest", "USER=guest", "LOGNAME=guest", "PATH=/usr/bin:/bin", "LANG=C.UTF-8", "LIBSEAT_BACKEND=noop",
                   f"XDG_RUNTIME_DIR=/run/user/{os.getuid()}"]
    script(root / "command", "#!/usr/bin/sh\ncd /work\n"
           f"env -i {shlex.join(environment + command)} >guest.out 2>&1\n"
           "echo $? >guest.status\n")
    names = subprocess.run(["find", ".", "-mindepth", "1", "-print0"], cwd=root, capture_output=True, check=True)
    with (work / "initrd").open("xb") as out:
        subprocess.run(["cpio", "--null", "-o", "-H", "newc", "--quiet", "-R", "0:0"], cwd=root,
                       input=names.stdout, stdout=out, check=True)


def qemu(work, kernel, closure, shares, limit, monitors=MONITORS):
    """QEMU itself runs in a sandbox that holds only what the guest may see."""
    view = []
    for path in PUBLIC:
        view += ["--ro-bind-try", path, f"/view{path}"]
    view += ["--symlink", "lib", "/view/usr/lib64", "--symlink", "bin", "/view/usr/sbin"]
    for path in closure:
        view += ["--ro-bind", path, f"/view{path}"]
    exports = [("usr", "/view/usr"), ("nix-store", "/view/nix/store")]
    for path in shares:
        view += ["--ro-bind", str(path), f"/view/share/{path.name}"]
        exports.append((f"share-{path.name}", f"/view/share/{path.name}"))
    devices = []
    for tag, path in exports:
        devices += ["-virtfs", f"local,path={path},mount_tag={tag},security_model=none,"
                               "multidevs=remap,readonly=on"]
    for i, (width, height) in enumerate(m.split("x") for m in monitors.split(",")):
        kind = "virtio-gpu-pci" if i else "virtio-vga"
        devices += ["-device", f"{kind},max_outputs=1,id=panel{i},xres={width},yres={height}"]
    return ["timeout", "-k", "3", str(limit), "bwrap", "--die-with-parent", "--unshare-all", "--clearenv",
            "--setenv", "PATH", "/usr/bin", "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
            "--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache", "--proc", "/proc", "--dev", "/dev",
            "--dev-bind", "/dev/kvm", "/dev/kvm", "--tmpfs", "/tmp",
            "--ro-bind", f"/boot/vmlinuz-{kernel}", "/guest/kernel", "--ro-bind", str(work / "initrd"),
            "/guest/initrd", "--bind", str(work / "results"), "/guest/results", *view, "--",
            "qemu-system-x86_64", "-machine", "q35,accel=kvm", "-cpu", "host", "-smp", "6", "-m", "6144",
            "-nodefaults", "-no-user-config", "-no-reboot", "-display", "none", "-net", "none", "-monitor", "none",
            "-serial", "stdio", *devices, "-device", "virtio-keyboard-pci", "-device", "virtio-mouse-pci",
            "-device", "virtio-serial-pci", "-chardev", "file,id=results,path=/guest/results",
            "-device", "virtserialport,chardev=results,nr=1",
            "-kernel", "/guest/kernel", "-initrd", "/guest/initrd",
            "-append", "console=ttyS0 loglevel=4 panic=-1 rdinit=/init"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--share", action="append", default=[], type=Path)
    parser.add_argument("--limit", type=int, default=600)
    parser.add_argument("--monitors", default=MONITORS, help="two sizes, default %(default)s")
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("command", nargs="+")
    options = parser.parse_args()
    run, release, kernel = options.run.resolve(strict=True), options.release.resolve(strict=True), platform.release()
    shares = [path.resolve(strict=True) for path in options.share]
    if len({path.name for path in shares}) != len(shares):
        raise SystemExit("two shares have the same name")
    closure = subprocess.run(["nix-store", "--query", "--requisites", str(release)],
                             capture_output=True, text=True, check=True).stdout.split()
    if (run / "work").exists():
        raise SystemExit(f"{run} already holds a run")
    with tempfile.TemporaryDirectory(prefix="native-guest-", dir="/dev/shm") as work:
        work = Path(work)
        (work / "results").touch()
        image(work, kernel, release, shares, options.command)
        arguments = qemu(work, kernel, closure, shares, options.limit, options.monitors)
        (run / "guest.json").write_text(json.dumps(dict(kernel=kernel, release=str(release), qemu=arguments),
                                                   indent=1) + "\n")
        with (run / "serial.log").open("xb") as out:
            subprocess.run(arguments, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        if not (work / "results").stat().st_size:
            raise SystemExit("the guest ended without results; see serial.log")
        with tarfile.open(work / "results") as results:
            results.extractall(run / "work", filter="data")
    return int((run / "work" / "guest.status").read_text())


if __name__ == "__main__":
    raise SystemExit(main())
