#!/usr/bin/env python3
"""Drive an isolated tty4 test login on the installed two-component release.

Run 'prepare NEW_DIR RELEASE' as the session user, then start the usual
two-component recipe with NEW_DIR/{desktop,core}.kdl and a fresh private log.
'drive NEW_DIR LOG SESSION_PID' needs uinput access as the same user. The
caller owns the bounded session, release checks, logout and final cleanup.
The private console can contain child text. Use the returned JSON to locate
observations and cross-check against the host recorder before acceptance.
"""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import sys
import time

CURRENT = Path('/opt/sophia-niltempus-desktop/current')
CORE = '''schema 2
session {
    application-catalog "t101" launch-policy="trusted-host" { application "catalog-terminal"; }
}
'''
# No typed data enters the evidence. Each terminal reports only its own
# synthetic role, PID and receipt of an empty line.
READER = '''set -eu
cd "$2"
echo "$1 $$ ready" >> markers
while IFS= read -r line; do
    [ -z "$line" ] || exit 1
    echo "$1 $$ received" >> markers
done
'''
NEGOTIATED = re.compile(
    r'sophia_shell_component schema=1 status=negotiated slot=(\d+) role=(\w+) '
    r'connection_epoch=(\d+) content_grant_epoch=(\d+) revision=(\d+) '
    r'gpu_mode=(\w+) gpu_grant_epoch=(\d+) device_major=(\d+) device_minor=(\d+)')
PRESENTED = (r'sophia_live_shell_content schema=1 status=presented output=([12]) '
             r'candidate_generation=[1-9]\d* presentation_epoch=[1-9]\d* .*?'
             r'connection_epoch=(\d+) content_grant_epoch=(\d+)\b')
RETIRED = (r'sophia_shell_component schema=1 status=process_retired slot=(\d+) '
           r'connection_epoch=(\d+) content_grant_epoch=(\d+) endpoint_released=true')
FOCUS = r'sophia_live_wm schema=1 status=focus_committed transaction=\d+ target=surface\b'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def derive(profile, root):
    # The only new shortcut avoids needing Space on the test keyboard.
    def change(old, new):
        nonlocal profile
        require(profile.count(old) == 1, 'unexpected release profile')
        profile = profile.replace(old, new)

    require('bind Super+v ' not in profile, 'shortcut conflict')
    change('bind Super+Space session:application-launcher', 'bind Super+v session:application-launcher')
    change('application-catalog "installed"', 'application-catalog "t101"')
    change('    browser "brave-origin"\n', '')
    change('    bind Super+b session:spawn-browser\n', '')
    # The launcher catalog is scanned at login. Give it an independent
    # receipt so it cannot be mistaken for either shortcut generation.
    def recipe(name, label):
        args = ['/usr/bin/xterm', '-e', '/usr/bin/sh', str(root / 'reader'), label, str(root)]
        return 'application ' + json.dumps(name) + ' { exec ' + ' '.join(map(json.dumps, args)) + '; }'

    initial = recipe('terminal', 'before')
    change('application "terminal" { exec "/usr/bin/kitty"; }',
           initial + '\n    ' + recipe('catalog-terminal', 'catalog'))
    before = profile
    change(initial, recipe('terminal', 'after'))
    return before, profile


def prepare(root, release):
    profile = (release / 'share/sophia-niltempus-desktop/desktop.kdl').read_text()
    before, after = derive(profile, root)
    root.mkdir(mode=0o700)
    for name, data in [('release', str(release)), ('reader', READER), ('core.kdl', CORE),
                       ('desktop.kdl', before), ('after.kdl', after), ('markers', '')]:
        with (root / name).open('x') as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(data)


