"""The tty4 runner must refuse anything but an idle terminal and unchanged inputs."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(__file__).resolve().parents[1] / "native_vt4"
sys.path.insert(0, str(TOOL))
import campaign
import prepare

IDLE = {"Name": "_greeter", "Seat": "seat0", "VTNr": "7", "Type": "tty", "Active": "yes", "State": "active"}


class Runner(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.pinned = Path(self.directory.name) / "profile"
        self.pinned.write_text("one")
        campaign.BASE = prepare.prepare(self.directory.name, 60, ["/usr/bin/true"], [self.pinned])
        self.login, self.occupants = IDLE, "123 agetty\n"

    def run_tool(self, argv, **_):
        if argv[0] == "ps":
            return subprocess.CompletedProcess(argv, 0 if self.occupants else 1, self.occupants, "")
        out = "c1\n" if argv[1] == "list-sessions" else "".join(f"{k}={v}\n" for k, v in self.login.items())
        return subprocess.CompletedProcess(argv, 0, out, "")

    def refused(self, words):
        with self.assertRaisesRegex(RuntimeError, words):
            campaign.verify(self.run_tool)

    def test_idle_terminal_is_accepted(self):
        self.assertEqual(campaign.verify(self.run_tool)["bound"], 60)

    def test_changed_input(self):
        self.pinned.write_text("two")
        self.refused("Pinned input changed")

    def test_earlier_attempt(self):
        (campaign.BASE / "user.log").write_text("")
        self.refused("already been attempted")

    def test_occupied_terminal(self):
        for self.occupants in ("", "123 bash\n", "123 agetty\n124 bash\n"):
            self.refused("not an idle login prompt")

    def test_user_logins(self):
        user = IDLE | {"Name": "niltempus"}
        for change in ({"Type": "wayland", "Active": "no"}, {"Active": "yes"}):
            self.login = user | change
            self.refused("refusing to take the screens")
        self.login = user | {"VTNr": "4", "Active": "no"}
        self.refused("not an idle login prompt")
        self.login = user | {"VTNr": "1", "Active": "no"}
        campaign.verify(self.run_tool)


if __name__ == "__main__":
    unittest.main()
