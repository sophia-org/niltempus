"""Simulate the session log, clients and two replacements without devices."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS / 'probes'))
import t101_components as t

FOCUS = 'sophia_live_wm schema=1 status=focus_committed transaction=1 target=surface'
RELOAD = 'sophia_live_desktop_profile schema=2 status=reload_applied generation=2 launch_generation=2'
START = 'sophia_native_launcher schema=1 status=process_started transaction=1'


def grant(slot, epoch):
    bar = slot == 0
    role = 'bar' if bar else 'application_launcher'
    policy = (f'13 gpu_mode=direct gpu_grant_epoch={epoch} device_major=226 device_minor=128'
              if bar else '10 gpu_mode=denied gpu_grant_epoch=0 device_major=0 device_minor=0')
    return (f'sophia_shell_component schema=1 status=negotiated slot={slot} role={role} '
            f'connection_epoch={epoch} content_grant_epoch={epoch} revision={policy}')


def show(output, epoch):
    return (f'sophia_live_shell_content schema=1 status=presented output={output} '
            'candidate_generation=1 presentation_epoch=3 staging_bytes=0 '
            f'connection_epoch={epoch} content_grant_epoch={epoch}')


class TestComponents(unittest.TestCase):
    vt = 'tty4'

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.release = Path(temp.name)
        profile = self.release / 'share/sophia-niltempus-desktop/desktop.kdl'
        profile.parent.mkdir(parents=True)
        profile.write_text((TOOLS.parent / 'profiles/desktop.kdl').read_text())
        self.root = self.release / 'session'
        self.log = self.release / 'stdout'
        self.peers = [(30, 1), (40, 1)]
        self.events = []
        t.prepare(self.root, self.release)
        self.write(grant(0, 1), grant(1, 2), show(1, 1), show(2, 1),
                   'sophia_shell_component_catalog schema=1 status=built generation=1 entries=1')
        self.changes = [
            (('super', 'ret'), [FOCUS], 'before 50 ready'),
            (('ctrl', 'alt', 'r'), [RELOAD], ''),
            (('super', 'ret'), [FOCUS, show(1, 1), show(2, 1)], 'after 51 ready'),
            self.opening(1, 2),
            (('esc',), [], ''),
            (('ret',), [], 'after 51 received'),
            self.opening(2, 2),
            (('ret',), [], 'after 51 received'),
            self.opening(3, 3),
            (('ret',), [START, FOCUS], 'after 52 ready'),
            (('ret',), [], 'after 52 received'),
            self.opening(4, 3),
            (('esc',), [], ''),
            (('ret',), [], 'after 52 received'),
        ]

    def opening(self, opening, epoch):
        return (('super', 'v'), [
            'sophia_native_launcher schema=1 status=open_requested output=1 opening=0',
            f'sophia_native_launcher schema=1 status=open_sent output=1 opening={opening}',
            f'sophia_native_launcher schema=1 status=open_presented output=1 opening={opening}',
            show(1, epoch)], '')

    def write(self, *lines):
        with self.log.open('a') as out:
            for line in lines:
                print(line, file=out)

    def chord(self, *keys):
        self.events.append(keys)
        expected, lines, marker = self.changes.pop(0)
        self.assertEqual(keys, expected)
        self.write(*lines)
        if marker:
            with (self.root / 'markers').open('a') as out:
                print(marker, file=out)

    def check(self):
        pass

    def replace(self, pid, _sig):
        slot, old, fresh = {40: (1, 2, 3), 30: (0, 1, 4)}[pid]
        self.write(f'sophia_shell_component schema=1 status=process_failed slot={slot} '
                   f'connection_epoch={old} content_grant_epoch={old} cause=other',
                   f'sophia_shell_component schema=1 status=process_exited slot={slot} '
                   f'connection_epoch={old} exit=signal',
                   f'sophia_shell_component schema=1 status=process_retired slot={slot} '
                   f'connection_epoch={old} content_grant_epoch={old} endpoint_released=true',
                   grant(slot, fresh))
        self.peers[slot] = (pid + 1, 2)
        if slot == 0:
            self.write(show(1, 4), show(2, 4))

    def simulate(self):
        with (patch.object(t, 'CURRENT', self.release),
              patch.object(t.os, 'getuid', return_value=self.root.stat().st_uid),
              patch.object(t, 'check_session'),
              patch.object(t, 'identity', return_value=(1028, 20)),
              patch.object(t, 'checked_peers', side_effect=lambda *_: tuple(self.peers)),
              patch.object(t.signal, 'pidfd_send_signal', self.replace),
              patch.object(t.os, 'pidfd_open', lambda pid: pid),
              patch.object(t.os, 'close'),
              patch.object(t.time, 'sleep')):
            return t.drive(self.root, self.log, 1, self)

    def test_workflow_and_evidence(self):
        self.write('sophia_live_session_lock schema=1 status=authenticator_ready')
        before = (self.root / 'desktop.kdl').read_text()
        self.assertEqual((self.root / 'desktop.kdl').stat().st_mode & 0o777, 0o600)
        result = self.simulate()
        self.assertEqual(result['openings'], ['1', '2', '3', '4'])
        self.assertEqual(len(result['terminal']), 7)
        self.assertFalse(self.changes)
        self.assertEqual(before.replace('"before"', '"after"'), (self.root / 'desktop.kdl').read_text())
        actual = self.log.read_text()
        for old, bad in [('process_failed slot=1', 'process_failed slot=0'),
                         ('gpu_grant_epoch=1', 'gpu_grant_epoch=9'),
                         ('endpoint_released=true', 'endpoint_released=false'),
                         ('gpu_mode=direct', 'gpu_mode=denied'),
                         ('revision=10', 'revision=13'),
                         ('content_grant_epoch=3', 'content_grant_epoch=2'),
                         ('device_minor=128', 'device_minor=127')]:
            with self.subTest(mutation=old), self.assertRaises(RuntimeError):
                t.check_records(actual.replace(old, bad, 1), t.INITIAL + [t.NEXT_MENU, t.NEXT_BAR], result['signal_offsets'])
        with self.assertRaisesRegex(RuntimeError, 'stale pixels'):
            t.check_records(actual + show(1, 2), t.INITIAL + [t.NEXT_MENU, t.NEXT_BAR], result['signal_offsets'])

    def test_failure_before_signal(self):
        result = self.simulate()
        with self.assertRaisesRegex(RuntimeError, 'unexpected component failure'):
            t.check_records(self.log.read_text(), t.INITIAL + [t.NEXT_MENU, t.NEXT_BAR],
                            [result['signal_offsets'][0] + 1, result['signal_offsets'][1]])

    def test_detached_child_requires_exact_tty4_wrapper_and_profile(self):
        bins = self.release / 'target/release'
        bins.mkdir(parents=True)
        executable = bins / 'sophia'
        executable.touch()
        proc = self.release / 'proc/15'
        parent = proc.parent / '12'
        parent.mkdir(parents=True)
        (proc / 'fd').mkdir(parents=True)
        (proc / 'exe').symlink_to(executable)
        (proc / 'fd/1').symlink_to(self.log)
        (proc / 'stat').write_text('15 (sophia) S 12 15 15 0 ' + '0 ' * 14 + '123')
        (parent / 'stat').write_text('12 (bash) S 1 12 12 1028 ' + '0 ' * 14 + '120')
        (parent / 'cmdline').write_bytes(f'bash\0{self.release}/tools/run_sophia_session.sh\0'.encode())
        (proc / 'cmdline').write_bytes(
            f'sophia\0session\0run\0--native-scanout\0--session-mode=normal\0'
            f'--desktop-profile={self.root}/desktop.kdl\0--config={self.root}/core.kdl\0'.encode())

        def redirect(path):
            absolute = Path(path)
            return self.release / absolute.relative_to('/') if path.startswith('/proc/') else absolute

        with patch.object(t, 'Path', redirect):
            t.check_session(15, 123, self.root, executable, self.log)
            with self.assertRaisesRegex(RuntimeError, 'profile'):
                t.check_session(15, 123, self.root / 'other', executable, self.log)
            with self.assertRaisesRegex(RuntimeError, 'session'):
                t.check_session(15, 122, self.root, executable, self.log)
            (parent / 'stat').write_text((parent / 'stat').read_text().replace('1028', '1029'))
            with self.assertRaisesRegex(RuntimeError, 'VT'):
                t.check_session(15, 123, self.root, executable, self.log)

    def test_wrong_focused_client(self):
        self.changes[-1] = (('ret',), [], 'after 51 received')
        with self.assertRaisesRegex(RuntimeError, 'wrong focused'):
            self.simulate()

    def test_cancelled_launcher_activated(self):
        self.changes[4][1].append(START)
        with self.assertRaisesRegex(RuntimeError, 'cancelled'):
            self.simulate()

    def test_refuse_unsafe_directory_or_lock_before_input(self):
        self.root.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, 'private'):
            self.simulate()
        self.root.chmod(0o700)
        self.write('sophia_live_session_lock schema=1 status=locking')
        with self.assertRaisesRegex(RuntimeError, 'lock'):
            self.simulate()
        self.assertFalse(self.events)


if __name__ == '__main__':
    unittest.main()