def validate_grants(log, expected):
    rows = NEGOTIATED.findall(log)
    require(len(rows) == log.count('sophia_shell_component schema=1 status=negotiated '),
            'malformed negotiation')
    require(len(rows) == len(expected), 'unexpected negotiation count')
    grants = set()
    devices = set()
    for slot, role, epoch, grant, revision, mode, gpu, major, minor in rows:
        key = (slot, epoch, grant)
        require(key in expected and key not in grants, 'unexpected grant')
        if slot == '0':
            require((role, revision, mode) == ('bar', '13', 'direct') and
                    gpu == epoch and int(major) > 0, 'wrong bar identity')
            devices.add((major, minor))
        else:
            require((role, revision, mode, gpu, major, minor) ==
                    ('application_launcher', '10', 'denied', '0', '0', '0'), 'wrong menu identity')
        grants.add(key)
    require(len(devices) == 1, 'bar device changed')
    return rows


def identity(pid):
    fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    return int(fields[4]), int(fields[19])  # tty_nr and starttime


def peer(pid, exe):
    # Follow only this session's descendants, including bubblewrap.
    matches = []
    children = [pid]
    visited = set()
    while children:
        child = children.pop()
        if child in visited:
            continue
        visited.add(child)
        path = Path(f'/proc/{child}')
        try:
            for task in (path / 'task').iterdir():
                try:
                    children.extend(map(int, (task / 'children').read_text().split()))
                except (FileNotFoundError, ProcessLookupError):
                    # An exiting worker does not invalidate the process's executable.
                    continue
            try:
                matches_exe = (path / 'exe').samefile(exe)
            except PermissionError:
                # Installed sessions protect the login helper's executable link.
                if (path / 'comm').read_text().rstrip('\n') == 'sophia-factotum':
                    continue
                raise
            if matches_exe and path.stat().st_uid == os.getuid():
                matches.append((child, identity(child)[1]))
        except (FileNotFoundError, ProcessLookupError):
            continue
    require(len(matches) == 1, f'expected exactly one release process for {exe.name}, found {len(matches)}')
    return matches[0]


def check_wrapper(pid, wrapper):
    # The wrapper calls setsid and may use dbus-run-session. The wrapper,
    # rather than its child, retains the controlling terminal.
    for _ in range(6):
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        pid = int(fields[1])
        if pid <= 1:
            break
        proc = Path(f'/proc/{pid}')
        args = (proc / 'cmdline').read_bytes().split(b'\0')
        if any(path.startswith(b'/') and Path(os.fsdecode(path)).resolve() == wrapper
               for path in args[:3]):
            require(proc.stat().st_uid == os.getuid() and identity(pid)[0] == os.makedev(4, 4),
                    'wrong wrapper VT or user')
            return
    raise RuntimeError('missing tty4 session wrapper')


def check_session(pid, start, root, executable, log):
    proc = Path(f'/proc/{pid}')
    require(identity(pid)[1] == start and proc.stat().st_uid == os.getuid()
            and (proc / 'exe').samefile(executable) and (proc / 'fd/1').samefile(log),
            'wrong session or stdout')
    check_wrapper(pid, executable.parents[2] / 'tools/run_sophia_session.sh')
    args = (proc / 'cmdline').read_bytes().decode().split('\0')
    require(args[1:3] == ['session', 'run'] and '--native-scanout' in args
            and '--session-mode=normal' in args, 'wrong session mode')
    for key, name in [('config', 'core.kdl'), ('desktop-profile', 'desktop.kdl')]:
        values = [arg for arg in args if arg.split('=')[0] == '--' + key]
        require(values == [f'--{key}={root / name}'], 'wrong test profile')


def eventually(test, what):
    deadline = time.monotonic() + 12
    while True:
        if result := test():
            return result
        if time.monotonic() >= deadline:
            raise TimeoutError(what)
        time.sleep(.05)


INITIAL = [('0', '1', '1'), ('1', '2', '2')]
CONSOLE_LIMIT = 16 * 1024 * 1024  # The session console also carries untrusted application output.
REPLACEMENTS = 3  # Of each component, menu first, with one epoch for each start.
REPLACED = [(slot, str(epoch), str(epoch)) for epoch, slot in enumerate('10' * REPLACEMENTS, 3)]
EVIDENCE = 'session console, shared with untrusted application output; not journal records'
STORAGE = re.compile(r'sophia_live_shell_content schema=1 status=presented output=\d+ .*?'
                     r'staging_bytes=(\d+) resident_bytes=(\d+) retiring_bytes=(\d+) backing_bytes=(\d+) '
                     r'connection_epoch=(\d+) content_grant_epoch=\d+\b')
