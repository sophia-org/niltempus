"""Require one complete report from the refusing shell peer."""
import unittest

from launcher import PASSED, Refusal


class LauncherLog(unittest.TestCase):
    def test_serial(self):
        Refusal().check(b"SOPHIA_LIBRARY_OK\r\r\n" + PASSED + b"\r\r\nEXIT=0\r\r\n")

    def test_exit_alone_partial_and_duplicate_results_fail(self):
        for log in (b"EXIT=0", PASSED[:-1], b"unexpected " + PASSED, PASSED + b"\n" + PASSED):
            with self.subTest(log=log), self.assertRaises(ValueError):
                Refusal().check(log)


if __name__ == "__main__":
    unittest.main()
