"""run_captures with stand-in programs. No terminal, session, capture or input device is used."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "tests")]
from records import InvalidEvidence
import run_captures
import run_session
import test_run_session
from test_soak import budgets, lines, words
from verify_soak import Evidence

REPOSITORY = HERE.parents[2]
ENTRY = REPOSITORY / "tools/installed/sophia-niltempus-desktop-session"
PROFILE = (REPOSITORY / "tools/fixtures/lom_bemenu_desktop.kdl").read_text().replace("scale auto", "scale 1")


class PrivateFileTests(unittest.TestCase):
    def test_profile_only_loses_lines(self):
        private = run_captures.private_profile(PROFILE)
        left = iter(PROFILE.splitlines())
        self.assertTrue(all(line in left for line in private.splitlines()))
        gone = len(PROFILE.splitlines()) - len(private.splitlines())
        self.assertEqual(gone, 12)
        for kept in ('control "host-admin"', 'shell-component "panel" "bar"', "lock-provider", "session:logout"):
            self.assertEqual(private.count(kept), PROFILE.count(kept))

    def test_anything_else_that_could_start_is_refused(self):
        for old, new in (
                ('    terminal "terminal"\n', '    terminal "terminal"\n    application "x" { exec "/x"; }\n'),
                ('    terminal "terminal"\n', ""),
                ('    startup\n', '    startup "terminal"\n'),
                ('    startup\n', ""),
                ('    startup\n', '    startup\n    shell-component "dock" "dock" {\n    }\n'),
                ('    bind Super+Return session:spawn-terminal\n',
                 '    bind Super+Return session:spawn-terminal\n    bind Super+x session:spawn-terminal\n')):
            with self.subTest(new or old):
                self.assertEqual(PROFILE.count(old), 1)
                with self.assertRaises(InvalidEvidence):
                    run_captures.private_profile(PROFILE.replace(old, new))

    def test_core_permits_exactly_the_enabled_outputs(self):
        core = run_captures.private_core(PROFILE)
        self.assertEqual([line.strip() for line in core.splitlines() if "capture-output" in line],
                         ['capture-output "pci-0000:03:00.0/DP-1"', 'capture-output "pci-0000:03:00.0/HDMI-A-1"'])
        self.assertEqual(core.count("recipe "), 1)
        self.assertNotIn("application", core)
        bare = run_captures.private_core(test_run_session.PROFILE)
        self.assertIn('capture-output "DP-2"\n            capture-output "HDMI-A-2"\n        }', bare)
        with self.assertRaisesRegex(InvalidEvidence, "two enabled"):
            run_captures.private_core(PROFILE.replace("enabled #true", "enabled #false", 2))

    def test_command_is_the_release_entrys_own(self):
        with tempfile.TemporaryDirectory() as scratch:
            entry = Path(scratch) / "bin/sophia-niltempus-desktop-session"
            entry.parent.mkdir()
            entry.write_text(ENTRY.read_text())
            expected = [f"{scratch}/bin/sophia-hagia-session", f"--wm-process={scratch}/target/release/hagia",
                        "--wm-transport=9p2000.L"]
            added = ["--frame-history=full", "--config=/c"]
            self.assertEqual(run_captures.session_command(Path(scratch), "/c"), expected + added)
            entry.write_text(ENTRY.read_text().replace('"$@"', '\\\n    --lean "$@"'))
            self.assertEqual(run_captures.session_command(Path(scratch), "/c"), [*expected, "--lean", *added])
            for new in ('"$other" "$@"', "--last"):
                entry.write_text(ENTRY.read_text().replace('"$@"', new))
                with self.assertRaisesRegex(InvalidEvidence, "unknown session entry"):
                    run_captures.session_command(Path(scratch), "/c")


def journal_rows():
    """[(boot usec, text)] of a passing capture session."""
    return [
        (1, words("sophia_session_profile", status="loaded", role="core", digest="c0de")),
        (2, words("sophia_live_session_lock", status="authenticator_ready")),
        (3, words("sophia_shell_component", status="negotiated", slot=0, role="bar", connection_epoch=1,
                  content_grant_epoch=1, revision=13, gpu_mode="direct")),
        (4, words("sophia_live_shell_content", status="presented", output=1, candidate_generation=1,
                  presentation_epoch=1, connection_epoch=1, content_grant_epoch=1, staging_bytes=0,
                  resident_bytes=1, retiring_bytes=0, backing_bytes=1)),
        (5, words("sophia_live_session_quiescence", status="started", reason="logout_complete")),
        (6, words("sophia_live_session_quiescence", status="complete", reason="logout_complete")),
        (7, words("sophia_shell_component", status="process_exited", slot=0, connection_epoch=1, exit="signal")),
        (8, words("sophia_shell_components_shutdown", status="quiescent")),
        (9, words("sophia_live_session_cleanup")),
    ]


class VerdictTests(unittest.TestCase):
    def verify(self, rows, health=None, outcome=None):
        rows = [(at * 1_000_000, text) for at, text in rows]
        return run_captures.verify(
            Evidence(lines(rows)), {"recording": "stopped", "discarded": "0", "storage_errors": "0", **(health or {})},
            {"status": "exited", "exit_status": "0", **(outcome or {})}, budgets(), "c0de")

    def test_a_clean_session_passes(self):
        self.assertEqual(self.verify(journal_rows())["status"], "pass")

    def test_each_fault_fails(self):
        launcher = words("sophia_shell_component", status="negotiated", slot=1, role="application_launcher",
                         connection_epoch=2, content_grant_epoch=2, revision=10, gpu_mode="denied")
        faults = {
            "private core": lambda r: r.__setitem__(0, (1, r[0][1].replace("c0de", "beef"))),
            "unexpected or restarted": lambda r: r.insert(3, (3, launcher)),
            "GPU permission": lambda r: r.__setitem__(2, (3, r[2][1].replace("direct", "denied"))),
            "launcher was used": lambda r: r.insert(4, (4, words("sophia_native_launcher", status="open_requested"))),
            "session locked": lambda r: r.insert(4, (4, words("sophia_live_session_lock", status="locked"))),
            "component stopped": lambda r: r.insert(4, (4, r[6][1])),
            "did not end by logout": lambda r: r.pop(5),
            "quiescent": lambda r: r.__setitem__(7, (8, r[7][1].replace("quiescent", "retained"))),
            "session cleanup": lambda r: r.pop(8),
        }
        for reason, fault in faults.items():
            with self.subTest(reason), self.assertRaisesRegex(InvalidEvidence, reason):
                rows = journal_rows()
                fault(rows)
                self.verify(rows)
        for keywords in ({"health": {"discarded": "1"}}, {"outcome": {"exit_status": "1"}}):
            with self.subTest(keywords), self.assertRaises(InvalidEvidence):
                self.verify(journal_rows(), **keywords)

    def test_session_must_have_used_the_private_profile_and_returned_the_terminal(self):
        with tempfile.TemporaryDirectory() as scratch, \
                mock.patch.object(run_captures, "verify", lambda *_: "verdict"), \
                mock.patch.object(run_captures.journal, "lines", lambda _: lines(
                    [(at * 1_000_000, text) for at, text in journal_rows()])):
            root, session = Path(scratch), Path(scratch) / "session"
            session.mkdir()
            for name in ("desktop.kdl", "core.kdl", "session/health", "session/outcome"):
                (root / name).write_text("")
            good = f"profile_root_sha256={run_captures.digest(root / 'desktop.kdl')}\n"
            returned = "sophia_session_lifecycle status=returned phase=handoff exit_status=0 emergency=false handoff=x\n"
            for manifest, lifecycle, reason in (
                    (good, returned, None), ("profile_root_sha256=0\n", returned, "private profile"),
                    (good, "", "not returned"), (good, returned.replace("=0 ", "=1 "), "not returned"),
                    (good, returned.replace("false", "true"), "not returned")):
                with self.subTest(manifest=manifest, lifecycle=lifecycle):
                    (session / "manifest").write_text(manifest)
                    (session / "lifecycle.log").write_text(lifecycle)
                    if reason is None:
                        self.assertEqual(run_captures.verify_session(session, root), "verdict")
                    else:
                        with self.assertRaisesRegex(InvalidEvidence, reason):
                            run_captures.verify_session(session, root)


class ReadyTests(unittest.TestCase):
    def test_ready_needs_exactly_the_expected_components(self):
        with tempfile.TemporaryDirectory() as scratch:
            session = Path(scratch)
            (session / "events.0.v1").touch()
            rows = [(at * 1_000_000, text) for at, text in journal_rows()]
            with mock.patch.object(run_session.journal, "lines", lambda *_, **__: lines(rows)):
                self.assertTrue(run_session.ready(session, 1, run_captures.ROLES))
                self.assertFalse(run_session.ready(session, 2, run_captures.ROLES))
                self.assertFalse(run_session.ready(session, 1))


class RunCapturesTests(unittest.TestCase):
    setUp_release = test_run_session.RunSessionTests.setUp
    seal = test_run_session.RunSessionTests.seal

    def setUp(self):
        self.setUp_release()
        (self.release / "share/sophia-niltempus-desktop/desktop.kdl").write_text(PROFILE)
        (self.release / "bin/sophia-niltempus-desktop-session").write_text(ENTRY.read_text())
        # The stand-in refuses to start unless it was given the private files, and records its settings.
        entry = self.release / "bin/sophia-hagia-session"
        entry.write_text(
            f'#!/bin/sh\nfor last; do :; done\nroot=${{last#--config=}}; root=${{root%/core.kdl}}\n'
            f'[ -f "$root/core.kdl" ] && [ "$SOPHIA_DESKTOP_PROFILE" = "$root/desktop.kdl" ] || exit 9\n'
            f'[ "$XDG_STATE_HOME" = "$root/state" ] && [ -d "$root/state" ] || exit 8\n'
            f'[ "$SOPHIA_HAGIA_BIN" = "{self.release}/target/release/hagia" ] || exit 7\n'
            f'[ "$SOPHIA_SESSION_STARTUP" = none ] && [ -f "$BASH_ENV" ] && [ -z "$SOPHIA_STRAY" ] || exit 6\n'
            f'while [ ! -e {self.done} ]; do sleep 0.05; done\n')
        entry.chmod(0o755)
        self.store = self.root / "store"
        program = self.store / "abc-niltempus-desktop-one/target/release/sophia"
        program.parent.mkdir(parents=True)
        program.write_bytes((self.release / "target/release/sophia").read_bytes())

    def drive(self, statuses, *, control=None):
        (self.root / "session").mkdir()
        (self.root / "session/manifest").write_text("owner_pid=1\n")
        evidence, started, probed = self.root / "evidence", [], []
        popen, statuses = subprocess.Popen, iter(statuses)

        def record(*args, **kwargs):
            started.append(popen(*args, **kwargs))
            return started[-1]

        def probe(arguments, kind):
            probed.append((kind, arguments))
            status = next(statuses)
            if isinstance(status, BaseException):
                raise status
            return status

        store = run_captures.store_program
        with mock.patch.multiple(run_session, check_release=lambda _: {"release_id": "one", "commit": "abc"},
                                 check_terminal=lambda: None, find_session=lambda *_: self.root / "session",
                                 ready=lambda _, outputs, roles: (outputs, set(roles)) == (2, {"bar"}),
                                 control_socket=control or (lambda *_: "/s")), \
                mock.patch.object(run_captures.empty_workspaces, "main", probe), \
                mock.patch.object(run_captures, "store_program", lambda release: store(release, self.store)), \
                mock.patch.object(run_captures, "verify_session", lambda *_: {"status": "pass"}), \
                mock.patch.object(run_session.subprocess, "Popen", record), \
                mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root), SOPHIA_STRAY="1"), \
                contextlib.redirect_stdout(io.StringIO()):
            old = os.umask(0o022)
            try:
                status = run_captures.main([str(self.release), str(evidence)])
            finally:
                os.umask(old)
        return status, json.loads((evidence / "verdict.json").read_text()), started[0], probed

    def test_both_probes_run_in_one_private_session(self):
        before = {p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()}
        status, verdict, child, probed = self.drive([False, False])
        self.assertEqual((status, verdict["status"], child.returncode), (0, "pass", 0))
        self.assertEqual([kind for kind, _ in probed], list(run_captures.PROBES.values()))
        for name, (_, arguments) in zip(run_captures.PROBES, probed):
            self.assertEqual(arguments[arguments.index("--evidence") + 1], str(self.root / "evidence" / name))
            self.assertEqual(arguments[-4:], ["--output", "0,0,2560", "--output", "2560,0,1920"])
            self.assertTrue(arguments[arguments.index("--store-sophia") + 1].startswith(str(self.store)))
        root = self.root / "evidence"
        self.assertEqual([oct(p.stat().st_mode & 0o777) for p in (root, root / "state", root / "core.kdl")],
                         ["0o700", "0o700", "0o600"])
        self.assertEqual({p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()}, before)

    def test_a_failed_probe_still_logs_out_and_fails(self):
        for statuses, ran in (([True, False], 2), ([False, True], 2), ([SystemExit(2)], 1)):
            with self.subTest(statuses):
                self.setUp()
                status, verdict, child, probed = self.drive(statuses)
                self.assertEqual((status, child.returncode, len(probed)), (1, 0, ran))
                self.assertEqual(verdict["reason"], "a capture probe failed")

    def test_an_unproved_socket_is_not_used_and_nothing_is_signalled(self):
        def refuse(*_):
            raise InvalidEvidence("no single socket")
        status, verdict, child, _ = self.drive([False, False], control=refuse)
        self.assertEqual((status, verdict["reason"]), (1, "the session did not end normally"))
        self.assertIsNone(child.poll())
        self.done.touch()  # Ours to end: the stand-in started by this test.
        self.assertEqual(child.wait(timeout=5), 0)

    def test_store_program_must_be_the_same_release(self):
        find = lambda: run_captures.store_program(self.release, self.store)
        self.assertTrue(find().is_file())
        find().write_text("another build")
        with self.assertRaisesRegex(InvalidEvidence, "store path"):
            find()
        with self.assertRaisesRegex(InvalidEvidence, "store path"):
            run_captures.store_program(self.release, self.root)


if __name__ == "__main__":
    unittest.main()
