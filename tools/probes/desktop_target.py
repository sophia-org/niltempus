"""Follow and drive one Sophia test session on a virtual terminal (t018).

Keys and pointer steps go through a virtual device; geometry, capture and
logout go through the session's own 9P sockets. tools/native_guest runs the
same code in a guest.
"""

import base64
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

ANSI = re.compile(r"\x1b\[[0-9;]*m")
FRAME = re.compile(r"t018_frame (\S+) (begin|end|[A-Za-z0-9+/=]+)$")


class Target:
    """Follows the session's records and waits for each result."""

    def __init__(self):
        self.lines, self.ended, self.changed = [], False, threading.Condition()
        self.launch = self.control = self.inspect = None  # known once Session is ready

    def add(self, raw):
        with self.changed:
            self.lines.append(ANSI.sub("", raw.decode(errors="replace")).strip())
            self.changed.notify_all()

    def finish_lines(self):
        with self.changed:
            self.ended = True
            self.changed.notify_all()

    def mark(self):
        with self.changed:
            return len(self.lines)

    def wait(self, pattern, start=0, timeout=10):
        """The first match at or after `start`, and the index following it."""
        search, end = re.compile(pattern).search, time.monotonic() + timeout
        with self.changed:
            at = start
            while True:
                while at < len(self.lines):
                    at += 1
                    if found := search(self.lines[at - 1]):
                        return found, at
                left = end - time.monotonic()
                if self.ended or left <= 0:
                    raise TimeoutError(f"no record matched {pattern!r}")
                self.changed.wait(left)

    def count(self, pattern, start=0):
        with self.changed:
            return sum(bool(re.search(pattern, line)) for line in self.lines[start:])

    def routed(self, start):
        """Pointer buttons since `start`: total, sent to applications, sent to chrome."""
        with self.changed:
            rows = self.lines[start:]
        def total(record, key):
            return sum(int(m[1]) for row in rows if record in row and (m := re.search(rf" {key}=(\d+)", row)))
        routing = "sophia_live_session_input_routing"
        # A press that moves focus is held, then delivered under its own record.
        held = total("status=focus_handoff_released", "count")
        return (total(routing, "pointer_button_count"), total(routing, "pointer_routed_count") + held,
                total(routing, "chrome_event_count"))

    def point(self, x, y):
        """Move to a desktop position: into the top left corner, then out in flat steps."""
        for _ in range(3):
            self.move(-4000, -4000)
        self.move(0, 6)
        y -= 6
        while x:
            step = min(x, 200)
            self.move(step, 0)
            x -= step
        while y:
            step = max(-200, min(y, 200))
            self.move(0, step)
            y -= step

    def sockets(self):
        """This session's own sockets: all must be below its private runtime directory."""
        self.control = self.wait(r"sophia_control .*status=enabled .*socket=(\S+)")[0][1]
        self.launch = self.wait(r"sophia_developer_launch .*status=enabled .*socket=(\S+)")[0][1]
        # Session does not log this path.
        found = [str(path) for path in self.runtime.glob("sophia-inspection-*/inspection.sock")]
        if len(found) != 1 or any(self.runtime not in Path(p).parents for p in (self.control, self.launch)):
            raise RuntimeError(f"unexpected sockets: {self.control} {self.launch} {found}")
        self.inspect = found[0]

    def snapshot(self):
        out = self.run([self.sophia, "inspect", "wm", "--socket", self.inspect, "--json", "snapshot"])
        return json.loads(out)["snapshot"]

    def capture(self, output, name, timeout=30):
        """One composed output as PAM bytes. The observer's sandbox has no
        writable host path, so a wrapper in it prints the image as text."""
        start = self.mark()
        script = (f"{self.confined} capture {output} --output /tmp/f.pam && echo t018_frame {name} begin && "
                  f"gzip -1 </tmp/f.pam | base64 -w 4000 | while read -r l; do echo t018_frame {name} $l; done; "
                  f"echo t018_frame {name} end")
        self.run([self.sophia, "launch", "--socket", self.launch, "--recipe", "capture",
                  "--", "/usr/bin/sh", "-c", script])
        self.wait(rf"t018_frame {name} end$", start, timeout)
        with self.changed:
            rows = [m[2] for line in self.lines[start:] if (m := FRAME.search(line)) and m[1] == name]
        if rows[:1] != ["begin"] or rows[-1] != "end":
            raise RuntimeError(f"capture {name} was refused")
        import gzip
        return gzip.decompress(base64.b64decode("".join(rows[1:-1])))


class Native(Target):
    """The tty4 login: commands run here, input goes through a virtual device."""

    wm = "/hagia"

    def __init__(self, sophia, confined, log, process, runtime, vt="tty4"):
        super().__init__()
        self.sophia, self.confined, self.path = sophia, confined, Path(log)
        self.runtime = Path(runtime)
        self.process, self.vt, self.desktop, self.stop = process, vt, None, False
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        while not self.path.exists():
            if self.stop or self.process.poll() is not None:
                return self.finish_lines()
            time.sleep(0.05)
        with self.path.open("rb") as log:
            rest = b""
            while True:
                over = self.stop or self.process.poll() is not None
                part = log.read()
                *lines, rest = (rest + part).split(b"\n")
                for line in lines:
                    self.add(line)
                if not part:
                    if over:
                        return self.finish_lines()
                    time.sleep(0.02)

    def run(self, argv, timeout=20):
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout, text=True, errors="replace")
        if done.returncode:
            raise RuntimeError(f"{argv[:3]} returned {done.returncode}: {done.stdout[-400:]}")
        return done.stdout

    def release(self, fifo):
        """Let the terminal waiting on `fifo` start; fails if none is waiting."""
        with open(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK), "w") as out:
            out.write("go\n")

    def device(self):
        """Created on first use, once Session is up and tty4 is in front."""
        if self.desktop is None:
            import uinput_desktop
            self.codes = uinput_desktop.KEYS
            self.buttons = uinput_desktop.BUTTONS
            start = self.mark()
            self.desktop = uinput_desktop.Desktop(self.vt)
            self.wait(r"sophia_live_session_input_device .*status=added .*virtual=true", start, 10)
        return self.desktop

    def chord(self, *names):
        self.device().chord(*names)

    def move(self, dx, dy):
        self.device().move(dx, dy)

    def button(self, down, name="left"):
        desktop = self.device()
        (desktop.press if down else desktop.release)(self.buttons[name])

    def key(self, name, down):
        desktop = self.device()
        (desktop.press if down else desktop.release)(self.codes[name])

    def close(self):
        if self.desktop is not None:
            self.desktop.close()
        self.stop = True
        self.reader.join(5)
