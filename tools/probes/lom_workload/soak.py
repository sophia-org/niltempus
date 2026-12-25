#!/usr/bin/env python3
"""Drive the two-output Lom and Bemenu soak in a running installed session.

Input comes from the virtual desktop device, which stops when its VT loses the
foreground. The session must be started with --frame-history=full. Launch,
logout and package identity belong to the caller; verify_soak.py judges the
evidence after the session has ended.
"""

import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import journal
from records import InvalidEvidence
import uinput_desktop as desktop
from verify_soak import Evidence, load_budgets, verify_clicks

desktop.KEYS.setdefault("space", 57)
BAR_Y = 12
SWEEP = range(4, 164, 8)


def usec(clock=time.CLOCK_MONOTONIC):
    return time.clock_gettime_ns(clock) // 1000


def slots_from_sweep(clicks, receipts, states):
    """{output: {slot: x}} from sweep clicks [(usec, origin index, x)].

    A button's x is the middle of the swept positions that activated it.
    """
    found, outputs = {}, {}
    for index, (when, origin, x) in enumerate(clicks):
        end = clicks[index + 1][0] if index + 1 < len(clicks) else when + 1_000_000
        hits = [r for r in receipts if r["status"] == "issued" and when <= r["monotonic_usec"] < end]
        if len(hits) > 1:
            raise InvalidEvidence("one sweep click issued several actions")
        for hit in hits:
            slot = [s["slot"] for s in states
                    if (s["output"], s["action"]) == (hit["output"], hit["action"])]
            if not slot:
                raise InvalidEvidence("swept action has no published workspace")
            if outputs.setdefault(origin, hit["output"]) != hit["output"]:
                raise InvalidEvidence("one screen origin reached two outputs")
            found.setdefault(hit["output"], {}).setdefault(slot[0], []).append(x)
    return outputs, {output: {slot: int(statistics.median(xs)) for slot, xs in slots.items()}
                     for output, slots in found.items()}


