#!/usr/bin/env python3
"""Check the tab driver's bookkeeping without a session."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
PROBES = Path(__file__).resolve().parents[1] / "probes"
sys.path.insert(0, str(PROBES))
import desktop_target
import native_tabs
import tab_matrix

ROUTING = "sophia_live_session_input_routing schema=1 pointer_button_count={} pointer_routed_count={} chrome_event_count={}"


class DriverTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.target = desktop_target.Target()
        self.matrix = tab_matrix.Matrix(self.target, self.directory.name, "/nonexistent")
        self.addCleanup(self.matrix.out.close)

    def events(self):
        return [json.loads(row) for row in (Path(self.directory.name) / "driver.jsonl").read_text().splitlines()]

    def feed(self, *rows):
        for row in rows:
            self.target.add(row.encode())

    def test_a_press_held_for_focus_counts_once(self):
        self.feed(ROUTING.format(1, 0, 0), "sophia_live_session_pointer status=focus_handoff_released surface=7 count=1",
                  ROUTING.format(1, 1, 0))
        self.assertEqual(self.target.routed(0), (2, 2, 0))

    def test_a_lost_edge_is_not_counted(self):
        self.feed(ROUTING.format(1, 0, 0), ROUTING.format(1, 1, 0))
        self.assertEqual(self.target.routed(0), (2, 1, 0))

    def test_a_failure_stops_later_steps(self):
        with self.matrix.step("first"):
            tab_matrix.check(False, "stale tab")
        with self.assertRaises(tab_matrix.Stopped), self.matrix.step("second"):
            self.fail("a step ran after a failure")
        self.assertEqual(self.matrix.summary(), 1)
        ends = [(e["step"], e["result"]) for e in self.events() if e["event"] == "end"]
        self.assertEqual(ends, [("first", "fail"), ("second", "not-run"), ("summary", "fail")])

    def test_the_log_closes_when_a_session_raises(self):
        with self.assertRaises(KeyError), self.matrix:
            raise KeyError
        self.assertTrue(self.matrix.out.closed)

    def test_a_truncated_capture_is_refused(self):
        with self.assertRaises(tab_matrix.Failed):
            tab_matrix.Image(b"P7\nWIDTH 2\nHEIGHT 1\nDEPTH 4\nENDHDR\n" + bytes(4))

    def test_every_session_renders_from_the_profile(self):
        text = (PROBES.parent / "fixtures" / "t018_native_tabs.kdl").read_text()
        for name in native_tabs.SESSIONS:
            shown = native_tabs.render(text, name, "/r/narthex", "/r/reads")
            self.assertNotRegex(shown, "@[A-Z]+@")
            self.assertIn(f'layout "{name if name in native_tabs.LAYOUTS else "frame-tree"}"', shown)


if __name__ == "__main__":
    unittest.main()
