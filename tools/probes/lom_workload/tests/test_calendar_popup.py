"""A pretend desktop and synthetic pictures only. No session, capture or input device is used."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import calendar_popup as popup
import calendar_summary
import empty_workspaces
from records import U64, InvalidEvidence

BAR = 24
SCREENS = {1: (1280, 800), 2: (1920, 1080)}
CLOCK, CLOSE, NEXT, PREVIOUS = U64 - 3, U64 - 2, U64 - 1, U64
SLOT_X = {0: 10, 1: 30, 2: 50}


class Desktop(popup.Check):
    """Lom and Sophia as this probe expects them. `fault` changes one behaviour."""

    def __init__(self, fault=None):
        self.args = SimpleNamespace(session_dir=None)
        self.budgets = {"bar_height": BAR, "output_count": 2}
        self.origins = {1: (0, 0, 1280), 2: (1280, 0, 1920)}
        self.slots = {output: dict(SLOT_X) for output in SCREENS}
        self.fault, self.device, self.captures = fault, self, []
        self.rows, self.event, self.inputs = [], 0, 0
        self.open, self.month, self.paged, self.workspace = None, 0, False, {1: 0, 2: 0}

    def calibrate(self):
        pass

    def wait(self, until):
        pass

    def go(self, x, y):
        self.at = x, y

    def until(self, test, seconds, what):
        for _ in range(3):
            if result := test():
                return result
        raise InvalidEvidence(f"timed out waiting for {what}")

    def last(self):
        return len(self.rows)

    def evidence(self):
        states = [{"output": o, "slot": s, "indicator": 3 * o + s, "action": 10 * o + s}
                  for o in SCREENS for s in SLOT_X]
        return SimpleNamespace(host={"sophia_shell_action_receipt": self.rows,
                                     "sophia_shell_indicator_state": states})

    def issue(self, output, target, **change):
        self.event += 1
        row = dict.fromkeys(popup.ACTION.split(), 1) | {
            "output": output, "target_id": target, "action": target, "event_id": self.event}
        for status, disposition in (("issued", "0"), ("acknowledged", "1")):
            self.rows.append({**row, "status": status, "disposition": disposition, "seq": len(self.rows) + 1,
                              **(change if status == "acknowledged" else {})})

    def place(self, output):
        width, height = SCREENS[output]
        x, y, w, h = popup.placement(popup.CLOCK_LEFT[width], width, height, BAR)
        return {"moved": (x + 1, y, w, h), "tall": (x, y, w, h + 1)}.get(self.fault, (x, y, w, h))

    def click(self):
        self.inputs += 1
        output = 1 if self.at[0] < 1280 else 2
        x, y = self.at[0] - self.origins[output][0], self.at[1]
        if self.open:
            left, top, w, h = self.place(output)
            if left <= x < left + w and top <= y < top + h:
                return self.header(output, x - left, y - top)
            self.open = None if self.fault != "stuck" else self.open
            self.event += self.fault != "unnumbered"
            if self.fault != "passed through":
                return None
        edge = popup.CLOCK_LEFT[SCREENS[output][0]] - (self.fault == "wide clock")
        if x >= edge:
            self.open, self.month = output, 0
            return self.issue(output, CLOCK)
        for slot, middle in SLOT_X.items():
            if abs(x - middle) < 10:
                self.workspace[output] = slot
                self.issue(output, 3 * output + slot)

    def header(self, output, x, y):
        # Lom's own target rectangles for this and the previous month's title.
        now, before = popup.months(time.localtime())
        next_x, close_x = LAYOUT[len(now if not self.month else before)]
        buttons = {PREVIOUS: (10, 32), NEXT: (next_x, next_x + 21), CLOSE: (close_x, close_x + 21)}
        for target, (left, right) in buttons.items():
            if left <= x < right and 44 <= y < 68:
                named = {NEXT: PREVIOUS}.get(target, target) if self.fault == "swapped" else target
                self.issue(output, named, **({"disposition": "2"} if self.fault == "refused" else {}))
                if self.fault == "twice":
                    self.issue(output, target)
                if target == CLOSE:
                    self.open = None
                elif self.fault != "frozen":
                    self.month += 1 if target == NEXT else -1
                    self.paged = True

    def picture(self, output, numbers, script):
        width, height = SCREENS[output]
        *box, clock = numbers
        image = pam(width, height, self.place(output) if self.open == output else None, self.month,
                    "2d2d2dff" if self.fault == "colour" else popup.BACKGROUND,
                    torn=self.fault == "torn", day=2 if self.fault == "other day" and self.paged else 1)
        return json.loads(json.dumps({"output": str(output), **script.summarize(image, BAR, box, clock, "6699ccff")}))


# Title length to the left edge of `next` and `close`, printed by Lom's layout.
LAYOUT = {8: (102, 128), 9: (110, 136), 10: (118, 144), 11: (126, 152), 12: (134, 160), 13: (142, 167), 14: (149, 175)}


def pam(width, height, box, month=0, colour=popup.BACKGROUND, torn=False, day=1):
    rows = [bytes.fromhex(popup.BACKGROUND) * width] * BAR + [b"\0\0\0\xff" * width] * (height - BAR)
    if box:
        x, y, w, h = box
        for at in range(max(y, BAR), y + h):
            body = bytearray(bytes.fromhex(colour) * w)
            if at == y + 100:
                body[40 * day:40 * day + 8] = bytes.fromhex("6699ccff" if month == 0 else "ffffffff") * 2
            if torn and at == y + h - 1:
                body[400:404] = bytes.fromhex("2d2d2dff")
            rows[at] = rows[at][:x * 4] + bytes(body) + rows[at][(x + w) * 4:]
    head = f"P7\nWIDTH {width}\nHEIGHT {height}\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
    return head.encode() + b"".join(rows)


class CalendarTests(unittest.TestCase):
    def test_both_outputs_pass(self):
        desktop = Desktop()
        result = desktop.run()
        self.assertEqual((result["status"], result["outputs"]), ("pass", 2))
        one = [row["name"] for row in result["actions"] if row["output"] == 1]
        self.assertEqual(one, ["just left of the clock", "first clock pixel", "previous", "next", "close",
                               "last clock pixel", "outside the calendar", "the same place again", "first workspace"])
        self.assertEqual(desktop.workspace, {1: 0, 2: 0})

    def test_each_fault_fails(self):
        for fault, reason in (
                ("moved", "this month"), ("tall", "this month"), ("torn", "this month"),
                ("swapped", "another target"), ("other day", "this month again"), ("colour", "this month"), ("frozen", "previous month"),
                ("refused", "acknowledged action"), ("twice", "acknowledged action"),
                ("wide clock", "left of the clock"), ("stuck", "after dismissal"),
                ("unnumbered", "not one dismissal"), ("passed through", "outside the calendar issued")):
            with self.subTest(fault):
                with self.assertRaisesRegex(InvalidEvidence, reason):
                    Desktop(fault).run()

    def test_no_input_where_capture_is_refused(self):
        desktop = Desktop()
        with (patch.object(desktop, "picture", side_effect=InvalidEvidence("capture was refused")),
              patch.object(desktop, "calibrate", side_effect=AssertionError),
              self.assertRaisesRegex(InvalidEvidence, "refused")):
            desktop.run()
        self.assertEqual(desktop.inputs, 0)

    def test_placement_follows_the_roomiest_side_that_fits(self):
        for anchor, width, height, expected in (
                (1161, 1280, 800, (816, 5)), (1781, 1920, 1080, (1436, 5)), (2421, 2560, 1440, (2076, 5)),
                (700, 1280, 800, (705, 29)),     # More room below.
                (776, 1280, 800, (781, 29)),     # Equal room: below, away from the bar.
                (777, 1280, 800, (432, 5)),
                (1000, 1200, 2000, (655, 5))):   # Below has more room but would leave the screen.
            self.assertEqual(popup.placement(anchor, width, height, BAR), (*expected, 340, 280))
        with self.assertRaises(ValueError):
            popup.placement(300, 400, 2000, BAR)

    def test_buttons_are_hit_near_the_middle_for_every_month(self):
        for month in range(1, 13):
            title = time.strftime("%B %Y", (2026, month, 1, 0, 0, 0, 0, 1, -1))
            for name, left in zip(("next", "close"), LAYOUT[len(title)]):
                self.assertLessEqual(abs(round(popup.button_x(name, title)) - (left + 11)), 1, title)
        self.assertEqual(popup.months(time.strptime("2026-01-31", "%Y-%m-%d")), ("January 2026", "December 2025"))

    def test_target_numbers_avoid_the_workspaces(self):
        self.assertEqual(popup.targets([{"indicator": U64, "action": U64 - 2}]),
                         {"previous": U64 - 1, "next": U64 - 3, "close": U64 - 4, "clock": U64 - 5})

    def test_the_sandbox_command_reports_the_calendar(self):
        with tempfile.TemporaryDirectory() as scratch:
            fake, image = Path(scratch, "sophia"), Path(scratch, "image")
            image.write_bytes(pam(1280, 800, (816, 5, 340, 280)))
            fake.write_text(f'#!/bin/sh\ncp {image} "$4"; echo output=$2 presentation_generation=7\n')
            fake.chmod(0o755)
            command = empty_workspaces.capture_command(fake, 1, "ab12", BAR, [816, 5, 340, 280, 44], calendar_summary)
            # Sophia refuses a launch argument above 4096 bytes. Keep /tmp private to this test.
            self.assertLess(max(len(word.encode()) for word in command), 4096)
            command[2] = command[2].replace("/tmp/", scratch + "/")
            text = subprocess.run(command, capture_output=True, text=True, check=True).stdout
            found = empty_workspaces.summary_in(text, "ab12")
            self.assertEqual((found["output"], found["found"], found["edge"], found["today"]),
                             ("1", [816, 24, 1155, 284], [popup.BACKGROUND], 2))
            self.assertLess(len(json.dumps(found)), 600)

    def test_untrusted_output_is_bounded_and_starts_at_the_capture(self):
        with tempfile.TemporaryDirectory() as scratch:
            log = Path(scratch, "log")
            log.write_bytes(b"old" + b"x" * empty_workspaces.CONSOLE_LIMIT)
            self.assertEqual(len(empty_workspaces.console_since(log, 3)), empty_workspaces.CONSOLE_LIMIT)
            with self.assertRaisesRegex(InvalidEvidence, "too much"):
                empty_workspaces.console_since(log, 2)


if __name__ == "__main__":
    unittest.main()
