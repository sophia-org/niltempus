"""Device-free checks: events go to a temporary file, never to /dev/uinput."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "probes"))
import uinput_desktop as desktop
import uinput_text_injector as uinput


class DesktopTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.active = Path(scratch.name) / "active"
        self.active.write_text("tty4\n")
        self.sink = Path(scratch.name) / "events"

    def open(self):
        fd = os.open(self.sink, os.O_WRONLY | os.O_CREAT, 0o600)
        return desktop.Desktop("tty4", fd, self.active, interval=0)

    def events(self):
        return [row[2:] for row in uinput.INPUT_EVENT.iter_unpack(self.sink.read_bytes())
                if row[2] != uinput.EV_SYN]

    def test_chord_releases_in_reverse_order(self):
        with self.open() as device:
            device.chord("super", "shift", "f")
        self.assertEqual(self.events(), [
            (1, 125, 1), (1, 42, 1), (1, 33, 1), (1, 33, 0), (1, 42, 0), (1, 125, 0)])

    def test_drag_covers_the_whole_distance(self):
        with self.open() as device:
            device.drag(-37, 53, "right", "super", steps=8)
        rows = self.events()
        self.assertEqual(sum(v for k, c, v in rows if (k, c) == (2, 0)), -37)
        self.assertEqual(sum(v for k, c, v in rows if (k, c) == (2, 1)), 53)
        self.assertEqual(rows[-2:], [(1, 0x111, 0), (1, 125, 0)])

    def test_vt_switch_releases_held_keys_and_stops(self):
        device = self.open()
        device.press(desktop.KEYS["super"])
        self.active.write_text("tty7\n")
        for action in (lambda: device.press(30), lambda: device.move(1, 1), device.click):
            with self.assertRaises(desktop.WrongTerminal):
                action()
        self.assertEqual(self.events(), [(1, 125, 1), (1, 125, 0)])
        self.assertIsNone(device.fd)

    def test_refuses_to_start_on_another_terminal(self):
        self.active.write_text("tty7\n")
        with self.assertRaises(desktop.WrongTerminal):
            desktop.Desktop("tty4", None, self.active)

    def test_emergency_key_is_not_available(self):
        self.assertNotIn(uinput.KEY_BACKSPACE, desktop.KEYS.values())

    def test_device_reports_the_virtual_bus(self):
        self.assertEqual(desktop.BUS_VIRTUAL, 0x06)


if __name__ == "__main__":
    unittest.main()
