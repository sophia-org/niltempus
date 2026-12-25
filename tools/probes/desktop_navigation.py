"""Drive focus, workspace, output and overview keys in the t101 test login (t081).

Each step needs two things: Sophia's record that it committed exactly the
expected actions, and an empty line received by the expected synthetic
terminal. No picture is taken and no grant is added.

Sophia's journal keeps neither the action number nor these commit states, so
the records come from the session's own console, as they do for t101. Nothing
records when the overview reached the screen, so the driver only pauses there.
"""
import re
import time

import t101_components as t

# Hagia src/types/actions.nim; these numbers are its stable contract with Sophia.
WORKSPACE_1, WORKSPACE_2, OUTPUT_NEXT, OUTPUT_PREV, LAST = 11, 12, 33, 34, 75
COLUMN_NEXT, COLUMN_PREV, WINDOW_BELOW = 81, 82, 83
OVERVIEW, CLOSE, CONFIRM, LEFT, RIGHT = 177, 178, 179, 180, 181

COMMITTED = r'sophia_live_wm schema=1 status=physical_action_committed action=(\d+)\b'
EMPTY = r'sophia_live_session_focus schema=1 status=cleared reason=active_output_empty output=([12])\b'
REFUSED = (r'sophia_live_wm schema=\d+ status=(?:request_rejected|input_rejected|physical_action_withheld|'
           r'chord_held_dropped|restart_requested|restarted|degraded|layout_timeout)\b')
OUTPUT_KEYS = ('super', 'ctrl', 'alt')


def drive(root, log, pid, desk):
    visit = t.Visit(root, log, pid, desk)
    steps = []

    def keys(*presses):
        """Send [(chord, action)] in turn, each after the last one committed."""
        start = len(visit.current())
        for chord, action in presses:
            at = visit.chord(*chord)
            visit.wait(COMMITTED.replace(r'(\d+)', str(action)), at)
            time.sleep(1)
        return start

    def finish(name, start, presses, moved):
        raw = visit.current()[start:]
        t.require(re.findall(COMMITTED, raw) == [str(action) for _, action in presses],
                  name + ': unexpected actions')
        t.require(bool(re.search(t.FOCUS, raw)) == moved, name + ': wrong focus commit')
        steps.append(name)

    def step(name, terminal, *presses, moved=True):
        start = keys(*presses)
        if moved:
            visit.wait(t.FOCUS, start)
        visit.chord('ret')
        visit.marker('before', 'received', terminal)
        finish(name, start, presses, moved)

    def empty(name, *presses):
        start = keys(*presses)
        output = visit.wait(EMPTY, start)[1]
        visit.chord('ret')
        time.sleep(1)  # A terminal that still had focus would report this line.
        t.require(len((root / 'markers').read_text().splitlines()) == len(visit.results),
                  name + ': a hidden terminal received input')
        finish(name, start, presses, False)
        return output

    def terminal():
        at = visit.chord('super', 'ret')
        opened = visit.marker('before', 'ready')
        visit.wait(t.FOCUS, at)
        return opened

    visit.wait(r'sophia_shell_component schema=1 status=negotiated slot=1 ')
    visit.bars(0, '1')
    peers = t.checked_peers(pid, visit.bins)
    a, b = terminal(), terminal()

    step('previous column', a, (('super', 'left'), COLUMN_PREV))
    step('no window below', a, (('super', 'down'), WINDOW_BELOW), moved=False)
    step('next column', b, (('super', 'right'), COLUMN_NEXT))
    step('last window', a, (('ctrl', 'alt', 'esc'), LAST))
    step('last window again', b, (('ctrl', 'alt', 'esc'), LAST))
    home = empty('empty workspace', (('super', '2'), WORKSPACE_2))
    # Hagia clears focus on the empty workspace. Its scroller selects the
    # first eligible ordinary window when this view has no current focus.
    step('workspace restored', a, (('super', '1'), WORKSPACE_1))
    step('next column after return', b, (('super', 'right'), COLUMN_NEXT))
    other = empty('empty output', ((*OUTPUT_KEYS, 'right'), OUTPUT_NEXT))
    t.require(home != other, 'output did not change')
    c = terminal()
    t.require(len({a, b, c}) == 3, 'terminals are not distinct')
    step('previous output', b, ((*OUTPUT_KEYS, 'left'), OUTPUT_PREV))
    step('next output', c, ((*OUTPUT_KEYS, 'right'), OUTPUT_NEXT))
    step('output restored', b, ((*OUTPUT_KEYS, 'left'), OUTPUT_PREV))

    opened, left = (('super', 'o'), OVERVIEW), (('left',), LEFT)
    step('overview cancelled', b, opened, left, (('esc',), CLOSE), moved=False)
    step('overview unchanged', b, opened, (('ret',), CONFIRM), moved=False)
    step('overview selected left', a, opened, left, (('ret',), CONFIRM))
    step('overview selected right', b, opened, (('right',), RIGHT), (('ret',), CONFIRM))

    raw = visit.current()
    t.require(not re.search(REFUSED, raw), 'an action was refused or the window manager restarted')
    t.require(t.checked_peers(pid, visit.bins) == peers, 'a component was replaced')
    return dict(release=visit.release.name, evidence=t.EVIDENCE, steps=steps, terminal=visit.results,
                grants=t.check_records(raw, t.INITIAL))
