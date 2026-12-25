"""Simulate focus, workspaces and the overview without devices or a session."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOLS / 'probes'), str(TOOLS / 'tests')]
import desktop_navigation as n
import t101_components as t
from t101_components_test import FOCUS, grant, show

ACTIONS = {('super', 'left'): 82, ('super', 'right'): 81, ('super', 'down'): 83,
           ('ctrl', 'alt', 'esc'): 75, ('super', '1'): 11, ('super', '2'): 12, ('super', 'o'): 177,
           ('super', 'ctrl', 'alt', 'right'): 33, ('super', 'ctrl', 'alt', 'left'): 34}
MODAL = {('left',): 180, ('right',): 181, ('ret',): 179, ('esc',): 178}


class Navigation(unittest.TestCase):
    """The fake desktop has terminals 50 and 51 on output 1 and 52 on output 2."""
    vt = 'tty4'

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.release = Path(temp.name)
        profile = self.release / 'share/sophia-niltempus-desktop/desktop.kdl'
        profile.parent.mkdir(parents=True)
        profile.write_text((TOOLS.parent / 'profiles/desktop.kdl').read_text())
        self.root, self.log = self.release / 'session', self.release / 'stdout'
        t.prepare(self.root, self.release)
        self.write(grant(0, 1), grant(1, 2), show(1, 1), show(2, 1))
        self.opened, self.focus, self.selection, self.overview = 0, None, None, False
        self.output, self.peers = 1, [(30, 1), (40, 1)]

    def write(self, *lines):
        with self.log.open('a') as out:
            for line in lines:
                print(line, file=out)

    def mark(self, status):
        with (self.root / 'markers').open('a') as out:
            print('before', self.focus, status, file=out)

    def check(self):
        pass

    def select(self, target):
        if target != self.focus:
            self.focus = target
            self.write(FOCUS)

    def clear(self):
        self.focus = None
        self.write(f'sophia_live_session_focus schema=1 status=cleared reason=active_output_empty '
                   f'output={self.output} surface=0 generation=0 transaction=2')

    def commit(self, action):
        self.write(f'sophia_live_wm schema=1 status=physical_action_committed action={action}')

    def chord(self, *keys):
        if self.overview and keys in MODAL:
            self.modal(MODAL[keys])
        elif keys == ('super', 'ret'):
            self.select(50 + self.opened)
            self.opened += 1
            self.mark('ready')
        elif keys == ('ret',):
            if self.focus:
                self.mark('received')
        else:
            self.ordinary(ACTIONS[keys])

    def modal(self, action):
        self.commit(action)
        if action in (180, 181):
            self.selection = {180: 50, 181: 51}[action]
            return
        self.overview = False
        if action == 179:
            self.select(self.selection)

    def ordinary(self, action):
        self.commit(action)
        if action == 177:
            self.overview, self.selection = True, self.focus
        elif action in (81, 82):
            self.select({81: 51, 82: 50}[action])
        elif action == 75:
            self.select(101 - self.focus)
        elif action == 12:
            self.clear()
        elif action == 11:
            self.select(50)
        elif action in (33, 34):
            self.output = {33: 2, 34: 1}[action]
            target = {33: 52 if self.opened > 2 else None, 34: 51}[action]
            self.select(target) if target else self.clear()

    def simulate(self):
        with (patch.object(t, 'CURRENT', self.release),
              patch.object(t.os, 'getuid', return_value=self.root.stat().st_uid),
              patch.object(t, 'check_session'),
              patch.object(t, 'identity', return_value=(1028, 20)),
              patch.object(t, 'checked_peers', side_effect=lambda *_: tuple(self.peers)),
              patch.object(t.time, 'monotonic', side_effect=iter(range(10**6)).__next__),
              patch.object(t.time, 'sleep')):
            return n.drive(self.root, self.log, 1, self)

    def refuse(self, message, error=RuntimeError):
        with self.assertRaisesRegex(error, message):
            self.simulate()

    def test_every_step(self):
        result = self.simulate()
        self.assertEqual(len(result['steps']), 16)
        self.assertEqual([row[2] for row in result['terminal'] if row[1] == 'received'],
                         [str(pid) for pid in (50, 50, 51, 50, 51, 50, 51, 51, 52, 51, 51, 51, 50, 51)])

    def test_workspace_return_must_focus_the_first_eligible_window(self):
        ordinary = self.ordinary
        self.ordinary = lambda action: (self.commit(11), self.select(51)) if action == 11 else ordinary(action)
        self.refuse('wrong focused client')

    def test_cancel_must_not_move_focus(self):
        modal = self.modal
        self.modal = lambda action: (modal(action), action == 178 and self.select(self.selection))
        self.refuse('wrong focused client')

    def test_confirming_the_same_window_must_not_commit_focus(self):
        modal = self.modal
        self.modal = lambda action: (modal(action), action == 179 and self.write(FOCUS))
        self.refuse('overview unchanged: wrong focus commit')

    def test_receipt_without_a_commit(self):
        commit = self.commit
        self.commit = lambda action: action != 82 and commit(action)
        self.refuse('action=82', TimeoutError)

    def test_commit_without_a_focus_record(self):
        self.select = lambda target: setattr(self, 'focus', target)
        self.refuse('focus_committed', TimeoutError)

    def test_commit_without_moving(self):
        ordinary = self.ordinary
        self.ordinary = lambda action: (self.commit(82), self.write(FOCUS)) if action == 82 else ordinary(action)
        self.refuse('wrong focused client')

    def test_overview_key_reached_a_terminal(self):
        modal = self.modal
        self.modal = lambda action: (action == 179 and self.mark('received'), modal(action))
        self.refuse('unexpected terminal input')

    def test_hidden_terminal_received_input(self):
        clear = self.clear
        self.clear = lambda: (clear(), setattr(self, 'focus', 51))
        self.refuse('hidden terminal')

    def test_extra_action(self):
        commit = self.commit
        self.commit = lambda action: (commit(action), action == 83 and commit(83))
        self.refuse('no window below: unexpected actions')

    def test_empty_output_must_differ(self):
        self.clear = lambda: self.write('sophia_live_session_focus schema=1 status=cleared '
                                        'reason=active_output_empty output=1') or setattr(self, 'focus', None)
        self.refuse('output did not change')

    def test_restart_refusal_or_replacement(self):
        for bad in ('sophia_live_wm schema=4 status=restarted adapter=9p epoch=2 restarts=1',
                    'sophia_live_wm schema=2 status=request_rejected source=action reason=capacity action=81'):
            with self.subTest(bad):
                self.setUp()
                self.write(bad)
                self.refuse('refused or the window manager restarted')
        self.setUp()
        commit = self.commit
        self.commit = lambda action: (commit(action), self.peers.__setitem__(0, (31, 2)))
        self.refuse('component was replaced')


if __name__ == '__main__':
    unittest.main()
