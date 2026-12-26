"""Exercise Narthex tabs for one layout and log every step (t018).

Positions come from the session's inspection snapshot, focus from the terminal
that receives Enter, and pixels from a capture of the composed output. A
failed step is logged and ends that session's remaining checks.
"""

import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import time

STRIP = 24  # Hagia's tabStripHeight
FOCUSED, SELECTED, HIDDEN = "305c8c", "414146", "1e1e22"
CLIENTS = ("Left", "Right", "Third")  # in the order they open
FILLS = ("cd0000", "00cd00", "0000ee")  # what t018_draw.sh leaves in each
# t429: the guest profile t429_row3.kdl, as x, y, width, height by output
ROW3 = {"1": (0, 0, 2560, 1440), "2": (2560, 0, 1920, 1080), "3": (4480, 0, 1280, 720)}


# Guest rehearsal of the lock run: no provider, no person, a throwaway account
# that no password unlocks. The driver then types into the lock itself, which
# it must never do on a real machine.
REHEARSAL = os.environ.get("T297_REHEARSAL") == "1"
VT_ACTIVATE, AWAY = 0x5606, 8
LOCK = "sophia_live_session_lock "


class Failed(AssertionError):
    pass


class Stopped(Exception):
    """An earlier step failed."""


def check(condition, message):
    if not condition:
        raise Failed(message)


class Image:
    def __init__(self, pam):
        head, self.pixels = pam.split(b"ENDHDR\n", 1)
        fields = dict(row.split(" ", 1) for row in head.decode().splitlines() if " " in row)
        self.width, self.height = int(fields["WIDTH"]), int(fields["HEIGHT"])
        check(len(self.pixels) == self.width * self.height * 4, "capture has the wrong size")

    def count(self, colour):
        """How many opaque pixels have exactly this colour."""
        return self.pixels.count(bytes.fromhex(colour) + b"\xff")

    def at(self, x, y):
        at = (y * self.width + x) * 4
        return self.pixels[at:at + 3].hex()


