"""Check that empty workspaces look empty: switch A, B, A on each output and compare colours.

Runs against one already started synthetic session that opted in to capture
(see README). It is untimed and separate from the soak. No picture is kept.
It judges the image Sophia composed, not what a monitor displays.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

import journal
import pixel_summary
from records import InvalidEvidence
import run_session
import soak
from verify import require
from verify_soak import Evidence, load_budgets, verify_clicks

LIMIT_USEC = 120_000_000
RECIPE = "capture"
# Untrusted session output allowed for one capture. It supplies the colours and nothing else.
CONSOLE_LIMIT = 64 * 1024
# Lom's `minimal` theme: panel background, then (fill, bottom line) of a slot.
BACKGROUND = "1c1c1cff"
ACTIVE, INACTIVE = ["2d2d2dff", "6699ccff"], [BACKGROUND, BACKGROUND]
# The sandbox has no writable host path, so the summary returns in the session's output log.
CAPTURE = ('if facts=$("$1" capture "$2" --output /tmp/t081.pam); then '
           'exec /usr/bin/python3 -I -c "$3" /tmp/t081.pam "$4" "$facts" "$5" $6; fi; '
           'echo; echo "t081_pixels $4 refused"')


def capture_command(store_sophia, output, nonce, bar, xs, script=pixel_summary):
    return ["/usr/bin/sh", "-c", CAPTURE, "sh", str(store_sophia), str(output),
            Path(script.__file__).read_text(), nonce, str(bar), " ".join(map(str, xs))]


def console_since(log, start):
    with log.open("rb") as stream:
        stream.seek(start)
        data = stream.read(CONSOLE_LIMIT + 1)
    require(len(data) <= CONSOLE_LIMIT, "too much untrusted output during one capture")
    return data.decode(errors="replace")


def summary_in(text, nonce):
    found = re.findall(rf"^t081_pixels {nonce} (.+)$", text, re.M)
    require(len(found) <= 1, "one capture answered twice")
    require(found != ["refused"], "capture was refused")
    return json.loads(found[0]) if found else None


def verify(captures, widths, bar):
    """`captures` are [{output, active, slots, picture}] in the order taken."""
    require(len(widths) == 2 and [c["output"] for c in captures] == [o for o in sorted(widths) for _ in range(3)],
            "expected three captures on each of two outputs")
    for start in range(0, len(captures), 3):
        shots = captures[start:start + 3]
        a, b, again = (c["active"] for c in shots)
        require(a == again != b, "workspaces were not switched A, B, A")
        pictures = [c["picture"] for c in shots]
        require(len({(p["width"], p["height"], p["output_generation"]) for p in pictures}) == 1,
                "the output changed during the check")
        turns = [int(p["presentation_generation"]) for p in pictures]
        require(turns[0] < turns[1] < turns[2], "a capture repeated an older frame")
        for shot, picture in zip(shots, pictures):
            require(int(picture["output"]) == shot["output"] and picture["width"] == widths[shot["output"]]
                    and picture["height"] > bar, "capture shows another output")
            require(picture["stray"] is None, f"empty workspace is not black: {picture['stray']}")
            require(picture["empty_bar"] == [BACKGROUND], f"bar background is {picture['empty_bar']}")
            require(len(shot["slots"]) >= 2 and shot["active"] in shot["slots"]
                    and picture["slots"] == [ACTIVE if s == shot["active"] else INACTIVE for s in shot["slots"]],
                    f"bar does not show workspace {shot['active']} alone: {picture['slots']}")
    return {"schema": 1, "status": "pass", "captures": len(captures), "scope": "composed image, not a display"}


def switched(evidence, step, budgets):
    """True once two bar frames followed the committed switch.

    A frame drawn just before the switch can still be presented after it. The
    bar's clock redraws every second, so the second frame was drawn after it.
    """
    try:
        click = verify_clicks(evidence, [step], budgets)[0]
    except InvalidEvidence:
        return False  # Not all of its records are written yet.
    issue = click["issue"]
    after = max(r["seq"] for r in evidence.host["sophia_shell_indicator_state"]
                if (r["connection_epoch"], r["indicator_generation"], r["output"])
                == (issue["connection_epoch"], click["revision"], step["output"]))
    return sum(f["status"] == "presented" and f["seq"] > after and f["output"] == step["output"]
               and f["content_grant_epoch"] == issue["content_grant_epoch"] for f in evidence.frames) >= 2


class Check(soak.Driver):
    def __init__(self, args, budgets, device, out, guard, launch):
        super().__init__(args, budgets, device, out, guard)
        self.launch, self.captures, self.deadline = launch, [], soak.usec() + LIMIT_USEC

    def until(self, test, seconds, what):
        end = min(soak.usec() + seconds * 1_000_000, self.deadline)
        while not (result := test()):
            require(soak.usec() < end, f"timed out waiting for {what}")
            self.wait(soak.usec() + 200_000)
        return result

    def picture(self, output, numbers, script=pixel_summary):
        self.guard.check()
        require(soak.usec() < self.deadline, "the check ran out of time")
        log, nonce = self.args.session_dir / "untrusted-session-output.log", secrets.token_hex(8)
        start = log.stat().st_size
        command = capture_command(self.args.store_sophia, output, nonce, self.budgets["bar_height"],
                                  numbers, script)
        subprocess.run([self.args.sophia, "launch", "--socket", self.launch, "--recipe", RECIPE, "--", *command],
                       check=True, stdout=subprocess.DEVNULL, timeout=35)
        return self.until(lambda: summary_in(console_since(log, start), nonce), 15, "a capture")

    def capture(self, output, active):
        slots = sorted(self.slots[output])
        picture = self.picture(output, [self.slots[output][s] for s in slots])
        self.captures.append({"output": output, "active": active, "slots": slots, "picture": picture})

    def run(self):
        self.calibrate()  # Leaves every output on its first workspace.
        for output in sorted(self.slots):
            a, b = sorted(self.slots[output])[:2]
            self.capture(output, a)
            for slot in (b, a):
                self.click(output, slot)
                self.until(lambda: switched(self.evidence(), self.steps[-1], self.budgets), 10, "the switch")
                self.capture(output, slot)
        return verify(self.captures, {o: origin[2] for o, origin in self.origins.items()}, self.budgets["bar_height"])


def main(argv=None, kind=Check, description=__doc__):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--vt", required=True, help="foreground terminal, for example tty4")
    parser.add_argument("--sophia", type=Path, required=True, help="the program the session runs")
    parser.add_argument("--store-sophia", type=Path, required=True, help="the same program in the Nix store")
    parser.add_argument("--evidence", type=Path, required=True, help="new private directory")
    parser.add_argument("--output", action="append", required=True, metavar="X,Y,WIDTH",
                        type=lambda text: tuple(map(int, text.split(","))))
    args = parser.parse_args(argv)
    budgets = load_budgets(Path(__file__).with_name("soak_budgets.json"))
    if len(args.output) != 2 or any(len(o) != 3 for o in args.output):
        parser.error("two --output X,Y,WIDTH are required")
    digests = {hashlib.sha256(p.read_bytes()).hexdigest() for p in (args.sophia, args.store_sophia)}
    if len(digests) != 1 or not args.store_sophia.is_relative_to("/nix/store"):
        parser.error("--store-sophia is not the same program in the Nix store")
    if not Evidence(journal.lines(args.session_dir, live=True)).frames:
        parser.error("no panel frame records; start the session with --frame-history=full")
    owner = int(soak.pairs(args.session_dir / "manifest")["owner_pid"])
    launch = run_session.control_socket(Path(os.environ["XDG_RUNTIME_DIR"]), owner, args.sophia,
                                        "sophia-launch-*/launch.sock")
    os.umask(0o077)
    args.evidence.mkdir(mode=0o700)
    guard, check = soak.Guard(args.session_dir, args.vt), None
    try:
        with (args.evidence / "steps.jsonl").open("x") as out, soak.desktop.Desktop(args.vt) as device:
            time.sleep(2)  # The session has to notice the new device.
            check = kind(args, budgets, device, out, guard, launch)
            result = check.run()
    except (InvalidEvidence, soak.desktop.WrongTerminal, OSError, ValueError, KeyError,
            subprocess.SubprocessError) as error:
        # A failed command's own text holds the whole script, so name only its kind.
        reason = type(error).__name__ if isinstance(error, subprocess.SubprocessError) else str(error)
        result = {"schema": 1, "status": "fail", "reason": reason}
    finally:
        guard.close()
    (args.evidence / "result.json").write_text(
        json.dumps({**result, "shots": check.captures if check else []}, indent=1) + "\n")
    print(json.dumps(result))
    return result["status"] != "pass"


if __name__ == "__main__":
    raise SystemExit(main())
