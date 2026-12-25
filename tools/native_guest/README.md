# Two-monitor guest for native scripts

`boot.py` runs one command on tty4 of a throwaway QEMU guest, so a script for
`tools/native_vt4` can be rehearsed unchanged, including the release's own
session wrapper, udev, and a virtual mouse and keyboard.

    mkdir -m 700 RUN
    python3 tools/native_guest/boot.py --release /nix/store/...-desktop-... \
        --share "$PWD/tools/probes" --share "$PWD/tools/fixtures" \
        RUN -- /usr/bin/python3 /share/probes/SCRIPT.py ...

The guest sees only the release's Nix closure, the host's `/usr`, its font
configuration and the named shares. All are read-only. Results written to
`/work` come back in `RUN/work`; the kernel console is `RUN/serial.log`.

- Monitors are `Virtual-1` (2560x1440) and `Virtual-2` (1920x1080), both 75 Hz.
  A profile for real monitors needs its names and modes replaced.
  `--monitors 1920x1080,1280x720` changes the sizes.
- The release is also present at its installed path,
  `/opt/sophia-niltempus-desktop/releases/<release id>`, owned by root, because
  the session wrapper checks that path.
- `native_tabs.py ... pressure` (t407) starts three terminals together, each
  drawing 400 lines and then filling itself with one colour, and requires every
  tab to show that fill. `pressure-shown` is its control (each terminal shown
  before any draws). `pressure-small` is a diagnosis that is expected to fail
  the centre check: each terminal fills at once in its starting size and
  records its size before the fill and after it is revealed.
- Run one guest at a time. Rendering is on the CPU, so nothing measured here
  says anything about speed.
- Needs `/usr/bin/busybox.static`, `qemu-system-x86_64`, `bwrap`, KVM access and
  the running kernel's image in `/boot`.