WM_RESTARTED = r'sophia_live_wm schema=4 status=restarted adapter=\S+ epoch=(\d+) restarts=(\d+) preserved_layout=true'


def check_storage(raw):
    """No replacement may hold more than the first process of its role ever did."""
    peaks = {}
    for staging, resident, retiring, backing, epoch in STORAGE.findall(raw):
        row = int(staging) + int(resident) + int(retiring), int(backing)
        peaks[epoch] = tuple(map(max, peaks.get(epoch, row), row))
    for slot, first, _ in INITIAL:
        for epoch in [first] + [epoch for other, epoch, _ in REPLACED if other == slot]:
            require(epoch in peaks, 'missing storage record')
            require(all(new <= old for new, old in zip(peaks[epoch], peaks[first])),
                    f'component storage grew in connection {epoch}')
    return peaks


def check_records(raw, expected, windows=()):
    rows = validate_grants(raw, expected)
    # Each later start replaces the previous holder of its slot.
    lost = [next(old for old in reversed(expected[:at]) if old[0] == key[0])
            for at, key in enumerate(expected) if at >= 2]
    require(len(windows) == len(lost) and re.findall(RETIRED, raw) == lost,
            'retirement order or endpoint release')
    # Wire failure can race with process exit. Only the peer deliberately
    # retired between signal and endpoint release may report either one.
    failure = re.compile(r'sophia_shell_component schema=1 status=(\w+_failed|process_exited|\w+_refused) (.*)')
    spans = []
    for key, at, retirement in zip(lost, windows, re.finditer(RETIRED, raw)):
        slot, epoch, grant = key
        require(at <= retirement.start(), 'early retirement')
        spans.append((at, retirement.start(), slot, epoch, grant))
        require(all(pair[1:] != (epoch, grant)
                    for pair in re.findall(PRESENTED, raw[retirement.end():])), 'stale pixels reissued')
    for event in failure.finditer(raw):
        fields = dict(re.findall(r'(\w+)=(\S+)', event[2]))
        require(event[1] in ('process_exited', 'process_failed', 'catalog_failed', 'service_failed')
                and any(start <= event.start() < end and fields.get('slot') == slot
                        and fields.get('connection_epoch') == epoch
                        and (event[1] == 'process_exited' or fields.get('content_grant_epoch') == grant)
                        for start, end, slot, epoch, grant in spans), 'unexpected component failure')
    require(not re.search(r'sophia_native_launcher schema=1 status=(open_dropped|open_expired|'
                          r'open_refused|execution_rejected|spawn_failed|input_failed)', raw),
            'launcher error')
    return rows


def checked_peers(pid, bins):
    return tuple(peer(pid, bins / name) for name in ('lom', 'bemenu-sophia'))


def check_fixture(root, release):
    profile = (release / 'share/sophia-niltempus-desktop/desktop.kdl').read_text()
    before, after = derive(profile, root)
    require((root / 'desktop.kdl').read_text() == before and (root / 'after.kdl').read_text() == after
            and (root / 'core.kdl').read_text() == CORE and (root / 'reader').read_text() == READER
            and not (root / 'markers').read_bytes(), 'changed or reused test directory')


