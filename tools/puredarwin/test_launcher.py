"""Check refusal and protected launch reports from the serial console."""
import unittest

from attach import Attach
from launcher import PASSED, Refusal


class LauncherLog(unittest.TestCase):
    def test_serial(self):
        Refusal().check(b"SOPHIA_LIBRARY_OK\r\r\n" + PASSED + b"\r\r\nEXIT=0\r\r\n")

    def test_exit_alone_partial_and_duplicate_results_fail(self):
        for log in (b"EXIT=0", PASSED[:-1], b"unexpected " + PASSED, PASSED + b"\n" + PASSED):
            with self.subTest(log=log), self.assertRaises(ValueError):
                Refusal().check(log)


class ProtectedLog(unittest.TestCase):
    def test_fresh_launch_after_retirement(self):
        steps = [b"SHELL acknowledged 1 r7 limits", b"SHELL allocated 1 640x180", b"SHELL retired 1",
                 b"SHELL acknowledged 2 r7 limits", b"SHELL allocated 2 480x160", b"SHELL retired 2",
                 b"SHELL refused 3 owned-ring", b"SHELL retired 3"]
        Attach().check(b"\r\r\nservice startup\r\r\n".join(steps))
        for bad in (steps[:-1], steps + steps, steps[::-1], steps[:3] * 2, steps[:6],
                    steps[:6] + steps[7:], steps[:1] + steps[2:],
                    steps[:4] + [b"SHELL allocated 2 640x180"] + steps[5:],
                    steps + [b"CODE SIGNING: cs_invalid_page"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Attach().check(b"\n".join(bad))


if __name__ == "__main__":
    unittest.main()