def processes(root, names):
    """{name: pid} of the topmost descendant of `root` with each command name."""
    parents, comms = {}, {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                comm, rest = (entry / "stat").read_text().split("(", 1)[1].rsplit(") ", 1)
            except OSError:
                continue
            parents[int(entry.name)], comms[int(entry.name)] = int(rest.split()[1]), comm
    found, level = {}, [root]
    while level:
        for pid in level:
            if comms.get(pid) in names:
                found.setdefault(comms[pid], pid)
        level = [pid for pid, parent in parents.items() if parent in level]
    return found


def sample(name, pid):
    base = Path(f"/proc/{pid}")
    fields = (base / "stat").read_text().rsplit(") ", 1)[1].split()
    status = dict(line.split(":", 1) for line in (base / "status").read_text().splitlines())
    switches = 0
    for task in (base / "task").iterdir():
        try:
            text = (task / "status").read_text()
        except OSError:
            continue  # A thread may exit while it is counted.
        switches += sum(int(line.split()[1]) for line in text.splitlines() if "ctxt_switches" in line)
    return {"usec": usec(), "name": name, "pid": pid, "start": int(fields[19]),
            "rss_kib": int(status["VmRSS"].split()[0]), "threads": int(status["Threads"]),
            "cpu_ticks": int(fields[11]) + int(fields[12]), "switches": switches}


class Sampler(threading.Thread):
    def __init__(self, path, found):
        super().__init__(daemon=True)
        self.path, self.found = path, found
        self.done, self.error = threading.Event(), None

    def run(self):
        try:
            with self.path.open("x") as out:
                while True:
                    for name, pid in self.found.items():
                        out.write(json.dumps(sample(name, pid)) + "\n")
                    out.flush()
                    if self.done.wait(5):
                        return
        except Exception as error:  # Reported by the driver, which then stops.
            self.error = f"process sample failed: {error!r}"


class Driver:
    def __init__(self, args, budgets, device, out):
        self.args, self.budgets, self.device, self.out = args, budgets, device, out
        self.position, self.steps, self.blocks = (0, 0), [], []
        self.next_slot, self.sampler = {}, None

    def go(self, x, y):
        self.device.move(x - self.position[0], y - self.position[1])
        self.position = (x, y)

    def home(self):
        self.device.move(-20000, -20000)
        self.position = (0, 0)

    def wait(self, until):
        while (left := until - usec()) > 0:
            self.device.check()
            if self.sampler and self.sampler.error:
                raise InvalidEvidence(self.sampler.error)
            time.sleep(min(left / 1e6, 0.5))

    def step(self, kind, output, slot=None):
        row = {"usec": usec(), "kind": kind, "output": output, "slot": slot}
        self.steps.append(row)
        self.out.write(json.dumps(row) + "\n")
        self.out.flush()

    def evidence(self):
        return Evidence(journal.lines(self.args.session_dir, live=True))

    def calibrate(self):
        clicks = []
        self.home()
        for index, (x0, y0) in enumerate(self.args.origin):
            for x in SWEEP:
                self.go(x0 + x, y0 + BAR_Y)
                clicks.append((usec(), index, x))
                self.device.click()
                self.wait(clicks[-1][0] + 300_000)
        self.wait(usec() + 2_000_000)
        seen = self.evidence()
        self.outputs, self.slots = slots_from_sweep(
            clicks, seen.host["sophia_shell_action_receipt"], seen.host["sophia_shell_indicator_state"])
        if (len(self.slots) != self.budgets["output_count"]
                or any(len(slots) < 2 for slots in self.slots.values())):
            raise InvalidEvidence(f"sweep did not reach two workspaces on each output: {self.slots}")
        self.origins = {output: self.args.origin[i] for i, output in self.outputs.items()}
        for output in sorted(self.slots):  # Leave every output on its first workspace.
            self.click(output, min(self.slots[output]), record=False)
            self.wait(usec() + 1_000_000)

    def click(self, output, slot, *, record=True):
        x0, y0 = self.origins[output]
        self.go(x0 + self.slots[output][slot], y0 + BAR_Y)
        if record:
            self.step("click", output, slot)
        self.device.click()
        order = sorted(self.slots[output])
        self.next_slot[output] = order[(order.index(slot) + 1) % len(order)]

    def interact(self, start, end):
        outputs, count, first = sorted(self.slots), 0, len(self.steps)
        interval = self.budgets["action_interval_usec"]
        while start + (count + 1) * interval <= end:
            due = start + count * interval
            self.wait(due)
            output = outputs[count % len(outputs)]
            self.click(output, self.next_slot[output])
            # An odd period alternates the launcher between the outputs.
            if count % self.budgets["launcher_every"] == self.budgets["launcher_every"] - 1:
                self.wait(due + interval // 4)  # After the click has settled.
                self.step("launcher", output)
                self.device.chord("super", "space")
                self.wait(usec() + interval // 4)
                self.device.chord("esc")
            count += 1
        self.wait(end)
        # Stop within one block when clicks no longer reach the bar.
        verify_clicks(self.evidence(), self.steps[first:], self.budgets)

    def run(self):
        self.calibrate()
        self.wait(usec() + self.budgets["warmup_usec"])
        for _ in range(self.budgets["blocks"]):
            for kind in ("interaction", "idle"):
                start = usec()
                end = start + self.budgets[kind + "_usec"]
                self.interact(start, end) if kind == "interaction" else self.wait(end)
                self.blocks.append({"kind": kind, "start": start, "end": end})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--vt", required=True, help="foreground terminal, for example tty4")
    parser.add_argument("--evidence", type=Path, required=True, help="new private directory")
    parser.add_argument("--origin", action="append", required=True, metavar="X,Y",
                        type=lambda text: tuple(map(int, text.split(","))),
                        help="top left of one output; repeat for each output")
    args = parser.parse_args()
    budgets_path = Path(__file__).with_name("soak_budgets.json")
    budgets = load_budgets(budgets_path)
    if len(args.origin) != budgets["output_count"]:
        parser.error("one --origin is required for each output")
    if (args.session_dir / "outcome").exists():
        parser.error("the session has already ended")
    # Frame rows exist only with --frame-history=full, so this also refuses an
    # ordinary login before any input is sent.
    if not Evidence(journal.lines(args.session_dir, live=True)).frames:
        parser.error("no panel frame records; start the session with --frame-history=full")
    manifest = dict(line.split("=", 1) for line in
                    (args.session_dir / "manifest").read_text().splitlines())
    found = processes(int(manifest["owner_pid"]), set(budgets["rss_growth_kib"]))
    if set(found) != set(budgets["rss_growth_kib"]):
        parser.error(f"missing session processes; found {sorted(found)}")
    os.umask(0o077)
    args.evidence.mkdir(mode=0o700)
    (args.evidence / "soak_budgets.json").write_bytes(budgets_path.read_bytes())
    clocks = {"start_usec": usec(), "start_boot_usec": usec(time.CLOCK_BOOTTIME)}
    status, reason, driver = "aborted", None, None
    sampler = Sampler(args.evidence / "processes.jsonl", found)
    sampler.start()
    try:
        with (args.evidence / "steps.jsonl").open("x") as out, desktop.Desktop(args.vt) as device:
            time.sleep(2)  # The session has to notice the new device.
            driver = Driver(args, budgets, device, out)
            driver.sampler = sampler
            driver.run()
        status = "complete"
    except (InvalidEvidence, desktop.WrongTerminal, OSError) as error:
        reason = str(error)
    finally:
        sampler.done.set()
        sampler.join()
        (args.evidence / "run.json").write_text(json.dumps({
            "schema": 1, "status": status, "reason": reason,
            "session_id": manifest["session_id"], "clock_ticks": os.sysconf("SC_CLK_TCK"),
            **clocks, "end_usec": usec(), "end_boot_usec": usec(time.CLOCK_BOOTTIME),
            "blocks": driver.blocks if driver else [],
        }, indent=1) + "\n")
    print(json.dumps({"status": status, "reason": reason}))
    return status != "complete"


if __name__ == "__main__":
    raise SystemExit(main())
