"""Root VT entry: a real PAM login session on tty4 around one user command.

openvt runs this. The unprivileged child gets its own process group and is
bounded by NATIVE_VT4_BOUND; on expiry that group ends, then any other tty4
occupant, before PAM cleanup. vt-session-result.json is written last, after
PAM close, credential deletion, pam_end and tty restoration, so the launcher
can prove cleanup instead of trusting openvt's exit status.
"""
import ctypes as C
import json
import os
from pathlib import Path
import pwd
import signal
import stat
import subprocess
import time

UID = 1000


def session(base, receipt):
    assert os.geteuid() == 0 and os.ttyname(0) == '/dev/tty4'
    # Like agetty, enter PAM outside the caller's elogind session. setsid alone
    # does not leave the SSH session's cgroup. Move only this dedicated process.
    Path('/sys/fs/cgroup/cgroup.procs').write_text(str(os.getpid()))
    if Path('/proc/self/cgroup').read_text().strip() != '0::/':
        raise RuntimeError('VT entry did not leave the SSH session cgroup')
    for key in tuple(os.environ):
        if key.startswith('XDG_SESSION_') or key in ('XDG_SEAT', 'XDG_VTNR'):
            del os.environ[key]
    account = pwd.getpwnam('niltempus')
    assert account.pw_uid == UID
    tty = os.stat('/dev/tty4')
    pam = C.CDLL('libpam.so.0')
    libc = C.CDLL(None)
    libc.calloc.argtypes = [C.c_size_t, C.c_size_t]
    libc.calloc.restype = C.c_void_p
    libc.free.argtypes = [C.c_void_p]
    class Message(C.Structure):
        _fields_ = [('style', C.c_int), ('text', C.c_char_p)]
    class Response(C.Structure):
        _fields_ = [('text', C.c_void_p), ('code', C.c_int)]
    callback_type = C.CFUNCTYPE(C.c_int, C.c_int, C.c_void_p, C.c_void_p, C.c_void_p)

    @callback_type
    def conversation(count, messages, responses, _data):
        # Root has already authorized this one-shot login through sudo.
        # Refuse any module which unexpectedly asks for a credential.
        rows = C.cast(messages, C.POINTER(C.POINTER(Message)))
        if count <= 0 or any(rows[i].contents.style not in (3, 4) for i in range(count)):
            return 19  # PAM_CONV_ERR
        memory = libc.calloc(count, C.sizeof(Response))
        if not memory:
            return 5  # PAM_BUF_ERR
        C.cast(responses, C.POINTER(C.c_void_p))[0] = memory
        return 0

    class Conversation(C.Structure):
        _fields_ = [('conv', callback_type), ('appdata_ptr', C.c_void_p)]

    handle = C.c_void_p()
    conv = Conversation(conversation, None)
    pam.pam_start.argtypes = [C.c_char_p, C.c_char_p, C.POINTER(Conversation), C.POINTER(C.c_void_p)]
    pam.pam_set_item.argtypes = [C.c_void_p, C.c_int, C.c_void_p]
    for name in ('pam_acct_mgmt', 'pam_setcred', 'pam_open_session', 'pam_close_session', 'pam_end'):
        getattr(pam, name).argtypes = [C.c_void_p, C.c_int]
    pam.pam_getenvlist.argtypes = [C.c_void_p]
    pam.pam_getenvlist.restype = C.POINTER(C.c_void_p)
    pam.pam_strerror.argtypes = [C.c_void_p, C.c_int]
    pam.pam_strerror.restype = C.c_char_p

    def check(code):
        if code:
            raise RuntimeError('PAM login: ' + pam.pam_strerror(handle, code).decode())

    check(pam.pam_start(b'login', b'niltempus', C.byref(conv), C.byref(handle)))
    receipt['stage'] = 'pam_started'
    opened = credentials = False
    try:
        check(pam.pam_set_item(handle, 3, C.c_char_p(b'/dev/tty4')))  # PAM_TTY
        check(pam.pam_acct_mgmt(handle, 0))
        check(pam.pam_setcred(handle, 2))  # PAM_ESTABLISH_CRED
        credentials = True
        check(pam.pam_open_session(handle, 0))
        opened = True
        receipt['stage'] = 'session_open'
        environment = {}
        entries = pam.pam_getenvlist(handle)
        if entries:
            index = 0
            while entries[index]:
                item = C.string_at(entries[index]).decode()
                key, value = item.split('=', 1)
                environment[key] = value
                libc.free(entries[index])
                index += 1
            libc.free(entries)
        session_id = environment.get('XDG_SESSION_ID')
        if not session_id:
            raise RuntimeError('PAM did not supply an elogind session')
        receipt['session_id'] = session_id
        facts = subprocess.check_output(
            ['loginctl', 'show-session', session_id, '-p', 'Seat', '-p', 'VTNr', '-p', 'Name', '-p', 'Active'], text=True)
        if not {'Seat=seat0', 'VTNr=4', 'Name=niltempus', 'Active=yes'}.issubset(facts.splitlines()):
            raise RuntimeError('PAM session is not niltempus on seat0/VT4: ' + facts)
        print('Verified PAM session: ' + repr(facts), flush=True)
        os.chown('/dev/tty4', account.pw_uid, account.pw_gid)
        os.chmod('/dev/tty4', 0o600)
        environment.update(XDG_RUNTIME_DIR='/run/user/1000')
        command = ['/usr/bin/setpriv', '--reuid=1000', '--regid=' + str(account.pw_gid),
                   '--init-groups', '--reset-env', '/usr/bin/env']
        command.extend(key + '=' + value for key, value in environment.items())
        command.extend(['/usr/bin/python3', '-I', '-B', str(base / 'user.py')])
        bound = int(os.environ['NATIVE_VT4_BOUND'])
        # Same VT session (no setsid: the child keeps tty4 as its controlling
        # terminal), but its own process group so the bound can end everything
        # it spawned. That group is made the foreground group so the native
        # runner may use the terminal; this helper takes it back afterwards.
        signal.signal(signal.SIGTTOU, signal.SIG_IGN)
        child = subprocess.Popen(command, process_group=0)
        try:
            os.tcsetpgrp(0, child.pid)
            try:
                status = child.wait(timeout=bound)
                receipt['timed_out'] = False
            except subprocess.TimeoutExpired:
                receipt['timed_out'] = True
                status = end_group(child)
        finally:
            os.tcsetpgrp(0, os.getpgrp())
        receipt['residual_pids'] = clear_occupants(exclude={os.getpid(), os.getppid()})
        receipt['child_status'] = status
        return status
    finally:
        cleanup = dict(close=None, credentials=None, pam_end=None, tty_restored=False)
        try:
            cleanup['close'] = pam.pam_close_session(handle, 0) if opened else 0
            cleanup['credentials'] = pam.pam_setcred(handle, 4) if credentials else 0  # PAM_DELETE_CRED
            if cleanup['close'] or cleanup['credentials']:
                raise RuntimeError('PAM cleanup failed: ' + json.dumps(cleanup))
        finally:
            try:
                cleanup['pam_end'] = pam.pam_end(handle, 0)  # recorded, checked by the launcher
            finally:
                os.chown('/dev/tty4', tty.st_uid, tty.st_gid)
                os.chmod('/dev/tty4', stat.S_IMODE(tty.st_mode))
                cleanup['tty_restored'] = True
                receipt['cleanup'] = cleanup
                if cleanup['close'] == 0 and cleanup['credentials'] == 0 and cleanup['pam_end'] == 0:
                    receipt['stage'] = 'pam_cleanup_done'
                elif cleanup['pam_end']:
                    raise RuntimeError('PAM cleanup failed: ' + json.dumps(cleanup))