class Matrix:
    def __init__(self, target, directory, reads):
        self.t, self.reads, self.surfaces, self.images, self.last = target, reads, {}, 0, None
        self.directory = Path(directory)
        (self.directory / "captures").mkdir()
        self.out = (self.directory / "driver.jsonl").open("x", buffering=1)
        self.name, self.failures = "start", 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.out.close()

    def log(self, event, **fields):
        uptime = float(Path("/proc/uptime").read_text().split()[0])
        self.out.write(json.dumps(dict(uptime=uptime, step=self.name, event=event, **fields)) + "\n")

    @contextlib.contextmanager
    def step(self, name, always=False):
        """One logged step. After a failure the scene is unknown, so later ones are not run."""
        self.name = name
        if self.failures and name != "logout" and not always:
            self.log("end", result="not-run")
            raise Stopped
        self.log("begin")
        # Control run: T018_SKIP_INPUT names one step whose keys are not sent.
        # A driver that still passes that step is checking nothing.
        chord = self.t.chord
        if os.environ.get("T018_SKIP_INPUT") == name:
            self.log("control", skipped="keys")
            self.t.chord = lambda *_: None
        try:
            yield
        except (Failed, OSError, RuntimeError, ValueError, StopIteration) as error:
            self.failures += 1
            self.log("end", result="fail", reason=f"{type(error).__name__}: {error}"[:400])
        else:
            self.log("end", result="pass")
        finally:
            self.t.chord = chord

    # Observation

    def receipts(self):
        try:
            return self.t.run(["cat", self.reads]).splitlines()
        except (RuntimeError, OSError):
            return []

    def enter(self, line=""):
        """Send a line and return the one terminal that received it."""
        before = len(self.receipts())
        for key in line:
            self.t.chord(key)
        self.t.chord("ret")
        end = time.monotonic() + 4
        while len(rows := self.receipts()[before:]) < 1:
            if time.monotonic() > end:
                raise Failed("no terminal received Enter")
            time.sleep(0.05)
        check(len(rows) == 1 and "unexpected" not in rows[0], f"unexpected receipts {rows}")
        return rows[0].split()[2]

    def scene(self):
        s = self.t.snapshot()
        return {o["id"]: o for o in s["outputs"]}, {x["id"]["index"]: x for x in s["surfaces"]}

    def who(self):
        client = self.enter()
        outputs, surfaces = self.scene()
        focused = [o["focus"]["index"] for o in outputs.values() if o["focus"]]
        known = self.surfaces.get(client)
        if known is None:
            fresh = [f for f in focused if f not in self.surfaces.values()]
            check(len(fresh) == 1, f"cannot identify {client}'s surface")
            known = self.surfaces[client] = fresh[0]
        check(known in focused, f"{client} received Enter without its output's focus")
        return dict(client=client, surface=known, output=surfaces[known]["output"])

    def rect(self, client):
        g = self.scene()[1][self.surfaces[client]]["geometry"]
        return g["x"], g["y"], g["width"], g["height"]

    def visible(self, client):
        return self.scene()[1][self.surfaces[client]]["output"] is not None

    def image(self, output):
        self.images += 1
        name = f"{self.images:03}-{self.name}.pam"
        data = self.t.capture(output, f"c{self.images}")
        (self.directory / "captures" / name).write_bytes(data)
        self.last = name
        self.log("capture", output=output, file=name)
        return Image(data)

    def colours(self, output, strip, count):
        """The background colour of each tab, read just above its label."""
        image, geometry = self.image(output), self.scene()[0][output]["geometry"]
        scale = image.width / geometry["width"]
        x, y, width = strip
        return [image.at(int((x - geometry["x"] + width * (2 * i + 1) / (2 * count)) * scale),
                         int((y - geometry["y"] + 2) * scale)) for i in range(count)]

    # Input

    def action(self, *keys):
        """Send a shortcut and wait until policy commits it."""
        self.log("input", kind="chord", keys=list(keys))
        start = self.t.mark()
        self.t.chord(*keys)
        found, _ = self.t.wait(r"sophia_live_wm .*status=physical_action_(\w+) action=(\d+)$", start)
        if found[1] == "admitted":
            self.t.wait(rf"status=physical_action_committed action={found[2]}$", start)
        self.settle()

    def settle(self):
        """Wait until two snapshots in a row agree."""
        last, end = None, time.monotonic() + 5
        while (now := self.t.snapshot()) != last:
            check(time.monotonic() < end, "the scene did not settle")
            last = now
            time.sleep(0.12)

    def click(self, x, y, chrome):
        """Click and require both button edges to reach chrome or the application."""
        x, y = int(x), int(y)
        self.log("input", kind="click", x=x, y=y, expect="chrome" if chrome else "application")
        self.t.point(x, y)
        time.sleep(0.12)
        start = self.t.mark()
        self.t.button(True)
        self.t.button(False)
        end = time.monotonic() + 4
        while (sum(self.t.routed(start)[1:]) < 2) and time.monotonic() < end:
            time.sleep(0.03)
        counts = self.t.routed(start)
        self.log("routed", buttons=counts[0], application=counts[1], chrome=counts[2])
        check(counts == ((2, 0, 2) if chrome else (2, 2, 0)), f"button routing was {counts}")
        self.settle()

    def drag(self, client, x, y, dx, dy, button):
        """Move or resize a window, and wait until its new geometry is committed."""
        was = self.rect(client)
        self.log("input", kind="drag", x=x, y=y, dx=dx, dy=dy, button=button)
        self.t.point(x, y)
        self.t.key("super", True)
        self.t.button(True, button)
        for i in range(8):
            self.t.move(dx * (i + 1) // 8 - dx * i // 8, dy * (i + 1) // 8 - dy * i // 8)
            time.sleep(0.1)  # 7 of 8 moves arrived at this spacing in the guest, 6 of 8 at 20 ms; cause unknown
        # The outline follows the pointer a frame at a time; release once it has caught up.
        outline, seen = r"sophia_live_wm_pointer .*status=outline_presented", -1
        while seen != (seen := self.t.count(outline)):
            time.sleep(0.25)
        self.t.button(False, button)
        self.t.key("super", False)
        end = time.monotonic() + 8
        while self.rect(client) == was:
            check(time.monotonic() < end, f"dragging {client} changed nothing")
            time.sleep(0.05)
        self.settle()

    # Checks shared by the layouts

    def strip_of(self, client, level=1):
        x, y, width, _ = self.rect(client)
        return x, y - STRIP * level, width

    def tab(self, strip, index, count, where=0.5, down=STRIP // 2):
        """Click one tab; return who has focus before and after."""
        x, y, width = strip
        left, right = x + width * index // count, x + width * (index + 1) // count
        before = self.who()
        at = {0: left + 1, 1: right - 2}.get(where, (left + right) // 2)
        self.click(at, y + down, True)
        after = self.who()
        self.log("observed", before=before, after=after, tab=index, tabs=count)
        return before["client"], after["client"]

    def order(self, strip, count):
        """Which client each tab selects; every one must be different."""
        found = [self.tab(strip, i, count)[1] for i in range(count)]
        check(len(set(found)) == count, f"tabs selected {found}")
        return found

    def group(self, output, members, where):
        """Every tab selects its window at its centre and at both edges, and shows it."""
        with self.step(f"{where}.tabs"):
            count = len(members)
            strip = self.strip_of(self.who()["client"])
            tabs = self.order(strip, count)
            check(set(tabs) == set(members), f"tabs were {tabs}")
            for i, client in enumerate(tabs):
                # Leave and return, so each edge click has to change focus.
                for edge, down in ((0, 1), (1, STRIP - 1)):
                    self.tab(strip, (i + 1) % count, count)
                    check(self.tab(strip, i, count, edge, down)[1] == client, f"edge {edge} of tab {i} missed")
                check(self.strip_of(client) == strip, "the selected window does not fill its group")
                want = [FOCUSED if i == j else HIDDEN for j in range(count)]
                check((seen := self.colours(output, strip, count)) == want, f"tab {i} drew {seen}")
            x, y, width = strip
            self.click(x + width // 2, y + STRIP + 2, False)
            check(self.who()["client"] == tabs[-1], "a click below the tabs moved focus")

    def title(self, count, where):
        with self.step(f"{where}.title"):
            client = self.who()["client"]
            start = self.t.mark()
            check(self.enter("t") == client, "the title request went elsewhere")
            self.t.wait(rf"status=descriptor_committed surface={self.surfaces[client]} ", start)
            time.sleep(0.3)
            strip = self.strip_of(client)
            check(client in self.order(strip, count), "the retitled window lost its tab")

    def fullscreen(self, output, count, where):
        with self.step(f"{where}.fullscreen"):
            client = self.who()["client"]
            strip = self.strip_of(client)
            self.action("super", "shift", "f")
            g = self.scene()[0][output]["geometry"]
            check(self.rect(client) == (g["x"], g["y"], g["width"], g["height"]), "the window is not fullscreen")
            seen = self.colours(output, strip, count)
            check(not {FOCUSED, SELECTED, HIDDEN} & set(seen), f"tabs still drawn: {seen}")
            for i in range(count):
                self.click(strip[0] + strip[2] * (2 * i + 1) // (2 * count), strip[1] + STRIP // 2, False)
            check(self.who()["client"] == client, "a click at a covered tab moved focus")
            self.action("super", "shift", "f")
            check(self.strip_of(client) == strip, "the group did not return")
            self.order(strip, count)

    def floating(self, output, members, where):
        with self.step(f"{where}.floating"):
            g = self.scene()[0][output]["geometry"]
            client = self.who()["client"]
            rest = [m for m in members if m != client]
            self.action("super", "t")
            x, y, width, height = self.rect(client)
            # Well past half: a tab the window overlaps at all has no target.
            self.drag(client, x + width - 10, y + height - 10, -width * 5 // 8, -height // 2, "right")
            x, y, width, height = self.rect(client)
            check(width + 2 <= g["width"] // 2, f"the floating window still covers part of the second tab: {width}")
            under = next(m for m in rest if self.visible(m))
            strip = self.strip_of(under)
            check((x, y) == (g["x"], g["y"]), "the floating window does not start over the tabs")
            seen = self.colours(output, strip, 2)
            check(seen[0] not in (FOCUSED, SELECTED, HIDDEN), f"the covered tab is drawn: {seen}")
            # Hagia keeps the tree's current group marked while a floating window has input.
            check(seen[1] in (FOCUSED, SELECTED, HIDDEN), f"the uncovered tab is missing: {seen}")
            self.click(strip[0] + strip[2] // 4, strip[1] + STRIP // 2, False)
            check(self.who()["client"] == client, "a click on a covered tab moved focus")
            before, after = self.tab(strip, 1, 2)
            check(before == client and after in rest, f"the uncovered tab selected {after}")
            # Moving it clear of the strip makes the covered tab work again.
            self.click(x + width // 2, y + height // 2, False)
            self.drag(client, x + width // 2, y + height // 2, 0, height // 2, "left")
            check(self.rect(client)[1] >= g["y"] + STRIP, "the floating window did not move")
            check(self.tab(strip, 0, 2)[1] in rest, "the uncovered tab did not work")
            x, y, width, height = self.rect(client)
            self.click(x + width // 2, y + height // 2, False)
            check(self.who()["client"] == client, "the floating window did not take focus")
            self.action("super", "t")

    def join(self, members):
        """Put every window back into one frame and drop empty frames."""
        for _ in members[1:]:
            self.action("super", "y")
        for _ in range(3):
            if self.rect(self.who()["client"])[2] == self.scene()[0][self.who()["output"]]["geometry"]["width"]:
                return
            for way in ("right", "left"):
                self.action("super", way)
                self.action("super", "u")
        raise Failed("the frames did not rejoin")

    def frames(self, output, members, where):
        """Split, empty, resize and move for the two frame layouts."""
        with self.step(f"{where}.split"):
            client = self.who()["client"]
            self.action("super", "s")
            rest = [m for m in members if m != client]
            under = next(m for m in rest if self.visible(m))
            check(self.rect(client)[2] == self.rect(under)[2], "the frames are not equal")
            check(self.colours(output, self.strip_of(client), 1) == [FOCUSED], "the new frame's tab is wrong")
            check(sorted(self.colours(output, self.strip_of(under), 2)) == sorted([SELECTED, HIDDEN]),
                  "the unfocused group's tabs are wrong")
        with self.step(f"{where}.resize"):
            self.click(*[a + b for a, b in zip(self.rect(client)[:2], (40, 60))], False)
            wide = self.rect(client)[2]
            self.action("super", "ctrl", "left")
            strip = self.strip_of(under)
            check(self.rect(client)[2] != wide, "the frame did not resize")
            for i in range(2):
                for edge in (0, 1):
                    self.tab(strip, 1 - i, 2)
                    self.tab(strip, i, 2, edge)
            check(set(self.order(strip, 2)) == set(rest), "resized tabs selected the wrong windows")
            self.image(output)
            self.action("super", "ctrl", "right")
        with self.step(f"{where}.empty"):
            self.click(*[a + b for a, b in zip(self.rect(client)[:2], (40, 60))], False)
            self.action("super", "s")
            x, y, width, height = self.rect(client)
            full = self.scene()[0][output]["geometry"]
            left = x + width + 40 if x + width + 40 < full["x"] + full["width"] else x - 40
            image = self.image(output)
            scale = image.width / full["width"]
            check(image.at(int((left - full["x"]) * scale), int((y + height // 2 - full["y"]) * scale)) == HIDDEN,
                  "the empty frame is not drawn")
            self.click(left, y + height // 2, True)
            check(self.who()["client"] == client, "clicking the empty frame moved input")
            self.action("super", "right" if left > x else "left")
            self.action("super", "u")
            check(self.rect(client)[2] > width, "the empty frame was not removed")
        with self.step(f"{where}.move"):
            x = self.rect(client)[0]
            way = "left" if x > self.rect(under)[0] else "right"
            self.action("super", "shift", way)
            check(self.rect(client)[0] != x, "the window did not change frame")
            self.image(output)
        with self.step(f"{where}.rejoin"):
            self.join(members)
            self.order(self.strip_of(self.who()["client"]), len(members))

    def splits(self, output, members, where):
        """Splits, resize, move and nested groups for the two i3 names."""
        with self.step(f"{where}.split"):
            client = self.who()["client"]
            strip = self.strip_of(client)
            self.action("super", "shift", "e")
            boxes = sorted(self.rect(m) for m in members)
            check(all(b[1] == strip[1] for b in boxes) and len({b[0] for b in boxes}) == 3, "not three columns")
            seen = self.colours(output, strip, 3)
            check(not {FOCUSED, SELECTED, HIDDEN} & set(seen), f"tabs drawn over splits: {seen}")
        with self.step(f"{where}.move"):
            by = sorted(members, key=self.rect)
            self.click(self.rect(by[2])[0] + 40, self.rect(by[2])[1] + 60, False)
            self.action("super", "shift", "left")
            check(sorted(members, key=self.rect) == [by[0], by[2], by[1]], "the window did not move left")
        with self.step(f"{where}.nested"):
            # Hand one window to the other output and back, beside a wrapped one.
            a, b, c = sorted(members, key=self.rect)
            self.click(self.rect(c)[0] + 40, self.rect(c)[1] + 60, False)
            self.action("super", "m")
            self.action("super", "o")
            self.click(self.rect(b)[0] + 40, self.rect(b)[1] + 60, False)
            self.action("super", "shift", "v")
            self.action("super", "w")
            self.action("super", "o")
            check(self.who()["client"] == c, "focus did not reach the other output")
            self.action("super", "m")
            shown = next(m for m in (b, c) if self.visible(m))
            strip = self.strip_of(shown)
            check(set(self.order(strip, 2)) == {b, c}, "the inner group has the wrong windows")
        with self.step(f"{where}.resize"):
            shown = self.who()["client"]
            wide = self.rect(shown)[2]
            self.action("super", "ctrl", "left")
            check(self.rect(shown)[2] != wide, "the inner group did not resize")
            strip = self.strip_of(shown)
            for i in range(2):
                for edge in (0, 1):
                    self.tab(strip, 1 - i, 2)
                    self.tab(strip, i, 2, edge)
            self.image(output)
        with self.step(f"{where}.nested-tabs"):
            self.action("super", "shift", "a")
            self.action("super", "shift", "a")
            self.action("super", "w")
            shown = self.who()["client"]
            inner, outer = self.strip_of(shown), self.strip_of(shown, 2)
            check(outer[1] == self.scene()[0][output]["geometry"]["y"], "the outer strip is not at the top")
            check(set(self.order(inner, 2)) == {b, c}, "inner tabs selected the wrong windows")
            check(sorted(self.colours(output, inner, 2)) == sorted([FOCUSED, HIDDEN]), "the inner tabs are wrong")
            outers = [self.tab(outer, i, 2)[1] for i in (0, 1)]
            check(a in outers and len(set(outers)) == 2, f"outer tabs selected {outers}")

    def restart(self, members, where):
        """Old tabs do nothing while Narthex is gone; its replacement's tabs work."""
        with self.step(f"{where}.restart"):
            client = self.who()["client"]
            strip = self.strip_of(client)
            other = next(i for i in range(len(members)) if self.tab(strip, i, len(members))[1] != client)
            holder = self.who()["client"]
            found, _ = self.t.wait(r"sophia_live_metadata_shell .*status=ready protected=true peer_pid=(\d+)")
            start = self.t.mark()
            self.log("input", kind="stop-shell", pid=int(found[1]))
            self.t.run(["sh", "-c", f"kill {int(found[1])}"])
            # No record marks the loss on this path (runs ho1, ho2): the next one is
            # the replacement's. The click goes at once; the check below orders them.
            index = (other + 1) % len(members)
            x = strip[0] + strip[2] * (2 * index + 1) // (2 * len(members))
            self.t.point(x, strip[1] + STRIP // 2)
            clicked = self.t.mark()
            self.t.button(True)
            self.t.button(False)
            found, at = self.t.wait(r"status=reconnected protected=true peer_pid=(\d+) .*connection_epoch=(\d+)", start, 15)
            self.log("reconnected", pid=int(found[1]), connection_epoch=int(found[2]),
                     clicked_before=clicked < at, activations=self.t.count("status=activation_admitted", start))
            check(clicked < at, "the replacement connected before the stale click")
            check(self.t.count("status=activation_admitted", start) == 0, "a stale tab was admitted")
            check(self.who()["client"] == holder, "a stale tab moved focus")
            # No record marks the replacement's tabs as drawn (run rs1); the order
            # check below fails if a second was not enough.
            time.sleep(1)
            self.order(strip, len(members))

    def hand_over(self, members):
        """Send every window to the other output."""
        with self.step("hand-over"):
            for i in range(len(members)):
                self.action("super", "m")
                if i + 1 < len(members):
                    self.action("super", "o")
            outputs = {self.scene()[1][self.surfaces[m]]["output"] for m in members}
            check(outputs <= {"2", None} and "2" in outputs, f"windows are on {outputs}")

    def ready(self, together=False):
        with self.step("ready"):
            self.t.wait(r"sophia_live_metadata_shell .*status=ready protected=true ", 0, 40)
            shown, at = self.t.wait("sophia_reference status=presented visible=true", 0, 20)
            self.t.sockets()
            self.t.chord("esc")
            self.t.wait("sophia_reference status=presented visible=false", at)
            for line in [l for l in self.t.lines if "sophia_live_native_head " in l]:
                self.log("head", record=line.split("sophia_live_native_head ", 1)[1])
            if together:
                return
            for i, client in enumerate(CLIENTS):
                if i:
                    self.t.release(f"{self.reads}.{client}")
                self.opened(client, i + 1)
                self.log("opened", client=client, surface=self.surfaces[client])

    def pressure(self, together=True):
        """t407: three terminals start together and draw 400 lines each, two of
        them behind a tab; every tab must then show its terminal's last drawing.
        The control opens and shows each one first, then lets them draw."""
        self.ready(together)
        if not together:
            Path(f"{self.reads}.go").touch()
        with self.step("pressure.drawn"):
            end = time.monotonic() + 90
            while (done := Path(self.reads).read_text().count(" drawn\n") if Path(self.reads).exists() else 0) < len(CLIENTS):
                check(time.monotonic() < end, f"only {done} terminals finished drawing")
                time.sleep(0.2)
            check(len(self.scene()[1]) == len(CLIENTS), f"{len(self.scene()[1])} windows are placed")
            self.settle()
            self.log("observed", withdrawn=self.t.count("reason=quarantine_pressure", 0),
                     saturated=self.t.count("sophia_live_capacity .*status=saturated", 0))
        with self.step("pressure.reveal"):
            strip, found, original = self.strip_of(self.who()["client"]), {}, {}
            filled = {}
            for i in range(len(CLIENTS)):
                after = self.tab(strip, i, len(CLIENTS))[1]
                self.settle()
                output = self.who()["output"]
                image, g = self.image(output), self.scene()[0][output]["geometry"]
                x, y, width, height = self.rect(after)
                scale = image.width / g["width"]
                # Diagnostic only: the middle of an 80x24 terminal of 6x13 cells
                # kept at the bottom left, where a fill made before a resize stays.
                original[after] = image.at(int((x - g["x"] + 243) * scale), int((y - g["y"] + height - 166) * scale))
                # Diagnostic only: how much of the output has this terminal's fill,
                # wherever a fill made before a resize ended up.
                filled[after] = image.count(FILLS[CLIENTS.index(after)])
                found[after] = image.at(int((x - g["x"] + width // 2) * scale), int((y - g["y"] + height // 2) * scale))
            self.log("observed", centre=found, original=original, filled=filled,
                     sizes=Path(f"{self.reads}.size").read_text().split("\n"))
            check(set(found) == set(CLIENTS), f"tabs selected {sorted(found)}")
            for client, channel in zip(CLIENTS, (0, 1, 2)):  # the fill each one drew last
                rgb = bytes.fromhex(found[client])
                check(rgb[channel] > 150 and max(rgb[:channel] + rgb[channel + 1:]) < 80,
                      f"{client} shows {found[client]}, not its last drawing")

    def opened(self, client, count):
        """Wait until the newest terminal is placed, shown and receiving input."""
        end = time.monotonic() + 10
        while sum(1 for _ in self.scene()[1]) < count:
            check(time.monotonic() < end, f"{client} was not placed")
            time.sleep(0.05)
        self.settle()
        check(self.who()["client"] == client, f"{client} did not receive input")
        check(self.visible(client), f"{client} is not shown")

    def logout(self):
        with self.step("logout"):
            if not self.t.control:
                self.t.sockets()
            start = self.t.mark()
            with contextlib.suppress(RuntimeError, OSError, TimeoutError):
                self.t.run([self.t.sophia, "msg", "--socket", self.t.control, "session", "logout"])
            self.t.wait("sophia_live_session_cleanup .*status=clean app_groups=0 frontend_workers=0", start, 20)
            self.t.wait("sophia_live_metadata_broker .*status=stopped", start, 10)

    # The Narthex reference phase (t039, t101)

    def identity(self, epoch, role, pid):
        """Which program a peer runs and whether it is kept in its own namespaces."""
        row = dict(connection_epoch=epoch, role=role, pid=pid, alive=False,
                   comm=None, sha256=None, mnt=None, pidns=None, user=None)
        with contextlib.suppress(RuntimeError, OSError):
            row["comm"] = self.t.run(["cat", f"/proc/{pid}/comm"]).strip()
            row["alive"] = True
            row["sha256"] = self.t.run(["sha256sum", f"/proc/{pid}/exe"]).split()[0]
            for key, name in (("mnt", "mnt"), ("pidns", "pid"), ("user", "user")):
                row[key] = self.t.run(["readlink", f"/proc/{pid}/ns/{name}"]).strip()
        step, self.name = self.name, "reference.identities"
        self.log("identity", **row)
        self.name = step
        return row

    def identities(self, epoch, shell):
        broker, _ = self.t.wait(r"sophia_live_metadata_broker .*status=ready protected=true peer_pid=(\d+)")
        names = self.t.run(["sh", "-c", 'for f in /proc/[0-9]*/exe; do echo "$f $(readlink $f)"; done; :'])
        wm = [int(row.split("/")[2]) for row in names.splitlines() if row.endswith(self.t.wm)]
        check(len(wm) == 1, f"found {len(wm)} window managers")
        rows = [self.identity(epoch, role, pid) for role, pid in
                (("wm", wm[0]), ("metadata_broker", int(broker[1])), ("metadata_shell", shell))]
        check(all(r["alive"] and r["sha256"] and r["mnt"] for r in rows), "a peer identity is missing")
        check(len({r["mnt"] for r in rows}) == 3, "two peers share a mount namespace")

    def switcher(self, start):
        self.log("input", kind="chord", keys=["super", "p"])
        self.t.chord("super", "p")
        self.t.wait("status=shortcut_admitted action=descriptor_switcher", start)
        return self.t.wait(r"sophia_live_metadata_shell .*status=presented candidate_generation=\d+ "
                           r"presentation_epoch=\d+ output=1 visible=true", start)

    def reference(self):
        """Needs --shell-proof-restart-after-visible=1: the first switcher ends Narthex."""
        self.ready()
        with self.step("reference.windows"):
            self.order(self.strip_of(self.first()), 3)
            self.action("super", "s")  # two visible windows, one hidden
        with self.step("reference.opened"):
            shell, _ = self.t.wait(r"sophia_live_metadata_shell .*status=ready protected=true peer_pid=(\d+) .*connection_epoch=1")
            self.identities(1, int(shell[1]))
            start = self.t.mark()
            self.switcher(start)
            self.t.wait("status=proof_restart_triggered visible_presentation=1", start)
            again, at = self.t.wait(r"status=reconnected protected=true peer_pid=(\d+) .*connection_epoch=2", start, 15)
            check(shell[1] != again[1], "the replacement has the old pid")
            check(not self.identity(1, "metadata_shell", int(shell[1]))["alive"], "the old Narthex is still running")
            self.identities(2, int(again[1]))
        with self.step("reference.stale-click"):
            holder = self.who()
            start = self.t.mark()
            g = self.scene()[0]["1"]["geometry"]
            self.log("input", kind="click", x=g["x"] + g["width"] // 2, y=g["y"] + g["height"] // 2, target=None)
            self.t.point(g["x"] + g["width"] // 2, g["y"] + g["height"] // 2)
            self.t.button(True)
            self.t.button(False)
            self.t.wait("status=proof_inert_click observed=true activation=false", start)
            check(self.t.count("status=activation_admitted", start) == 0, "a stale click was admitted")
            after = self.who()
            self.log("observed", before=holder, after=after)
            check(after == holder, "a stale click moved focus")
        with self.step("reference.reopened-click"):
            self.settle()
            shown = sorted((c for c in self.surfaces if self.visible(c)), key=self.surfaces.get)
            check(len(shown) == 2, f"{shown} are visible")
            before = self.who()
            row = next(i for i, c in enumerate(shown) if c != before["client"])
            target = dict(client=shown[row], surface=self.surfaces[shown[row]])
            self.switcher(self.t.mark())
            files = [self.image("1") and self.last]
            g = self.scene()[0]["1"]["geometry"]
            # Two 32 pixel rows, centred on the output.
            x, y = g["x"] + g["width"] // 2, g["y"] + g["height"] // 2 + (16 if row else -16)
            self.t.point(x, y)
            self.log("input", kind="click", x=x, y=y, target=target)
            start = self.t.mark()
            self.t.button(True)
            self.t.button(False)
            _, at = self.t.wait("status=issuer_validated activation=", start)
            _, at = self.t.wait("status=activation_admitted activation=.* outcome=Admitted", at)
            _, at = self.t.wait("status=focus_committed", at)
            self.t.wait(rf"status=focus_applied .*surface={target['surface']} ", at)
            self.settle()
            files.append(self.image("1") and self.last)
            after = self.who()
            self.log("observed", before=before, after=after, target=target,
                     captures=dict(before=files[0], after=files[1]))
            check(after["client"] == target["client"], "the wrong window received Enter")

    # The t020 workload

    def workload(self, seconds):
        """Marked phases around one shell replacement, with the same light load throughout."""
        self.ready()
        with self.step("group"):
            strip = self.strip_of(self.first())
            self.order(strip, 3)
        for phase in ("warm-up", "steady", "restart", "steady-again"):
            with self.step(f"workload.{phase}"):
                if phase == "restart":
                    self.restart(sorted(CLIENTS), "workload")
                    self.name = "workload.restart"
                    continue
                end, turn = time.monotonic() + seconds * (0.5 if phase == "warm-up" else 1), 0
                while time.monotonic() < end:
                    self.tab(strip, turn % 3, 3)
                    turn += 1
                self.log("turns", count=turn)

    # The lock acceptance (t297)

    def ask(self, text):
        """Tell the person at the machine what to do. Follow it with tail -f."""
        self.log("ask", text=text)
        with (self.directory / "PROMPT").open("a") as out:
            out.write(time.strftime("%H:%M:%S ") + text + "\n")

    def attempt(self, secret, start, patience):
        """One password attempt: typed by the person, or by a rehearsal."""
        if REHEARSAL:
            for key in secret:
                self.keys(key)
            self.keys("ret")
        _, at = self.t.wait(LOCK + ".*status=checking ", start, patience)
        return at

    def lock(self):
        """Lock on both outputs, then every case t297 names. Each case runs
        whatever the one before it did, because a person is standing there."""
        self.ready()
        self.keys, locked = self.t.chord, [False]

        def refuse(*names):  # nothing may reach the password field by accident
            if locked[0]:
                raise Failed(f"refused to send {names} while locked")
            self.keys(*names)
        self.t.chord = refuse
        begin = self.t.mark()
        with self.step("lock.engage"):
            self.keys("super", "esc")
            locked[0] = True
            self.t.wait(LOCK + ".*status=locking source=shortcut", begin, 10)
            self.t.wait(LOCK + ".*status=locked ", begin, 10)
            cover, _ = self.t.wait(LOCK + ".*status=covered .*outputs=2 heads=2", begin, 20)
            self.log("covered", record=cover.string.split(LOCK, 1)[1])
            if not REHEARSAL:
                self.t.wait("sophia_live_lock_provider .*status=connected", 0, 30)
        with self.step("lock.wrong-password", always=True):
            start = self.t.mark()
            self.ask("TYPE A WRONG PASSWORD, THEN ENTER")
            at = self.attempt("x", start, 180)
            self.t.wait(LOCK + ".*status=failed .*verdict=Rejected", at, 30)
        with self.step("lock.provider-kill", always=True):
            if REHEARSAL:
                self.log("skipped", reason="a rehearsal has no provider")
            else:
                start = self.t.mark()
                found = self.t.run(["pgrep", "-u", str(os.getuid()), "-x", "kleis"]).split()
                check(len(found) == 1, f"expected one provider, found {found}")
                os.kill(int(found[0]), 9)
                # Session prints no record for a restart, and the same records
                # follow an ordinary unlock, so only a new process proves it.
                again, deadline = found, time.monotonic() + 30
                while again == found and time.monotonic() < deadline:
                    time.sleep(0.5)
                    again = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "kleis"],
                                           capture_output=True, text=True).stdout.split() or found
                self.log("provider", killed=found[0], now=again)
                check(again != found and len(again) == 1, f"no new provider after the kill: {again}")
                self.t.wait("sophia_live_lock_provider .*status=connected", start, 30)
        with self.step("lock.vt-round-trip", always=True):
            start, active = self.t.mark(), Path("/sys/class/tty/tty0/active")
            self.keys("ctrl", "alt", f"f{AWAY}")  # the chord that left Ctrl and Alt held in November
            self.t.wait("sophia_live_session_vt .*status=queued", start, 10)
            self.t.wait("sophia_live_seat .*status=suspended", start, 15)
            check(active.read_text().strip() == f"tty{AWAY}", f"{active.read_text().strip()} is in front")
            time.sleep(3)
            # Back by the terminal's own request: no key is sent on the other VT.
            with open(f"/dev/{self.t.vt}", "rb") as terminal:
                fcntl.ioctl(terminal, VT_ACTIVATE, int(self.t.vt[3:]))
            self.t.wait("sophia_live_seat .*status=active", start, 20)
            check(active.read_text().strip() == self.t.vt, f"{active.read_text().strip()} is in front")
        with self.step("lock.hotplug", always=True):
            if REHEARSAL:
                self.log("skipped", reason="a rehearsal has nobody to pull a cable")
            else:
                start = self.t.mark()
                self.ask("PULL THE BIG MONITOR'S DISPLAYPORT CABLE, AND WAIT")
                # The profile is strict: with a named monitor gone Session holds
                # no output at all and waits. The cable goes back either way.
                try:
                    self.t.wait("sophia_live_output_resolution .*status=waiting", start, 180)
                finally:
                    back = self.t.mark()
                    self.ask("PUT THE CABLE BACK, AND WAIT")
                    self.t.wait(LOCK + ".*status=covered .*outputs=2 ", back, 180)
        with self.step("lock.right-password", always=True):
            start = self.t.mark()
            self.ask("TYPE YOUR PASSWORD, THEN ENTER")
            at = self.attempt("y", start, 180)  # reaching "checking" is what failed in November
            if REHEARSAL:
                self.t.wait(LOCK + ".*status=failed .*verdict=Rejected", at, 30)
                self.log("rehearsal", note="no password unlocks the guest account")
            else:
                self.t.wait(LOCK + ".*status=unlocked ", at, 30)
                locked[0] = False
        with self.step("lock.desktop-back", always=True):
            check(REHEARSAL or self.t.count(LOCK + ".*status=unlocked ") > 0, "the session never unlocked")
            if not locked[0]:
                self.who()  # a terminal still takes Enter
        self.ask("DONE. NOTHING MORE TO DO.")

    def layout(self, name):
        i3 = name in ("i3", "split-tree")
        members = sorted(CLIENTS)
        self.ready()
        with self.step("group"):
            if i3:
                self.action("super", "w")
            self.order(self.strip_of(self.first()), 3)
        self.group("1", members, "output1")
        self.title(3, "output1")
        self.fullscreen("1", 3, "output1")
        self.floating("1", members, "output1")
        (self.splits if i3 else self.frames)("1", members, "output1")
        self.hand_over(members)
        if i3:
            with self.step("group2"):
                self.action("super", "w")
        self.group("2", members, "output2")
        self.fullscreen("2", 3, "output2")
        self.floating("2", members, "output2")
        self.restart(members, "output2")

    def row3(self):
        """t429: three outputs in a row. Hagia has only the "next"
        and "prev" output commands, so both cycles are tested but no direction."""
        self.ready()

        def on(client):
            return self.scene()[1][self.surfaces[client]]["output"]

        def refocus(output):  # by a click, so arranging does not depend on focus-output-next
            client = next(c for c in CLIENTS if on(c) == output)
            self.click(*[a + b for a, b in zip(self.rect(client)[:2], (40, 60))], False)

        with self.step("row3.ready"):
            found = {i: tuple(o["geometry"][k] for k in ("x", "y", "width", "height"))
                     for i, o in self.scene()[0].items()}
            self.log("observed", outputs=found)
            check(found == ROW3, f"outputs are {found}")
            placed = {c: on(c) for c in CLIENTS}
            check(len(self.surfaces) == 3 and "1" in placed.values() and set(placed.values()) <= {"1", None},
                  f"terminals are on {placed}")
        with self.step("row3.focus-cycle"):
            # Only a terminal that takes Enter shows where focus is, so each output gets one first.
            self.action("super", "m")
            self.action("super", "m")
            refocus("1")
            self.action("super", "m")
            refocus("1")
            placed = {c: on(c) for c in CLIENTS}
            self.log("arranged", outputs=placed)
            check(set(placed.values()) == set(ROW3), f"arranging left the terminals on {placed}")
            start, order = self.who()["output"], []
            for _ in range(3):
                self.action("super", "o")
                order.append(self.who()["output"])
            self.log("observed", start=start, order=order)
            check(start == "1" and order[2] == start and set(order) == set(ROW3), f"focus went from {start} to {order}")
        with self.step("row3.move-through"):
            client = self.who()
            check(client["output"] == "1", f"{client} is not on the first output")
            for want in ("2", "3"):
                self.action("super", "m")
                self.log("observed", client=client["client"], output=on(client["client"]))
                check(on(client["client"]) == want, f"the window is on {on(client['client'])}, not {want}")
                check(self.who()["client"] == client["client"], "focus did not follow the window")
        with self.step("row3.backward"):
            for want in ("2", "1"):
                self.action("super", "b")
                self.log("observed", client=client["client"], output=on(client["client"]))
                check(on(client["client"]) == want, f"the window is on {on(client['client'])}, not {want}")
                check(self.who()["client"] == client["client"], "focus did not follow the window back")
            order = []
            for _ in range(3):
                self.action("super", "i")
                order.append(self.who()["output"])
            self.log("observed", order=order)
            check(order == ["3", "2", "1"], f"focus went backward through {order}")
        with self.step("row3.pointer-edges"):
            self.t.point(ROW3["2"][0] - 100, 300)
            time.sleep(0.3)  # the way there crosses edges too; those records must not count
            start = self.t.mark()

            def crossings():
                with self.t.changed:
                    return [list(m.groups()) for line in self.t.lines[start:] if (m := re.search(
                        r"sophia_live_session_pointer .*status=output_transition from_slot=(\d+) to_slot=(\d+)", line))]
            for count in (1, 2):  # right in small steps until the next edge is crossed
                for _ in range(30):
                    if len(crossings()) >= count:
                        break
                    self.t.move(100, 0)
                    time.sleep(0.1)
            self.log("observed", crossings=crossings())
            check(crossings() == [["0", "1"], ["1", "2"]], f"the pointer crossed {crossings()}")

    def session(self, name):
        """Run one named session, then log out whatever happened."""
        with contextlib.suppress(Stopped):
            {"reference": self.reference, "pressure": self.pressure, "pressure-small": self.pressure, "pressure-shown": lambda: self.pressure(False), "workload": lambda: self.workload(75), "lock": self.lock, "row3": self.row3}.get(name, lambda: self.layout(name))()
        self.logout()
        return self.summary()

    def summary(self):
        self.name = "summary"
        self.log("end", result="pass" if not self.failures else "fail", failures=self.failures)
        return self.failures

    def first(self):
        return self.who()["client"]