class Visit:
    """One checked session: its log, focused-terminal receipts and guarded input."""

    def __init__(self, root, log, pid, desk):
        release = CURRENT.resolve(strict=True)
        require(root.is_absolute() and root.stat().st_uid == os.getuid() != 0
                and root.stat().st_mode & 0o077 == 0, 'need private session directory')
        require((root / 'release').read_text() == str(release), 'installed release changed')
        check_fixture(root, release)
        require(desk.vt == 'tty4', 'not the isolated VT')
        self.root, self.log, self.pid, self.desk = root, log, pid, desk
        self.release, self.bins, self.start = release, release / 'target/release', identity(pid)[1]
        self.results = []

    def current(self):
        self.desk.check()
        check_session(self.pid, self.start, self.root, self.bins / 'sophia', self.log)
        with self.log.open('rb') as stream:
            data = stream.read(CONSOLE_LIMIT + 1)
        require(len(data) <= CONSOLE_LIMIT, 'too much session console output')
        raw = data.decode(errors='replace')
        # The unlock agent starts at login, before any lock request.
        require(not re.search(r'sophia_live_session_lock (?!schema=1 status=authenticator_ready(?:\r?\n|$))'
                              r'|sophia_live_session_cleanup |'
                              r'namespace=revoked|status=(reload_declined|runtime_fatal)', raw),
                'lock, teardown or failed session')
        return raw

    def chord(self, *keys):
        offset = len(self.current())
        self.desk.chord(*keys)
        return offset

    def wait(self, pattern, at=0):
        return eventually(lambda: re.search(pattern, self.current()[at:]), pattern)

    def bars(self, at, grant):
        for output in ('1', '2'):
            eventually(lambda: (output, grant, grant) in re.findall(PRESENTED, self.current()[at:]),
                       'panel did not present on both outputs')

    def marker(self, role, status, same=None):
        def next_row():
            self.current()
            lines = (self.root / 'markers').read_text().splitlines()
            if len(lines) <= len(self.results):
                return None
            require(len(lines) == len(self.results) + 1, 'unexpected terminal input')
            row = re.fullmatch(rf'{role} ([1-9]\d*) {status}', lines[-1])
            require(row and (same is None or row[1] == same), 'wrong focused client')
            return row[1]
        terminal = eventually(next_row, 'terminal marker')
        self.results.append((role, status, terminal))
        return terminal


