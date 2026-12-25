"""Cross-check Narthex restart records with the isolated driver's process and input evidence.

Console output can contain client text. Never use it by itself for acceptance.
The release signature, WM schema and separate PAM runner report are checked
outside this phase so another layout can fail independently.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re


def require(value, name):
    if not value:
        raise ValueError(name)
    return value


def one(items, name):
    rows = list(items)
    require(len(rows) == 1, f"{name} count {len(rows)}")
    return rows[0]


def lifecycle(text):
    shell = "sophia_live_metadata_shell schema=1 status="
    broker = "sophia_live_metadata_broker schema=1 status="
    require(not re.search(r"sophia_shell_component |sophia_session_failure |"
                          r"sophia_live_metadata_\w+ .*status=(failed|unavailable|transport_failed)", text),
            "unexpected component or failure")

    def only(pattern):
        return one(re.finditer(pattern + r"(?=\s|$)", text), pattern)

    wm = only("sophia_live_wm schema=4 status=ready adapter=sophia_wm_fs_v1 "
              "socket=session_owned epoch=1 restarts=0")
    require(text.count("sophia_live_wm schema=4 status=ready ") == 1, "WM restarted")
    service = only(broker + r"ready protected=true peer_pid=(\d+) revision=2 transport=9p")
    peer = r" protected=true peer_pid=(\d+) revision=8 connection_epoch="
    initial = only(shell + "ready" + peer + "1")
    restart = only(shell + "proof_restart_triggered visible_presentation=1 retained_pixels=true")
    again = only(shell + "reconnected" + peer + "2")
    require(initial[1] != again[1], "shell pid reused")
    inert = only(shell + "proof_inert_click observed=true activation=false")
    first, second = re.finditer(shell + r"shortcut_admitted action=descriptor_switcher\b", text)
    visible = shell + r"presented candidate_generation=([1-9]\d*) presentation_epoch=([1-9]\d*) output=([12]) visible=true\b"
    before, after = re.finditer(visible, text)
    require(before[3] == after[3] and int(before[2]) < int(after[2]), "presentation epochs")
    surfaces = set(re.findall(broker + r"descriptor_committed surface=(\d+) content=redacted", text[:first.start()]))
    require(len(surfaces) >= 2, "not enough broker descriptors")
    validated = only(broker + r"issuer_validated activation=([1-9]\d*) target=redacted")
    action = only(shell + r"activation_admitted activation=([1-9]\d*) outcome=Admitted target=redacted")
    require(action[1] == validated[1] and text.count(shell + "activation_admitted ") == 1,
            "unexpected activation")
    require("status=focus_committed " not in text[restart.start():action.start()], "stale focus change")
    focus = require(re.compile(r"sophia_live_wm schema=1 status=focus_committed transaction=(\d+) target=surface\b")
                    .search(text, action.end()), "missing focus")
    applied = only(r"sophia_live_session_input_pipeline schema=1 status=focus_applied source=x11-control "
                   r"surface=(\d+) generation=\d+ transaction=" + focus[1])
    require(applied[1] in surfaces, "focus outside broker set")
    clean = only("sophia_live_session_cleanup schema=1 status=clean app_groups=0 frontend_workers=0 namespace=revoked xauthority=removed")
    order = [initial, first, before, restart, again, inert, second, after, validated, action, focus, applied, clean]
    require(all(x.end() <= y.start() for x, y in zip(order, order[1:])), "event order")
    require(max(wm.end(), service.end()) < first.start(), "roles started late")
    for role in (broker, shell):
        require(only(role + "stopped transport=disconnected process=terminated").start() > applied.end(),
                "early role shutdown")
    for head in ("1", "2"):
        done = only("sophia_live_native_head schema=3 status=complete output=" + head)
        require(applied.end() < done.start() < clean.start(), "native head retirement")
    return dict(broker=int(service[1]), peers=[int(initial[1]), int(again[1])],
                output=int(after[3]), surface=int(applied[1]), activation=int(action[1]),
                transaction=int(focus[1]), presentations=[int(before[2]), int(after[2])])


def identities(rows, facts, binaries):
    live = [r for r in rows if r["alive"] is True]
    require(len(live) == 6, "peer inventory")
    wm = None
    for epoch in (1, 2):
        domains = set()
        pids = set()
        for role, binary in [("wm", "hagia"), ("metadata_broker", "sophia"), ("metadata_shell", "narthex")]:
            row = one((r for r in live if r["role"] == role and r["connection_epoch"] == epoch), role)
            require(row["sha256"] == binaries[binary], "unexpected peer executable")
            require(row["pid"] > 0 and re.fullmatch(r"mnt:\[\d+\]", row["mnt"] or ""), "missing identity")
            if role == "wm":
                if wm is None:
                    wm = (row["pid"], row["mnt"])
                require(wm == (row["pid"], row["mnt"]), "WM changed")
            else:
                expected = facts["broker"] if role == "metadata_broker" else facts["peers"][epoch - 1]
                require(row["pid"] == expected, "wrong metadata peer")
            domains.add(row["mnt"])
            pids.add(row["pid"])
        require(len(domains) == len(pids) == 3, "roles share process or mount namespace")
    one((r for r in rows if r["role"] == "metadata_shell" and r["pid"] == facts["peers"][0]
         and r["alive"] is False), "old peer retirement")


def delivery(rows, reads, facts):
    def event(name):
        return one((r for r in rows if r["event"] == name), name)
    begin, observed, end = map(event, ("begin", "observed", "end"))
    shortcut, click = [r for r in rows if r["event"] == "input"]
    require(shortcut["kind"] == "chord" and shortcut["keys"] == ["super", "p"], "wrong shortcut")
    require(click["kind"] == "click" and end["result"] == "pass", "failed switcher click")
    before, after = observed["before"], observed["after"]
    require(before["surface"] != after["surface"] == facts["surface"]
            and before["client"] != after["client"] and after["output"] == str(facts["output"]),
            "wrong focus transition")
    require(all(click["target"][k] == after[k] for k in ("client", "surface")), "wrong target")
    require(begin["uptime"] <= shortcut["uptime"] <= click["uptime"]
            <= observed["uptime"] <= end["uptime"], "driver order")
    receipts = [name for stamp, name in re.findall(r"^t018 ([0-9.]+) (Left|Right|Third)$", reads, re.M)
                if click["uptime"] <= float(stamp) <= end["uptime"]]
    require(receipts == [after["client"]], "missing or ambiguous post-click receipt")


def stale_click(events):
    rows = [e for e in events if e["step"] == "reference.stale-click"]
    click = one((e for e in rows if e["event"] == "input"), "old switcher click")
    stale = one((e for e in rows if e["event"] == "observed"), "stale focus")
    require(click["kind"] == "click" and click["target"] is None
            and stale["before"] == stale["after"], "stale click changed focus")


def installed_profile(root, release_id):
    release = Path("/opt/sophia-niltempus-desktop/releases") / release_id
    argv = json.loads((root / "command.json").read_text())
    profile = root / "desktop.kdl"
    expected = [str(release / "tools/run_sophia_session.sh"), "--", "session", "run"]
    require(argv[1:5] == expected, "unexpected session wrapper")
    for flag, value in [("desktop-profile", profile), ("config", root / "core.kdl"),
                        ("wm-process", release / "target/release/hagia"),
                        ("shell-proof-restart-after-visible", 1)]:
        require([v for v in argv if v.startswith("--" + flag + "=")] == [f"--{flag}={value}"], flag)
    data = profile.read_bytes()
    require(f'executable "{release}/target/release/narthex"' in data.decode(), "wrong shell path")
    require(json.loads((root / "result.json").read_text()) ==
            dict(name="reference", failures=0, exit_status=0), "reference wrapper failed")
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    root = args.reference.resolve(strict=True)
    log = one(root.glob("state/sophia/*-session/untrusted-session-output.log"), "console")
    facts = lifecycle(log.read_text(errors="replace"))
    events = [json.loads(line) for line in (root / "driver.jsonl").read_text().splitlines()]
    require(not any(e.get("result") == "fail" for e in events), "failed driver step")
    candidate = json.loads(args.candidate.read_text())
    profile = installed_profile(root, candidate["release"])
    stale_click(events)
    identities([e for e in events if e["step"] == "reference.identities" and e["event"] == "identity"],
               facts, candidate["binaries"])
    delivery([e for e in events if e["step"] == "reference.reopened-click"],
             (root / "reads").read_text(), facts)
    print(json.dumps(dict(reference=facts, release=candidate["release"], profile=profile)))


if __name__ == "__main__":
    main()
