"""Prove that tty4 is free, before a run takes it and before getty returns."""
import json
import os
import signal
import subprocess
import time

USER = 'niltempus'
DEALLOCATION_WARNING = "openvt: Couldn't deallocate console 4"


def tty4_occupants(run=subprocess.run):
    """[(pid, comm)] of processes whose controlling terminal is tty4. ps exits
    1 with nothing on either stream when no process matches; any other failure
    raises, so an empty list is never claimed on a failed query."""
    query = run(['ps', '-t', 'tty4', '-o', 'pid=,comm='], capture_output=True, text=True)
    if query.returncode not in (0, 1) or query.stderr.strip() \
            or (query.returncode == 1 and query.stdout.strip()):
        raise RuntimeError('tty4 occupant query failed (exit %d): %s' % (query.returncode, query.stderr))
    occupants = []
    for line in query.stdout.splitlines():
        fields = line.split(None, 1)
        if len(fields) == 2 and fields[0].isdigit():
            occupants.append((int(fields[0]), fields[1].strip()))
    return occupants


def loginctl(run, *arguments):
    query = run(['loginctl', *arguments], capture_output=True, text=True)
    if query.returncode != 0:
        raise RuntimeError('loginctl %s failed (exit %d): %s' % (arguments[0], query.returncode, query.stderr))
    return query.stdout


def vt4_sessions(run=subprocess.run):
    """[(id, State=...)] of USER's login sessions on VT 4, from loginctl; a
    failed query raises rather than reporting none."""
    found = []
    for line in loginctl(run, 'list-sessions', '--no-legend').splitlines():
        fields = line.split()
        if not fields:
            continue
        session = fields[0]
        facts = loginctl(run, 'show-session', session, '-p', 'Name', '-p', 'VTNr', '-p', 'State').splitlines()
        if 'Name=' + USER in facts and 'VTNr=4' in facts:
            found.append((session, next((f for f in facts if f.startswith('State=')), 'State=?')))
    return found


def clear_tty4(run=subprocess.run, kill=os.kill, sleep=time.sleep, deadline=30):
    """Proves tty4 is free before getty may be restored. Any occupant other
    than agetty and any remaining USER VT4 login session (which also covers
    processes that detached from tty4) is terminated explicitly (SIGTERM,
    then SIGKILL; loginctl kill-session) and the result re-checked. Returns a
    record; raises RuntimeError if anything remains or a query fails."""
    record = dict(initial_occupants=[], sessions=[], killed=[], killed_sessions=[],
                  final_occupants=[], final_sessions=[])
    record['initial_occupants'] = [list(o) for o in tty4_occupants(run)]
    record['sessions'] = [list(s) for s in vt4_sessions(run)]

    def remaining():
        return ([pid for pid, comm in tty4_occupants(run) if comm != 'agetty'],
                [session for session, _ in vt4_sessions(run)])

    for sig in [signal.SIGTERM, signal.SIGKILL]:
        targets, sessions = remaining()
        if not targets and not sessions:
            break
        for session in sessions:
            run(['loginctl', 'kill-session', session, '--signal=' + sig.name], capture_output=True, text=True)
            record['killed_sessions'].append([session, sig.name])
        for pid in targets:
            try:
                kill(pid, sig)
                record['killed'].append([pid, sig.name])
            except ProcessLookupError:
                pass
        for _ in range(int(deadline / 2 / 0.5)):
            if remaining() == ([], []):
                break
            sleep(0.5)
    record['final_occupants'] = [list(o) for o in tty4_occupants(run) if o[1] != 'agetty']
    record['final_sessions'] = [list(s) for s in vt4_sessions(run)]
    if record['final_occupants'] or record['final_sessions']:
        raise RuntimeError('tty4 still occupied after cleanup: ' + json.dumps(record))
    return record
