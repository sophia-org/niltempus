"""run_session with stand-in programs. No terminal, session or input device is used."""

import contextlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from records import InvalidEvidence
import run_session

PROFILE = '''output {
    named DP-2 {
        policy-key 1
        mode "2560x1440@120"
        scale 1
        position 0 0
        enabled #true
    }
    named HDMI-A-2 {
        mode "1920x1080@60"
        scale 1
        position 2560 0
        enabled #true
    }
    named DP-9 {
        mode "800x600@60"
        enabled #false
    }
}
'''


class RunSessionTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.release = self.root / "releases/one"
        self.done = self.root / "done"
        for name, text in {
                "manifest": "release_id=one\ncommit=abc\n",
                "share/sophia-niltempus-desktop/desktop.kdl": PROFILE,
                # The stand-in session ends only when `sophia msg` logs it out.
                "bin/sophia-niltempus-desktop-session":
                    f"#!/bin/sh\n[ \"$1\" = --frame-history=full ] || exit 9\n"
                    f"[ -f \"$BASH_ENV\" ] || exit 8\n[ -z \"${{SOPHIA_STRAY:-}}\" ] || exit 7\n"
                    f"while [ ! -e {self.done} ]; do sleep 0.05; done\n",
                "target/release/sophia":
                    f"#!/bin/sh\n[ \"$*\" = \"msg --socket /s --json session logout\" ] || exit 2\n"
                    f"case \"$(cat {self.root}/reply 2>/dev/null)\" in\n"
                    f"  denied) echo '{{\"outcome\":\"denied\"}}'; exit 1;;\n"
                    f"  unknown) : > {self.done}; echo '{{\"outcome\":\"unknown\"}}' >&2; exit 2;;\n"
                    f"  *) : > {self.done}; echo '{{\"outcome\":\"completed\"}}';;\nesac\n"}.items():
            path = self.release / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        self.seal()

    def seal(self):
        files = [p for p in self.release.rglob("*") if p.is_file() and p.name != "SHA256SUMS"]
        sums = subprocess.run(["sha256sum", *(str(p.relative_to(self.release)) for p in files)],
                              cwd=self.release, capture_output=True, text=True, check=True).stdout
        (self.release / "SHA256SUMS").write_text(sums)
        for path in (self.release, *self.release.rglob("*")):
            path.chmod(0o755)

    def check(self):
        return run_session.check_release(self.release, self.release.parent, os.getuid())

    def test_release_must_be_the_exact_sealed_directory(self):
        self.assertEqual(self.check()["commit"], "abc")
        link = self.release.parent / "current"
        link.symlink_to(self.release)
        with self.assertRaisesRegex(InvalidEvidence, "one real directory"):
            run_session.check_release(link, self.release.parent, os.getuid())
        with self.assertRaisesRegex(InvalidEvidence, "changed by others"):
            run_session.check_release(self.release, self.release.parent, os.getuid() + 1)
        (self.release / "manifest").chmod(0o777)
        with self.assertRaisesRegex(InvalidEvidence, "changed by others"):
            self.check()
        (self.release / "manifest").chmod(0o755)
        (self.release / "target/release/sophia").write_text("changed")
        with self.assertRaises(subprocess.CalledProcessError):
            self.check()

    def test_outputs_come_from_the_enabled_entries(self):
        self.assertEqual(run_session.panel_outputs(PROFILE), [(0, 0, 2560), (2560, 0, 1920)])
        with self.assertRaises(InvalidEvidence):
            run_session.panel_outputs(PROFILE.replace("scale 1", "scale 2"))

    def test_terminal_must_be_the_active_tty4_login(self):
        facts = f"User={os.getuid()}\nSeat=seat0\nVTNr=4\nActive=yes\n"
        active = self.root / "active"
        active.write_text("tty4\n")
        terminal, real = mock.Mock(st_rdev=os.makedev(4, 4)), os.stat
        with mock.patch.object(run_session.os, "ttyname", return_value="/dev/tty4") as name, \
                mock.patch.object(run_session.os, "stat", lambda p, **k: terminal if p == 0 else real(p, **k)), \
                mock.patch.object(run_session.soak.desktop, "ACTIVE_VT", active), \
                mock.patch.dict(os.environ, XDG_SESSION_ID="9", XDG_RUNTIME_DIR=str(self.root)):
            run_session.check_terminal(lambda *_, **__: facts)
            for bad in (facts.replace("VTNr=4", "VTNr=7"), facts.replace("yes", "no")):
                with self.assertRaises(InvalidEvidence):
                    run_session.check_terminal(lambda *_, **__: bad)
            with mock.patch.dict(os.environ, XDG_RUNTIME_DIR="/"), \
                    self.assertRaisesRegex(InvalidEvidence, "runtime directory"):
                run_session.check_terminal(lambda *_, **__: facts)
            active.write_text("tty7\n")
            with self.assertRaisesRegex(InvalidEvidence, "foreground"):
                run_session.check_terminal(lambda *_, **__: facts)
            name.return_value = "/dev/pts/3"
            with self.assertRaisesRegex(InvalidEvidence, "not started on"):
                run_session.check_terminal(lambda *_, **__: facts)

    def test_socket_is_accepted_only_from_the_sessions_own_process(self):
        path = self.root / "sophia-control-1/admin.9p"
        path.parent.mkdir()
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(path))
            server.listen()
            stale = self.root / "sophia-control-0/admin.9p"
            stale.parent.mkdir()
            with socket.socket(socket.AF_UNIX) as gone:
                gone.bind(str(stale))
            find = run_session.control_socket
            self.assertEqual(find(self.root, os.getpid(), sys.executable), path)
            with self.assertRaises(InvalidEvidence):
                find(self.root, os.getpid(), "/bin/sh")
            other = subprocess.Popen(["sleep", "30"])
            try:
                with self.assertRaises(InvalidEvidence):
                    find(self.root, other.pid, sys.executable)
            finally:
                other.kill()
                other.wait()

    def test_session_record_must_belong_to_the_started_process(self):
        record = self.root / "state/s1"
        record.mkdir(parents=True)
        text = f"owner_pid={os.getpid()}\nrelease_commit=abc\nsophia_binary_sha256=d\n"
        (record / "manifest").write_text(text)
        find = lambda child, digest="d": run_session.find_session(
            self.root / "state", child, {"commit": "abc"}, digest)
        self.assertEqual(find(os.getppid()), record)
        self.assertIsNone(find(2 ** 22 + 1))
        with self.assertRaisesRegex(InvalidEvidence, "another release"):
            find(os.getpid(), "e")

    def drive(self, soak_status, *, control=None):
        (self.root / "session").mkdir()
        (self.root / "session/manifest").write_text("owner_pid=1\n")
        evidence, started = self.root / "evidence", []
        popen = subprocess.Popen

        def record(*args, **kwargs):
            started.append(popen(*args, **kwargs))
            return started[-1]

        def soaked(_):
            if isinstance(soak_status, Exception):
                raise soak_status
            return soak_status

        with mock.patch.multiple(run_session, check_release=lambda _: {"release_id": "one", "commit": "abc"}, check_terminal=lambda: None,
                                 find_session=lambda *_: self.root / "session", ready=lambda *_: True,
                                 control_socket=control or (lambda *_: "/s")), \
                mock.patch.object(run_session.soak, "main", soaked), \
                mock.patch.object(run_session.verify_soak, "main", lambda _: print("{}") or 0) as _, \
                mock.patch.object(run_session.subprocess, "Popen", record), \
                mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root), SOPHIA_STRAY="1"), \
                contextlib.redirect_stdout(io.StringIO()):
            status = run_session.main([str(self.release), str(evidence)])
        return status, json.loads((evidence / "session.json").read_text()), started[0], evidence

    def test_a_good_run_logs_out_and_keeps_a_verdict(self):
        status, result, child, evidence = self.drive(0)
        self.assertEqual((status, result["session_exit"], child.returncode), (0, 0, 0))
        self.assertTrue((evidence / "verdict.json").exists())

    def test_a_failed_soak_still_logs_out_and_fails(self):
        for failure in (1, InvalidEvidence("the session locked")):
            with self.subTest(failure):
                self.setUp()
                status, result, child, evidence = self.drive(failure)
                self.assertEqual((status, child.returncode), (1, 0))
                self.assertFalse((evidence / "verdict.json").exists())

    def test_logout_reply_decides_whether_to_wait(self):
        (self.root / "reply").write_text("unknown")
        status, result, child, _ = self.drive(0)
        self.assertEqual((status, result["logout"], child.returncode), (0, "unknown", 0))
        self.setUp()
        (self.root / "reply").write_text("denied")
        status, result, child, _ = self.drive(0)
        self.assertEqual((status, result["logout_error"]), (1, "logout was not accepted: denied"))
        self.assertIsNone(child.poll())
        self.done.touch()
        self.assertEqual(child.wait(timeout=5), 0)

    def test_an_unproved_socket_is_not_used_and_nothing_is_signalled(self):
        def refuse(*_):
            raise InvalidEvidence("no single admin socket belongs to this session")
        status, result, child, _ = self.drive(0, control=refuse)
        self.assertEqual(status, 1)
        self.assertIn("no single admin socket", result["logout_error"])
        self.assertIsNone(child.poll())
        self.done.touch()  # Ours to end: the stand-in started by this test.
        self.assertEqual(child.wait(timeout=5), 0)


if __name__ == "__main__":
    unittest.main()