def drive(root, log, pid, desk):
    """Pass an already scoped uinput_desktop.Desktop or use the guarded CLI."""
    visit = Visit(root, log, pid, desk)
    release, bins, results = visit.release, visit.bins, visit.results
    current, chord, wait, bars, marker = visit.current, visit.chord, visit.wait, visit.bars, visit.marker
    windows = []

    def picker(grant):
        at = chord('super', 'v')
        shown = wait(r'sophia_native_launcher schema=1 status=open_presented output=([12]) opening=([1-9]\d*)', at)
        eventually(lambda: (shown[1], grant, grant) in re.findall(PRESENTED, current()[at:]),
                   'picker did not present on its own grant')
        # Allow Bemenu to receive the focus event after presentation.
        time.sleep(.35)
        submitted = re.findall(r'sophia_native_launcher schema=1 status=(open_requested|open_sent|open_presented) '
                               r'output=([12]) opening=(\d+)', current()[at:])
        require(submitted == [('open_requested', shown[1], '0'), ('open_sent', shown[1], shown[2]),
                              ('open_presented', shown[1], shown[2])], 'ambiguous picker opening')
        return shown[2]

    def replace(slot, previous, next_epoch):
        victim = previous[slot]
        fd = os.pidfd_open(victim[0])
        try:
            require(checked_peers(pid, bins) == previous, 'identity changed before replacement')
            at = len(current())
            windows.append(at)
            signal.pidfd_send_signal(fd, signal.SIGKILL)
        finally:
            os.close(fd)
        wait(RETIRED, at)
        wait(rf'sophia_shell_component schema=1 status=negotiated slot={slot} role=\w+ '
             rf'connection_epoch={next_epoch} ', at)
        if slot == 0:
            bars(at, str(next_epoch))
        fresh = checked_peers(pid, bins)
        require(fresh[slot] != victim and fresh[1-slot] == previous[1-slot], 'wrong replacement')
        return fresh

    wait(r'sophia_shell_component_catalog schema=1 status=built generation=1 entries=1\b')
    wait(r'sophia_shell_component schema=1 status=negotiated slot=1 ')
    bars(0, '1')
    check_records(current(), INITIAL)
    first = checked_peers(pid, bins)
    at = chord('super', 'ret')
    a = marker('before', 'ready')
    wait(FOCUS, at)
    os.replace(root / 'after.kdl', root / 'desktop.kdl')
    wait(r'sophia_live_desktop_profile schema=2 status=reload_applied generation=2 launch_generation=2\b',
         chord('ctrl', 'alt', 'r'))
    at = chord('super', 'ret')
    b = marker('after', 'ready')
    require(a != b, 'terminal did not change')
    wait(FOCUS, at)
    bars(at, '1')
    opens = [picker('2')]
    chord('esc')
    time.sleep(.35)
    chord('ret')
    marker('after', 'received', b)
    check_records(current(), INITIAL)
    require(checked_peers(pid, bins) == first, 'provider restarted on reload')

    opens.append(picker('2'))
    second = replace(1, first, 3)
    check_records(current(), INITIAL + REPLACED[:1], windows)
    chord('ret')
    marker('after', 'received', b)
    require('sophia_native_launcher schema=1 status=process_started ' not in current(),
            'cancelled or retired opening launched an application')
    opens.append(picker('3'))
    at = chord('ret')
    started = wait(r'sophia_native_launcher schema=1 status=process_started transaction=[1-9]\d*', at)
    c = marker('catalog', 'ready')
    require(c not in (a, b), 'missing new client')
    wait(FOCUS, at + started.end())
    chord('ret')
    marker('catalog', 'received', c)

    def survives(menu):
        opens.append(picker(menu))
        chord('esc')
        time.sleep(.35)
        chord('ret')
        marker('catalog', 'received', c)

    peers = replace(0, second, 4)
    survives('3')
    for done in range(2, len(REPLACED), 2):
        for slot, epoch, _ in REPLACED[done:done + 2]:
            peers = replace(int(slot), peers, int(epoch))
            survives(REPLACED[done][1])

    # Hagia alone restarts: both components, the windows and the focus stay.
    restarts = re.findall(WM_RESTARTED, current())
    at = chord('ctrl', 'alt', 'shift', 'r')
    wait(r'sophia_live_wm schema=2 status=restart_requested reason=wm_restart_requested\b', at)
    restarted = wait(WM_RESTARTED, at)
    wait(r'sophia_live_wm_configuration schema=2 status=committed\b', at + restarted.end())
    require(int(restarted[2]) == len(restarts) + 1, 'unexpected window manager restart count')
    chord('ret')
    marker('catalog', 'received', c)
    for key, action, focused in (('left', 82, b), ('right', 81, c)):
        at = chord('super', key)
        wait(rf'sophia_live_wm schema=1 status=physical_action_committed action={action}\b', at)
        wait(FOCUS, at)
        chord('ret')
        marker('after' if focused == b else 'catalog', 'received', focused)

    raw = current()
    rows = check_records(raw, INITIAL + REPLACED, windows)
    require(checked_peers(pid, bins) == peers, 'provider changed at end')
    require(len(re.findall(WM_RESTARTED, raw)) == len(restarts) + 1
            and 'sophia_live_wm schema=4 status=degraded' not in raw, 'window manager did not settle')
    require(len(set(opens)) == len(opens) and raw.count('sophia_native_launcher schema=1 status=process_started ') == 1
            and raw.count('sophia_live_desktop_profile schema=2 status=reload_applied ') == 1,
            'unexpected openings, launches or reloads')
    return dict(release=release.name, evidence=EVIDENCE, providers=[first, second, peers], grants=rows,
                openings=opens, terminal=results, reload_generation=2, signal_offsets=windows,
                storage=check_storage(raw), window_manager_epoch=int(restarted[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    gen = sub.add_parser('prepare')
    gen.add_argument('root', type=Path)
    gen.add_argument('release', type=Path)
    run = sub.add_parser('drive')
    run.add_argument('root', type=Path)
    run.add_argument('log', type=Path)
    run.add_argument('pid', type=int)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.command == 'prepare':
        prepare(root, args.release.resolve(strict=True))
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from uinput_desktop import Desktop
    check_session(args.pid, identity(args.pid)[1], root, CURRENT.resolve() / 'target/release/sophia', args.log)
    with Desktop('tty4') as desk:
        print(json.dumps(drive(root, args.log, args.pid, desk)))


if __name__ == '__main__':
    main()
