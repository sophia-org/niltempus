"""Use only a private test socket, without connecting or sending commands."""
import os
import subprocess
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'probes'))
import run_component_reference as r


class ComponentReference(unittest.TestCase):
    def test_listener_must_belong_to_the_expected_process(self):
        with tempfile.TemporaryDirectory() as d, socket.socket(socket.AF_UNIX) as listener:
            endpoint = d + '/admin.9p'
            line = 'sophia_control schema=1 status=enabled access=host-admin transport=9p2000.L socket=' + endpoint
            log = Path(d) / 'log'
            log.write_text(line + '\n')
            with self.assertRaises(RuntimeError):
                r.admin_socket(os.getpid(), log)
            listener.bind(endpoint)
            listener.listen(1)
            self.assertEqual(r.admin_socket(os.getpid(), log), endpoint)
            log.write_text(line + '\n' + line)
            with self.assertRaises(ValueError):
                r.admin_socket(os.getpid(), log)

    def test_logout_needs_a_single_matching_completion_even_if_the_reply_is_lost(self):
        complete = 'sophia_live_session_quiescence schema=3 status=complete reason=logout_complete elapsed_msec=81\n'
        def reply(code, outcome):
            body = '{"outcome":"' + outcome + '"}'
            return subprocess.CompletedProcess([], code, '' if code == 2 else body, body if code == 2 else '')

        for code, outcome in ((0, 'completed'), (2, 'unknown')):
            self.assertEqual(r.check_logout(reply(code, outcome), complete), outcome)
            for bad in ('', complete * 2, complete.replace('logout_complete', 'timeout')):
                with self.assertRaisesRegex(ValueError, 'unconfirmed logout'):
                    r.check_logout(reply(code, outcome), bad)
        for code, outcome in ((1, 'refused'), (2, 'not-invoked'), (2, 'completed'), (0, 'unknown')):
            with self.assertRaisesRegex(ValueError, 'logout refused'):
                r.check_logout(reply(code, outcome), complete)

    def test_no_device_before_seat_check(self):
        with patch.object(r.os, 'ttyname', return_value='/dev/tty7'), patch.object(r, 'Desktop') as device:
            with self.assertRaises(ValueError):
                r.run(Path('unused'), Path('unused'), r.components.drive)
            device.assert_not_called()

    def test_wrong_release_refused_before_verification(self):
        with patch.object(r.subprocess, 'run') as invoke, self.assertRaises(ValueError):
            r.verify_installed(Path('/tmp/old'), dict(release='old'))
        invoke.assert_not_called()

    def test_explicit_limits_and_profile(self):
        args = r.session_args(Path('/private'), Path('/bin'))
        self.assertIn('--desktop-profile=/private/desktop.kdl', args)
        self.assertIn('--config=/private/core.kdl', args)
        self.assertIn('--max-runtime-ms=150000', args)
        self.assertIn('--input-seat=seat0', args)


if __name__ == '__main__':
    unittest.main()
