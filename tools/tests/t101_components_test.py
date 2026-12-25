"""Simulate the session log, clients, replacements and restart without devices."""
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
COMMIT = 'sophia_live_wm schema=1 status=physical_action_committed action='
RESTART = ['sophia_live_wm schema=2 status=restart_requested reason=wm_restart_requested error=none',
           'sophia_live_wm schema=4 status=restarted adapter=sophia_wm_fs_v1 epoch=2 restarts=1 preserved_layout=true',
           'sophia_live_wm_configuration schema=2 status=committed catalog_generation=2']
START = 'sophia_native_launcher schema=1 status=process_started transaction=1'


def grant(slot, epoch):
    bar = slot == 0
    role = 'bar' if bar else 'application_launcher'
    policy = (f'13 gpu_mode=direct gpu_grant_epoch={epoch} device_major=226 device_minor=128'
              if bar else '10 gpu_mode=denied gpu_grant_epoch=0 device_major=0 device_minor=0')
    return (f'sophia_shell_component schema=1 status=negotiated slot={slot} role={role} '
            f'connection_epoch={epoch} content_grant_epoch={epoch} revision={policy}')


def show(output, epoch, backing=819200):
    return (f'sophia_live_shell_content schema=1 status=presented output={output} '
            'candidate_generation=1 presentation_epoch=3 staging_bytes=0 '
            f'resident_bytes={backing} retiring_bytes=0 backing_bytes={backing} '
            f'connection_epoch={epoch} content_grant_epoch={epoch}')


