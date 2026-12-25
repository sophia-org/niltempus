"""Root side of one bounded native run on tty4. See README.md.

Parks the idle tty4 login prompt, enters a PAM session there, runs the
prepared command as the user, proves the terminal is free and puts the login
prompt back. It refuses to start beside an active or graphical user login.
"""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import vt4


def verify(run=subprocess.run):
    prepared = json.loads((BASE / 'run.json').read_text())
    if not 30 <= prepared['bound'] <= 3600:
        raise RuntimeError('The time bound must be 30 to 3600 seconds')
    for path, expected in prepared['pins'].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
            raise RuntimeError('Pinned input changed: ' + path)
    if (BASE / 'vt-session-result.json').exists() or (BASE / 'user.log').exists():
        raise RuntimeError('This run has already been attempted; its evidence is retained')
    occupants = vt4.tty4_occupants(run)
    if not occupants or any(comm != 'agetty' for _, comm in occupants) or vt4.vt4_sessions(run):
        raise RuntimeError('tty4 is not an idle login prompt; refusing to take it')
    for row in vt4.loginctl(run, 'list-sessions', '--no-legend').splitlines():
        facts = vt4.loginctl(run, 'show-session', row.split()[0], '-p', 'Name', '-p', 'Seat',
                             '-p', 'VTNr', '-p', 'Type', '-p', 'Active').splitlines()
        # An inactive text login, such as herdr on tty1, may stay.
        if ('Name=' + vt4.USER in facts and 'Seat=seat0' in facts
                and not ('Type=tty' in facts and 'Active=no' in facts)):
            raise RuntimeError('A local user login is active or graphical; refusing to take the screens')
    if os.geteuid() == 0:
        status = subprocess.check_output(['sv', 'status', '/var/service/agetty-tty4'], text=True)
        if not status.startswith('run:'):
            raise RuntimeError('The tty4 login service is not running; its restoration state is unknown')
    return prepared


def main():
    bound = verify()['bound']
    if sys.argv[1:] == ['--check-only']:
        print('Pinned inputs and idle tty4 verified; no session launched')
        return 0
    if sys.argv[1:] or os.geteuid() != 0 or os.environ.get('SUDO_UID') != '1000':
        raise SystemExit('Run with sudo from a normal login')
    os.umask(0o077)
    service = '/var/service/agetty-tty4'
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: None)
    waiter = None
    try:
        subprocess.run(['sv', '-w', '5', 'down', service], check=True)
        print(f'Entering the tty4 session; bound {bound}s', flush=True)
        waiter = subprocess.Popen(['/usr/bin/openvt', '-c', '4', '-f', '-s', '-w', '--',
                                  '/usr/bin/env', f'NATIVE_VT4_BOUND={bound}', '/usr/bin/python3', '-I', '-B',
                                  str(BASE / 'vt_session.py')], stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + bound + 60
        offset = 0
        while waiter.poll() is None:
            log = BASE / 'user.log'
            if log.exists():
                output = log.read_text(errors='replace')
                print(output[offset:], end='', flush=True)
                offset = len(output)
            if time.monotonic() >= deadline:
                raise TimeoutError('VT waiter exceeded outer cleanup bound')
            time.sleep(1)
        _, stderr = waiter.communicate()
        log = BASE / 'user.log'
        if log.exists():
            print(log.read_text(errors='replace')[offset:], end='', flush=True)
        if stderr.strip() and stderr.strip() != vt4.DEALLOCATION_WARNING:
            raise RuntimeError('openvt diagnostics: '+stderr)
        receipt = json.loads((BASE / 'vt-session-result.json').read_text())
        user = json.loads((BASE / 'user-result.json').read_text())
        print('VT receipt: '+json.dumps(receipt), flush=True)
        good = (receipt.get('stage') == 'pam_cleanup_done' and not receipt.get('timed_out')
                and not receipt.get('residual_pids') and receipt.get('child_status') == 0
                and user['exit_status'] == 0
                and all(receipt.get('cleanup', {}).get(k) == 0 for k in ('close', 'credentials', 'pam_end'))
                and receipt.get('cleanup', {}).get('tty_restored') is True)
        return 0 if good else 1
    finally:
        cleared = vt4.clear_tty4()
        if waiter is not None and waiter.poll() is None:
            waiter.terminate()
            waiter.wait(timeout=5)
        try:
            subprocess.run(['sv', '-w', '5', 'up', service], check=True)
        finally:
            (BASE / 'outer-cleanup.json').write_text(json.dumps(cleared) + '\n')
            os.chown(BASE / 'outer-cleanup.json', 1000, 1000)
        print('tty4 cleanup: '+json.dumps(cleared), flush=True)
        print('tty4 login prompt restored', flush=True)

if __name__ == '__main__':
    raise SystemExit(main())
