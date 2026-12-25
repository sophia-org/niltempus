"""Open, page and close Lom's calendar with a virtual pointer on both outputs (t081, Lom t005).

Needs the same synthetic capture session as empty_workspaces.py, with a bar
that has the t005 calendar. Each click must produce exactly the journal receipt
of its own target. The capture, returned through untrusted session output, only
decides what the composed image shows. No picture is kept.
"""

import time

import calendar_summary
import empty_workspaces
from empty_workspaces import BACKGROUND
import journal
from records import U64
from soak import BAR_Y, usec
from verify import key, require
from verify_soak import Evidence

# Lom 2338b8a at scale 1, from its own layout of the installed ~/.config/lom/config.kdl:
# workspaces, and a clock of `%H:%M:%S` alone at the right end. Lom embeds its fonts.
# The guest's copy only adds `renderer "cpu"`, which moves nothing.
CLOCK_LEFT = {1280: 1203, 1920: 1843, 2560: 2484}
SIZE, GAP, HEADER = (340, 280), 5, 44
ROW_Y = HEADER + 12
ACTION = "connection_epoch content_grant_epoch event_id output candidate_generation presentation_epoch " \
         "target_id target_generation action"


def placement(anchor, width, height, bar):
    """Sophia content/placement.rs popout_rect for a top bar at scale 1.

    The side with the most room wins and below wins a tie. A side whose
    rectangle would leave the output is passed over.
    """
    w, h = SIZE
    sides = [(height - bar - GAP, h, (anchor + GAP, bar + GAP)),
             (anchor - GAP, w, (anchor - GAP - w, GAP)),
             (-GAP, w, (width + GAP, GAP))]  # The target reaches the right edge.
    for room, needed, (x, y) in sorted(sides, key=lambda side: -side[0]):
        if room >= needed and x >= 0 and x + w <= width and y + h <= height:
            return x, y, w, h
    raise ValueError("the calendar does not fit this output")


def button_x(name, title):
    """Middle of a header button. The month title before `next` and `close` sets their place."""
    return {"previous": 21, "next": 50.5 + 7.83 * len(title), "close": 76 + 7.83 * len(title)}[name]


def months(now):
    """This month's title and the one before it."""
    first = time.struct_time((now.tm_year - (now.tm_mon == 1), (now.tm_mon - 2) % 12 + 1, 1, 0, 0, 0, 0, 1, -1))
    return time.strftime("%B %Y", now), time.strftime("%B %Y", first)


def targets(states):
    """Lom gives its calendar the highest numbers that no workspace uses."""
    used = {row[name] for row in states for name in ("indicator", "action")}
    free = (number for number in range(U64, 0, -1) if number not in used)
    return dict(zip(("previous", "next", "close", "clock"), free))