class PeerSelection(unittest.TestCase):
    def test_skip_protected_helper_but_require_verified_component(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for pid, name in [(1, 'sophia-factotum'), (2, 'lom')]:
                proc = root / str(pid)
                task = proc / 'task' / str(pid)
                task.mkdir(parents=True)
                (task / 'children').write_text('2' if pid == 1 else '')
                (proc / 'comm').write_text(name + '\n')
            exe = root / 'lom'
            exe.touch()
            (root / '2/exe').symlink_to(exe)
            original = Path.samefile

            def samefile(path, other):
                if path == root / '1/exe':
                    raise PermissionError
                return original(path, other)

            with patch.object(t, 'Path', side_effect=lambda path: root / Path(path).name), \
                    patch.object(Path, 'samefile', samefile), patch.object(t, 'identity', return_value=(0, 9)):
                self.assertEqual(t.peer(1, exe), (2, 9))
                # A worker listed by /proc exits before the children file opens.
                (root / '2/task/3').mkdir()
                self.assertEqual(t.peer(1, exe), (2, 9))
                (root / '2/exe').unlink()
                (root / '2/exe').touch()
                with self.assertRaisesRegex(RuntimeError, 'exactly one'):
                    t.peer(1, exe)
                (root / '1/comm').write_text('lom\n')
                with self.assertRaises(PermissionError):
                    t.peer(1, exe)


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
        self.epochs, self.events = [1, 2], []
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
            (('ret',), [START, FOCUS], 'catalog 52 ready'),
            (('ret',), [], 'catalog 52 received'),
        ]
        # One opening after the first bar replacement and one after each later one.
        for opening, epoch in enumerate((3, 5, 5, 7, 7), 4):
            self.changes += [self.opening(opening, epoch), (('esc',), [], ''),
                             (('ret',), [], 'catalog 52 received')]
        self.changes += [
            (('ctrl', 'alt', 'shift', 'r'), RESTART, ''),
            (('ret',), [], 'catalog 52 received'),
            (('super', 'left'), [COMMIT + '82', FOCUS], ''),
            (('ret',), [], 'after 51 received'),
            (('super', 'right'), [COMMIT + '81', FOCUS], ''),
            (('ret',), [], 'catalog 52 received'),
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
        slot = next(slot for slot, peer in enumerate(self.peers) if peer[0] == pid)
        old, self.epochs[slot] = self.epochs[slot], max(self.epochs) + 1
        fresh = self.epochs[slot]
        self.write(f'sophia_shell_component schema=1 status=process_failed slot={slot} '
                   f'connection_epoch={old} content_grant_epoch={old} cause=other',
                   f'sophia_shell_component schema=1 status=process_exited slot={slot} '
                   f'connection_epoch={old} exit=signal',
                   f'sophia_shell_component schema=1 status=process_retired slot={slot} '
                   f'connection_epoch={old} content_grant_epoch={old} endpoint_released=true',
                   grant(slot, fresh))
        self.peers[slot] = (pid + 1, 2)
        if slot == 0:
            self.write(show(1, fresh), show(2, fresh))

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

    def test_catalog_has_an_independent_recipe_across_reload(self):
        self.assertIn('application "catalog-terminal";', (self.root / 'core.kdl').read_text())
        def catalog(profile):
            return [line for line in (self.root / profile).read_text().splitlines()
                    if 'application "catalog-terminal"' in line]
        recipe = catalog('desktop.kdl')
        self.assertEqual(len(recipe), 1)
        self.assertIn('"catalog"', recipe[0])
        self.assertEqual(recipe, catalog('after.kdl'))

    def test_shortcut_receipt_cannot_substitute_for_catalog_launch(self):
        for label in ('before', 'after'):
            with self.subTest(label):
                self.setUp()
                i = next(i for i, change in enumerate(self.changes) if change[2] == 'catalog 52 ready')
                self.changes[i] = (('ret',), [START, FOCUS], label + ' 52 ready')
                with self.assertRaisesRegex(RuntimeError, 'wrong focused client'):
                    self.simulate()

    def test_workflow_and_evidence(self):
        self.write('sophia_live_session_lock schema=1 status=authenticator_ready')
        before = (self.root / 'desktop.kdl').read_text()
        self.assertEqual((self.root / 'desktop.kdl').stat().st_mode & 0o777, 0o600)
        result = self.simulate()
        self.assertEqual(result['openings'], [str(n) for n in range(1, 9)])
        self.assertEqual(len(result['terminal']), 14)
        self.assertEqual(self.peers, [(33, 2), (43, 2)])
        self.assertEqual((sorted(result['storage']), result['window_manager_epoch']), (list('12345678'), 2))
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
                t.check_records(actual.replace(old, bad, 1), t.INITIAL + t.REPLACED, result['signal_offsets'])
        with self.assertRaisesRegex(RuntimeError, 'stale pixels'):
            t.check_records(actual + show(1, 2), t.INITIAL + t.REPLACED, result['signal_offsets'])

    def test_failure_before_signal(self):
        result = self.simulate()
        with self.assertRaisesRegex(RuntimeError, 'unexpected component failure'):
            t.check_records(self.log.read_text(), t.INITIAL + t.REPLACED,
                            [result['signal_offsets'][0] + 1, *result['signal_offsets'][1:]])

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

    def test_storage_growth_or_missing_record(self):
        raw = ''.join(show(1, epoch) + '\n' for epoch in range(1, 9))
        t.check_storage(raw + show(1, 1))
        for bad in (show(2, 8, 819201), show(2, 3, 1228800),
                    show(2, 8).replace('retiring_bytes=0', 'retiring_bytes=4')):
            with self.subTest(bad), self.assertRaisesRegex(RuntimeError, 'storage grew'):
                t.check_storage(raw + bad)
        with self.assertRaisesRegex(RuntimeError, 'missing storage'):
            t.check_storage(raw.replace('connection_epoch=7', 'connection_epoch=6'))

    def test_replacement_that_grows_fails_the_run(self):
        opening = next(row for row in reversed(self.changes) if row[0] == ('super', 'v'))
        opening[1][-1] = show(1, 7, 1228800)
        with self.assertRaisesRegex(RuntimeError, 'storage grew in connection 7'):
            self.simulate()

    def test_survivor_replaced_with_its_neighbour(self):
        replace = self.replace

        def both(pid, sig):
            replace(pid, sig)
            self.peers = [(peer[0] + 1, 3) for peer in self.peers]
        self.replace = both
        with self.assertRaisesRegex(RuntimeError, 'wrong replacement'):
            self.simulate()

    def test_window_manager_restart(self):
        at = next(i for i, row in enumerate(self.changes) if row[0] == ('ctrl', 'alt', 'shift', 'r'))
        degraded = 'sophia_live_wm schema=4 status=degraded adapter=x reason=restart_failed'
        for lines, error in ((RESTART[1:], 'restart_requested'), (RESTART[:1], 'status=restarted'),
                             (RESTART[:2], 'configuration'), (RESTART + RESTART[1:2], 'did not settle'),
                             (RESTART + [degraded], 'did not settle')):
            with self.subTest(error):
                self.setUp()
                self.changes[at] = (self.changes[at][0], lines, '')
                with (patch.object(t.time, 'monotonic', side_effect=iter(range(10**6)).__next__),
                      self.assertRaisesRegex((RuntimeError, TimeoutError), error)):
                    self.simulate()
        self.setUp()
        self.changes[at + 1] = (('ret',), [], 'after 51 received')
        with self.assertRaisesRegex(RuntimeError, 'wrong focused'):
            self.simulate()

    def test_console_output_is_bounded(self):
        with (patch.object(t, 'CONSOLE_LIMIT', self.log.stat().st_size - 1),
              self.assertRaisesRegex(RuntimeError, 'too much session console')):
            self.simulate()
        self.assertFalse(self.events)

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