def end_group(child):
    """Terminates the bounded child's whole process group, then kills it."""
    for sig, grace in [(signal.SIGTERM, 15), (signal.SIGKILL, 5)]:
        try:
            os.killpg(child.pid, sig)
        except ProcessLookupError:
            break
        try:
            child.wait(timeout=grace)
            break
        except subprocess.TimeoutExpired:
            continue
    return child.poll() if child.poll() is not None else -9


def tty4_pids(exclude):
    """Pids whose controlling terminal is tty4, except `exclude`. ps exits 1
    with nothing on either stream when no process matches; any other failure
    raises so an empty list is never claimed on a failed query."""
    query = subprocess.Popen(['ps', '-t', 'tty4', '-o', 'pid='],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    stdout, stderr = query.communicate()
    exclude = set(exclude) | {query.pid}
    if query.returncode not in (0, 1) or stderr.strip() \
            or (query.returncode == 1 and stdout.strip()):
        raise RuntimeError('tty4 occupant query failed (exit %d): %s' % (query.returncode, stderr))
    return [int(p) for p in stdout.split() if p.isdigit() and int(p) not in exclude]


def clear_occupants(exclude):
    """Kills whatever still holds tty4 besides this entry; returns leftovers.
    Processes that detached from tty4 are outside this view; the launcher's
    elogind session check covers them before getty is restored."""
    for sig, grace in [(signal.SIGTERM, 10), (signal.SIGKILL, 5)]:
        pids = tty4_pids(exclude)
        if not pids:
            return []
        for pid in pids:
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass
        end = time.monotonic() + grace
        while time.monotonic() < end and tty4_pids(exclude):
            time.sleep(0.2)
    return tty4_pids(exclude)


def terminated(signum, _frame):
    # The launcher may SIGTERM a lingering entry; run the PAM/tty cleanup
    # below instead of dying without a receipt.
    raise SystemExit(128 + signum)


def main():
    signal.signal(signal.SIGTERM, terminated)
    base = Path(__file__).resolve().parent
    receipt = dict(helper='vt_session.py', pid=os.getpid(), stage='entered', timed_out=None,
                   residual_pids=None)
    try:
        return session(base, receipt)
    except BaseException as error:
        receipt['error'] = repr(error)
        raise
    finally:
        # Written last, after every cleanup step above has run or failed.
        with (base / 'vt-session-result.json').open('x') as out:
            json.dump(receipt, out, indent=2)
            out.write('\n')
            os.fchown(out.fileno(), UID, pwd.getpwnam('niltempus').pw_gid)


if __name__ == '__main__':
    raise SystemExit(main())