class Check(empty_workspaces.Check):
    def receipts(self, after=0):
        rows = self.evidence().host["sophia_shell_action_receipt"]
        return [r for r in rows if r["seq"] > after]

    def last(self):
        return int(journal.lines(self.args.session_dir, live=True)[-1].split("\t")[0])

    def press(self, x, y):
        after = self.last()
        self.go(x, y)
        self.device.click()
        return after

    def act(self, name, x, y, target):
        """One click, one issued action for this target and one matching acknowledgement."""
        after = self.press(x, y)
        rows = self.until(lambda: (r := self.receipts(after)) and r[-1]["status"] == "acknowledged" and r,
                          5, f"{name} to be acknowledged")
        require([r["status"] for r in rows] == ["issued", "acknowledged"]
                and key(rows[0], ACTION) == key(rows[1], ACTION) and rows[1]["disposition"] == "1",
                f"{name} was not one acknowledged action")
        require((rows[0]["output"], rows[0]["target_id"]) == (self.output, target), f"{name} reached another target")
        self.log.append({"name": name, "output": self.output, "event_id": rows[0]["event_id"]})
        return rows[0]

    def ignored(self, name, x, y):
        after = self.press(x, y)
        self.wait(usec() + 1_000_000)
        require(not self.receipts(after), f"{name} issued an action")
        self.log.append({"name": name, "output": self.output, "event_id": None})
        return after

    def look(self, name, good):
        """Capture until the screen shows the new state; each state differs from the one before."""
        def shown():
            picture = self.picture(self.output, [*self.box, HEADER], calendar_summary)
            require(int(picture["output"]) == self.output and picture["width"] == self.width
                    and picture["height"] == self.height, "capture shows another output")
            self.captures.append({"name": name, "output": self.output, "picture": picture})
            return picture if good(picture) else None
        return self.until(shown, 10, f"the screen to show {name}")

    def visible(self, picture):
        x, y, w, h = self.box
        return (picture["found"] == [x, self.budgets["bar_height"], x + w - 1, y + h - 1]
                and picture["edge"] == [BACKGROUND])

    def preflight(self):
        """Refuse before any input where capture is not permitted, as in the installed profile."""
        outputs = {r["output"] for r in self.evidence().host["sophia_shell_indicator_state"]}
        require(len(outputs) == self.budgets["output_count"], "expected two outputs")
        self.heights = {}
        for output in sorted(outputs):
            picture = self.picture(output, [0, 0, 1, self.budgets["bar_height"] + 1, 0], calendar_summary)
            require(picture["width"] in CLOCK_LEFT and picture["found"] is None,
                    "expected an empty workspace on an output of a known width")
            self.heights[output] = picture["height"]

    def output_cycle(self, output):
        bar = self.budgets["bar_height"]
        x0, y0, self.width = self.origins[output]
        self.output, self.height, clock = output, self.heights[output], CLOCK_LEFT[self.width]
        self.box = placement(clock, self.width, self.height, bar)
        left, top = x0 + self.box[0], y0 + self.box[1]
        ids = targets(self.evidence().host["sophia_shell_indicator_state"])
        now, before = months(time.localtime())

        def button(name, title):
            return self.act(name, left + round(button_x(name, title)), top + ROW_Y, ids[name])

        def current(picture):
            return self.visible(picture) and picture["today"] > 0

        def closed(picture):
            return picture["found"] is None

        self.ignored("just left of the clock", x0 + clock - 1, y0 + BAR_Y)
        self.act("first clock pixel", x0 + clock, y0 + BAR_Y, ids["clock"])
        opened = self.look("this month", current)
        button("previous", now)
        self.look("the previous month", lambda p: self.visible(p) and p["today"] == 0 and p["month"] != opened["month"])
        button("next", before)
        self.look("this month again", lambda p: current(p) and p["month"] == opened["month"])
        button("close", now)
        self.look("no calendar", closed)

        shown = self.act("last clock pixel", x0 + self.width - 1, y0 + BAR_Y, ids["clock"])
        self.look("the calendar reopened", current)
        # The click lands on another workspace's button: dismissing must not also switch.
        first, second = sorted(self.slots[output])[:2]
        slot_x = x0 + self.slots[output][second]
        after = self.ignored("outside the calendar", slot_x, y0 + BAR_Y)
        self.look("no calendar after dismissal", closed)
        require(not self.receipts(after), "the dismissing click also acted")
        workspace = {r["slot"]: r["indicator"] for r in self.evidence().host["sophia_shell_indicator_state"]
                     if r["output"] == output}
        issued = self.act("the same place again", slot_x, y0 + BAR_Y, workspace[second])
        # The journal has no dismissal record, but Sophia numbers it with the actions.
        require(issued["event_id"] == shown["event_id"] + 2, "the outside click was not one dismissal")
        self.act("first workspace", x0 + self.slots[output][first], y0 + BAR_Y, workspace[first])

    def run(self):
        self.log = []
        self.preflight()
        self.calibrate()  # Leaves every output on its first workspace.
        start = self.last()
        for output in sorted(self.slots):
            self.output_cycle(output)
        require([r["event_id"] for r in self.receipts(start) if r["status"] == "issued"]
                == [row["event_id"] for row in self.log if row["event_id"]], "an extra action was issued")
        return {"schema": 1, "status": "pass", "outputs": len(self.slots), "actions": self.log,
                "decided_by": {"actions": "journal receipts",
                               "appearance": "colours returned through untrusted session output"},
                "scope": "composed image and virtual pointer, not a display or a physical device"}


if __name__ == "__main__":
    raise SystemExit(empty_workspaces.main(kind=Check, description=__doc__))
