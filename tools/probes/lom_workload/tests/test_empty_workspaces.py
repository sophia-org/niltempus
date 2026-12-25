"""Synthetic pictures only. No session, capture or input device is used."""

import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "tests")]
import empty_workspaces as check
from records import InvalidEvidence
import test_soak
from verify_soak import Evidence

BAR, WIDTH, HEIGHT = 24, 200, 40
SLOTS = {0: 10, 1: 30, 2: 50}


def pam(active, width=WIDTH, stray=None):
    rows = [[bytes.fromhex(check.BACKGROUND)] * width for _ in range(BAR)]
    rows += [[b"\0\0\0\xff"] * width for _ in range(HEIGHT - BAR)]
    for x in range(SLOTS[active] - 8, SLOTS[active] + 8):
        for y in range(BAR):
            rows[y][x] = bytes.fromhex(check.ACTIVE[y == BAR - 1])
    if stray:
        rows[stray[1]][stray[0]] = b"\1\0\0\xff"
    head = f"P7\nWIDTH {width}\nHEIGHT {HEIGHT}\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
    return head.encode() + b"".join(b"".join(row) for row in rows)


def captures():
    result = []
    for output in (1, 2):
        for turn, active in enumerate((0, 1, 0), 1):
            picture = check.pixel_summary.summarize(pam(active), BAR, list(SLOTS.values()))
            result.append({"output": output, "active": active, "slots": list(SLOTS), "picture": {
                "output": str(output), "output_generation": "1", "presentation_generation": str(turn), **picture}})
    return result


class EmptyWorkspaceTests(unittest.TestCase):
    def verify(self, shots):
        return check.verify(shots, {1: WIDTH, 2: WIDTH}, BAR)

    def test_a_b_a_passes_and_each_difference_fails(self):
        self.assertEqual(self.verify(captures())["status"], "pass")

        def picture(**fields):
            return lambda shots: shots[4]["picture"].update(fields)
        summary = lambda *args, **kw: check.pixel_summary.summarize(pam(*args, **kw), BAR, list(SLOTS.values()))
        for reason, change in (
                ("three captures", lambda s: s.pop()),
                ("three captures", lambda s: s.reverse()),
                ("A, B, A", lambda s: s[4].update(active=0)),
                ("not black", picture(**summary(1, stray=(199, 39)))),
                ("not black: \\[0, 24", picture(**summary(1, stray=(0, 24)))),
                ("bar background", picture(**summary(1, stray=(100, 5)))),
                ("workspace 1 alone", picture(**summary(0))),  # The highlight did not move.
                ("workspace 1 alone", picture(slots=[check.ACTIVE, check.ACTIVE, check.INACTIVE])),
                ("another output", picture(output="1")),
                ("output changed", picture(output_generation="2")),
                ("older frame", picture(presentation_generation="1"))):
            with self.subTest(reason=reason):
                shots = copy.deepcopy(captures())
                change(shots)
                with self.assertRaisesRegex(InvalidEvidence, reason):
                    self.verify(shots)

    def test_the_sandbox_command_returns_colours_and_reports_refusal(self):
        with tempfile.TemporaryDirectory() as scratch:
            fake, image = Path(scratch, "sophia"), Path(scratch, "image")
            image.write_bytes(pam(1))
            for body, passes in ((f'cp {image} "$4"; echo output=$2 presentation_generation=7', True), ("exit 1", False)):
                fake.write_text(f"#!/bin/sh\n{body}\n")
                fake.chmod(0o755)
                command = check.capture_command(fake, 2, "ab12", BAR, SLOTS.values())
                # Sophia refuses a launch argument above 4096 bytes. Keep /tmp private to this test.
                self.assertLess(max(len(word.encode()) for word in command), 4096)
                command[2] = command[2].replace("/tmp/", scratch + "/")
                text = subprocess.run(command, capture_output=True, text=True, check=True).stdout
                self.assertLess(len(text), 600)
                if passes:
                    found = check.summary_in("noise\n" + text, "ab12")
                    self.assertEqual((found["output"], found["presentation_generation"], found["stray"]), ("2", "7", None))
                    self.assertEqual(found["slots"], [check.INACTIVE, check.ACTIVE, check.INACTIVE])
                    self.assertIsNone(check.summary_in(text, "cd34"))
                    with self.assertRaisesRegex(InvalidEvidence, "answered twice"):
                        check.summary_in(text * 2, "ab12")
                else:
                    with self.assertRaisesRegex(InvalidEvidence, "refused"):
                        check.summary_in(text, "ab12")

    def test_a_truncated_picture_is_refused(self):
        with self.assertRaisesRegex(ValueError, "wrong size"):
            check.pixel_summary.summarize(pam(0)[:-4], BAR, [10])

    def test_a_switch_needs_two_later_frames(self):
        limits = test_soak.budgets()
        rows, _, steps, _, _ = test_soak.soak_run(limits)
        step = next(s for s in steps if s["kind"] == "click")
        lines = [f"{n}\t0\t{boot // 1000}\t{text}" for n, (boot, text) in enumerate(sorted(rows, key=lambda r: r[0]), 1)]
        shown = [i for i, line in enumerate(lines) if "status=presented" in line and f" output={step['output']} " in line
                 and int(line.split("\t")[2]) * 1000 >= step["usec"] + test_soak.OFFSET]
        for index, ready in ((shown[0] - 5, False), (shown[0], False), (shown[1], True)):
            self.assertIs(check.switched(Evidence(lines[:index + 1]), step, limits), ready)


if __name__ == "__main__":
    unittest.main()
