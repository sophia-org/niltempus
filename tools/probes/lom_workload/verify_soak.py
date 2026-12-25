#!/usr/bin/env python3
"""Judge one two-component soak from the ended session's journal.

Only host journal records and the driver's process samples decide the result.
Exit 0 means every scored check passed; `unresolved` still names what they
cannot establish.
"""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import statistics

import journal
from records import CLIENT, HOST, InvalidEvidence, decode
from verify import exactly_one, index, key, require, unique_json_object

ROLES = {"bar": "bar_revision", "application_launcher": "launcher_revision"}
# A suppressed record of these kinds would make a count or a join incomplete.
NEEDED = {"sophia_live_shell_content", "sophia_shell_component", "sophia_native_launcher",
          "sophia_live_session_lock", "sophia_live_resource_sample", *HOST}
NOT_COVERED = [
    "storage between panel frames (byte counts exist only when a frame is shown)",
    "launcher dismissal and focus return", "calendar", "overview and window navigation",
    "component replacement and rollback", "GPU memory", "pixels and visual appearance",
    "physical input devices (all input here is virtual)",
]


def load_budgets(path):
    value = json.loads(Path(path).read_text(), object_pairs_hook=unique_json_object)
    shape = json.loads(Path(__file__).with_name("soak_budgets.json").read_text())

    def check(value, shape):
        if isinstance(shape, dict):
            require(isinstance(value, dict) and value.keys() == shape.keys(),
                    "missing or unknown soak budget")
            for name in shape:
                check(value[name], shape[name])
        else:
            require(type(value) is int and value > 0, "invalid soak budget")

    check(value, shape)
    require(value["launcher_every"] % 2, "an even launcher period would use one output only")
    return value


def workload_interval(budgets):
    return budgets["workload_usec"] // (budgets["output_count"] * budgets["workload_actions_per_output"])


class Evidence:
    """Journal rows, each with its write sequence and boot-clock stamp."""

    def __init__(self, lines):
        self.host = {name: [] for name in HOST}
        self.rows = defaultdict(list)
        self.first_boot_usec = int(lines[0].split("\t")[2]) * 1000
        for line in lines:
            sequence, _, boot, text = line.split("\t", 3)
            stamp = {"seq": int(sequence), "boot_usec": int(boot) * 1000}
            record = decode(text, HOST)
            if record:
                self.host[record[0]].append({**record[1], **stamp})
                continue
            name, *words = text.split()
            fields = dict(word.split("=", 1) for word in words if "=" in word)
            self.rows[name].append({**fields, **stamp})
        self.frames = [{k: int(v) if k != "status" else v for k, v in row.items()}
                       for row in self.rows["sophia_live_shell_content"]
                       if row.get("status") in ("prepared", "presented")]


def spread(values, p95_limit, limit, label):
    ordered = sorted(values)
    p95 = ordered[math.ceil(len(ordered) * 0.95) - 1]
    require(p95 <= p95_limit and ordered[-1] <= limit, f"{label} latency budget exceeded")
    return {"count": len(ordered), "p50_usec": ordered[math.ceil(len(ordered) * 0.5) - 1],
            "p95_usec": p95, "p99_usec": ordered[math.ceil(len(ordered) * 0.99) - 1],
            "max_usec": ordered[-1]}


def verify_clicks(evidence, steps, budgets):
    """Match every scripted click to one acknowledged, committed switch."""
    clicks = [step for step in steps if step["kind"] == "click"]
    require(clicks, "no scripted clicks")
    receipts = evidence.host["sophia_shell_action_receipt"]
    first, last = clicks[0]["usec"], clicks[-1]["usec"] + budgets["action_interval_usec"]
    issued = sorted((r for r in receipts if r["status"] == "issued"
                     and first <= r["monotonic_usec"] < last), key=lambda r: r["monotonic_usec"])
    require(len(issued) == len(clicks), "issued actions differ from scripted clicks")
    names = "connection_epoch event_id"
    acks = index([r for r in receipts if r["status"] == "acknowledged"], names, "validated ACK")
    causes = index(evidence.host["sophia_shell_action_cause"], names, "WM admission")
    policies = index(evidence.host["sophia_shell_action_policy"],
                     "policy_connection_epoch activation_serial", "policy outcome")
    states = defaultdict(list)
    for row in evidence.host["sophia_shell_indicator_state"]:
        states[row["connection_epoch"], row["indicator_generation"],
               row["output"], row["slot"]].append(row)
    joined = []
    for position, (step, issue) in enumerate(zip(clicks, issued)):
        end = clicks[position + 1]["usec"] if position + 1 < len(clicks) else last
        require(step["usec"] <= issue["monotonic_usec"] < end and issue["output"] == step["output"],
                "scripted click has no action of its own")
        ack, cause = acks.get(key(issue, names)), causes.get(key(issue, names))
        same = set(issue) - {"status", "disposition", "monotonic_usec", "seq", "boot_usec"}
        require(ack and ack["disposition"] == "1" and all(ack[f] == issue[f] for f in same)
                and ack["monotonic_usec"] >= issue["monotonic_usec"], "click was not acknowledged exactly")
        require(cause and cause["admission"] == "Admitted" and cause["action"] == issue["action"]
                and cause["output"] == issue["output"], "click was not admitted to the WM")
        policy = policies.get(key(cause, "policy_connection_epoch activation_serial"))
        require(policy and policy["outcome"] == "Committed" and policy["action"] == issue["action"],
                "click has no committed policy outcome")
        revision = policy["indicator_generation"]
        after = states[issue["connection_epoch"], revision, step["output"], step["slot"]]
        require(after and all(r["state_bits"] & 1 and r["action"] == issue["action"] for r in after),
                "clicked workspace did not become active")
        old = [r for (_, _, output, slot), rows in states.items() for r in rows
               if (output, slot) == (step["output"], step["slot"]) and r["seq"] < policy["seq"]]
        require(not old or not max(old, key=lambda r: r["seq"])["state_bits"] & 1,
                "scripted click did not change the workspace")
        joined.append({"step": step, "issue": issue, "cause": cause, "revision": revision,
                       "ack_usec": ack["monotonic_usec"] - issue["monotonic_usec"]})
    return joined


def native_frames(evidence, grant):
    """{(output, candidate): completion usec} with every head retired on a kernel clock."""
    completions = index([{k: v for k, v in r.items() if k not in ("seq", "boot_usec")}
                         for r in evidence.host["sophia_shell_native_completion"]],
                        "native_owner output native_frame", "native completion", repeat=True)
    heads = defaultdict(dict)
    for row in evidence.host["sophia_shell_native_binding"]:
        if key(row, "connection_epoch content_grant_epoch") == grant:
            heads[row["output"], row["candidate_generation"]][row["head"]] = row
    complete, unqualified = {}, 0
    for identity, rows in heads.items():
        rows = list(rows.values())
        frames = {key(row, "native_owner output native_frame heads") for row in rows}
        require(len(frames) == 1 and len(rows) <= rows[0]["heads"], "candidate spans native frames")
        done = completions.get(key(rows[0], "native_owner output native_frame"))
        if (done is None or len(rows) != rows[0]["heads"] or done["heads"] != len(rows)
                or done["timestamp_source"] != "kernel" or done["missing_kernel_timestamp"] != "0"
                or done.get("drm_timestamp_monotonic") != "1"):
            unqualified += 1
        else:
            complete[identity] = done["monotonic_usec"]
    return complete, unqualified


def client_frames(path, evidence, grant):
    """Lom's presented rows as {(output, candidate): indicator revision}.

    The file is untrusted component and application output. A row counts only
    when the host presented that exact candidate in that exact epoch.
    """
    presented = {key(f, "output candidate_generation presentation_epoch") for f in evidence.frames
                 if f["status"] == "presented"
                 and key(f, "connection_epoch content_grant_epoch") == grant}
    frames = {}
    with Path(path).open("rb") as stream:
        for line in stream:
            if not line.startswith(b"lom_panel_candidate "):
                continue
            row = decode(line.decode("ascii").strip(), CLIENT)[1]
            require(key(row, "connection_epoch content_grant_epoch") == grant
                    and key(row, "output candidate_generation presentation_epoch") in presented,
                    "Lom reported a frame the host did not present")
            identity = key(row, "output candidate_generation")
            require(identity not in frames, "Lom reported one frame twice")
            frames[identity] = row["indicator_generation"]
    return frames


def client_linked_latency(mine, complete, frames, budgets):
    """Click to native result for one output's clicks, in order. Never scored.

    Both times are the host's. That the frame shows the committed workspace is
    Lom's statement alone.
    """
    values = []
    for position, click in enumerate(mine):
        limit = mine[position + 1]["revision"] if position + 1 < len(mine) else math.inf
        issued = click["issue"]["monotonic_usec"]
        times = [complete[frame] for frame, revision in frames.items()
                 if frame[0] == click["step"]["output"] and frame in complete
                 and click["revision"] <= revision < limit and complete[frame] >= issued]
        if times:
            values.append(min(times) - issued)
    report = {"scored": False, "clicks_without_frame": len(mine) - len(values)}
    if values:
        report.update(spread(values, math.inf, math.inf, "native"))
        report["within_budget"] = (len(values) == len(mine)
                                   and report["p95_usec"] <= budgets["native_p95_usec"]
                                   and report["max_usec"] <= budgets["native_max_usec"])
    return report


def verify_components(evidence, budgets, start_seq, end_boot, roles=ROLES):
    grants = {}
    for row in evidence.rows["sophia_shell_component"]:
        status = row.get("status", "")
        require(not status.endswith("_failed") and status not in ("start_refused", "start_backoff"),
                f"component reported {status}")
        if status in ("process_exited", "process_retired"):
            require(row["boot_usec"] >= end_boot, "component stopped during the soak")
        if status == "negotiated":
            role = row["role"]
            require(role in roles and role not in grants, "unexpected or restarted component")
            require(int(row["revision"]) == budgets[ROLES[role]], f"{role} negotiated another revision")
            require(row["gpu_mode"] == ("direct" if role == "bar" else "denied"),
                    f"{role} has the wrong GPU permission")
            require(row["seq"] < start_seq, "component negotiated during the soak")
            grants[role] = int(row["connection_epoch"]), int(row["content_grant_epoch"])
    require(set(grants) == set(roles), "not every component was negotiated")
    for row in evidence.rows["sophia_live_shell_content"]:
        require(not row.get("status", "").endswith(("_failed", "_rejected", "_exceeded")),
                f"panel content reported {row.get('status')}")
    require(not evidence.rows["sophia_session_panic"], "the session panicked")
    shutdown = exactly_one(evidence.rows["sophia_shell_components_shutdown"], "component shutdown")
    require(shutdown.get("status") == "quiescent"
            and all(f["seq"] < shutdown["seq"] for f in evidence.frames),
            "components did not end quiescent")
    return grants


def verify_launcher(evidence, steps, offset, budgets):
    rows = evidence.rows["sophia_native_launcher"]
    values = []
    for step in (s for s in steps if s["kind"] == "launcher"):
        begin = step["usec"] + offset - 1000  # Journal stamps are whole milliseconds.
        mine = [r for r in rows if begin <= r["boot_usec"] < begin + budgets["action_interval_usec"]]
        require([r["status"] for r in mine] == ["open_requested", "open_sent", "open_presented"]
                and all(int(r["output"]) == step["output"] for r in mine),
                "launcher did not open once on the chosen output")
        values.append(mine[-1]["boot_usec"] - mine[0]["boot_usec"])
    require(values, "no launcher openings")
    return spread(values, budgets["launcher_open_p95_usec"], budgets["launcher_open_max_usec"], "launcher")


def verify_storage(evidence, grants, blocks, offset, widths, budgets):
    """Bytes held by each component's grant whenever one of its frames was shown.

    The bar may hold `panel_slots` panel buffers, half for each output. Nothing
    may hold more than it did in the first block that used it.
    """
    require(len(widths) == budgets["output_count"], "run does not name every output width")
    bound = budgets["panel_slots"] * sum(widths) * budgets["bar_height"] * 4 // budgets["output_count"]
    report = {"bar_byte_bound": bound}
    for role, grant in grants.items():
        peaks = []
        # Only the bar is used in the 60-second workload, so it warms up there.
        kinds = ("workload", "interaction", "idle") if role == "bar" else ("interaction",)
        for block in (b for b in blocks if b["kind"] in kinds):
            rows = [f for f in evidence.frames if f["status"] == "presented"
                    and key(f, "connection_epoch content_grant_epoch") == grant
                    and block["start"] <= f["boot_usec"] - offset < block["end"]]
            require(rows, f"{role} presented nothing in a block that used it")
            peaks.append({name: max(f[name] for f in rows) for name in
                          ("staging_bytes", "resident_bytes", "retiring_bytes", "backing_bytes")})
            total = max(sum(f[n] for n in ("staging_bytes", "resident_bytes", "retiring_bytes")) for f in rows)
            peaks[-1]["owned_bytes"] = total
            if role == "bar":
                require(0 < total <= bound and 0 < peaks[-1]["backing_bytes"] <= bound,
                        "bar storage is outside its panel slots")
        for name in ("owned_bytes", "backing_bytes"):
            require(max(p[name] for p in peaks) <= peaks[0][name], f"{role} {name} grew after warmup")
        report[role] = peaks
    return report


def verify_processes(samples, blocks, ticks, budgets):
    report = {}
    idle = [b for b in blocks if b["kind"] == "idle"]
    for name in budgets["rss_growth_kib"]:
        rows = [r for r in samples if r["name"] == name]
        require(rows and len({(r["pid"], r["start"]) for r in rows}) == 1, f"{name} was replaced or not sampled")
        times = [r["usec"] for r in rows]
        require(times[0] <= blocks[0]["start"] and times[-1] >= blocks[-1]["end"] - 6_000_000
                and all(b - a <= 6_000_000 for a, b in zip(times, times[1:])), f"{name} samples have a gap")
        rss, cpu, switches = [], 0, 0
        for block in idle:
            inside = [r for r in rows if block["start"] <= r["usec"] < block["end"]]
            require(len(inside) >= 2, f"{name} has no idle samples")
            seconds = (inside[-1]["usec"] - inside[0]["usec"]) / 1e6
            rss.append(int(statistics.median(r["rss_kib"] for r in inside)))
            cpu = max(cpu, (inside[-1]["cpu_ticks"] - inside[0]["cpu_ticks"]) / ticks / seconds * 100)
            # An exiting thread takes its count with it, so this can read low.
            switches = max(switches, (inside[-1]["switches"] - inside[0]["switches"]) / seconds)
        require(rss[-1] - rss[0] <= budgets["rss_growth_kib"][name], f"{name} memory grew")
        require(cpu <= budgets["idle_cpu_percent"][name], f"{name} idle CPU budget exceeded")
        require(switches <= budgets["idle_switches_per_second"][name], f"{name} idle wakeup budget exceeded")
        report[name] = {"idle_rss_kib": rss, "peak_rss_kib": max(r["rss_kib"] for r in rows),
                        "worst_idle_cpu_percent": round(cpu, 2),
                        "worst_idle_switches_per_second": round(switches, 1)}
    return report


def verify_logout(evidence):
    """One completed logout, and no lock or unlock-agent trouble before it."""
    done = [r["seq"] for r in evidence.rows["sophia_live_session_quiescence"]
            if (r.get("status"), r.get("reason")) == ("complete", "logout_complete")]
    require(len(done) == 1, "session did not end by logout")
    locks = evidence.rows["sophia_live_session_lock"]
    require(all(r.get("status") == "authenticator_ready" for r in locks if r["seq"] < done[0]),
            "the session locked or its unlock agent failed")
    # Sophia t380: closing the idle unlock agent during teardown logs one failure.
    require([r.get("status") for r in locks if r["seq"] > done[0]] in ([], ["authenticator_failed"]),
            "unexpected lock record after logout")


def verify_end(evidence, health, outcome):
    """A complete journal of a session that ended normally, by logout."""
    require(health.get("recording") == "stopped" and health.get("discarded") == "0"
            and health.get("storage_errors") == "0", "journal lost records")
    require(outcome.get("status") == "exited" and outcome.get("exit_status") == "0",
            "session did not end normally")
    verify_logout(evidence)
    lost = {r.get("name") for r in evidence.rows["sophia_session_record_budget"]} & NEEDED
    require(not lost, f"journal suppressed {sorted(lost)}")


def verify(evidence, health, outcome, run, steps, samples, budgets, client=None):
    require(run["status"] == "complete", f"driver did not finish: {run['reason']}")
    blocks = run["blocks"]
    require([b["kind"] for b in blocks] == ["workload"] + ["interaction", "idle"] * budgets["blocks"]
            and all(b["end"] - b["start"] == budgets[b["kind"] + "_usec"] for b in blocks),
            "soak blocks differ from the declared plan")
    require(blocks[1]["start"] - blocks[0]["end"] >= budgets["warmup_usec"], "soak warmup was cut short")
    offset = run["start_boot_usec"] - run["start_usec"]
    require(abs(run["end_boot_usec"] - run["end_usec"] - offset) < 1_000_000, "machine slept during the soak")
    start, end = blocks[0]["start"], blocks[-1]["end"]
    verify_end(evidence, health, outcome)
    require(evidence.first_boot_usec <= run["start_boot_usec"], "journal rotated past the start of the soak")
    later = [r["seq"] for rows in evidence.rows.values() for r in rows if r["boot_usec"] - offset >= start]
    require(later, "journal has nothing from the soak")
    grants = verify_components(evidence, budgets, min(later), end + offset)

    joined = verify_clicks(evidence, steps, budgets)
    workload = [j for j in joined if start <= j["step"]["usec"] < blocks[0]["end"]]
    expected = budgets["blocks"] * (budgets["interaction_usec"] // budgets["action_interval_usec"])
    require(len(joined) - len(workload) == expected, "scripted click count differs from the plan")
    require(all(key(j["issue"], "connection_epoch content_grant_epoch") == grants["bar"] for j in joined),
            "click belongs to another grant")
    complete, unqualified = native_frames(evidence, grants["bar"])
    outputs = sorted({j["step"]["output"] for j in joined})
    require(len(outputs) == budgets["output_count"], "wrong output count")
    frames = client_frames(client, evidence, grants["bar"]) if client else {}
    unresolved = ["which workspace state a native frame shows: only Lom states it, so click to native "
                  "result is not scored" if frames else "click to native result: no Lom frame rows were kept"]
    report, short = {}, {}
    for output in outputs:
        acks = [j["ack_usec"] for j in workload if j["step"]["output"] == output]
        require(len(acks) == budgets["workload_actions_per_output"], "workload click count differs from the plan")
        short[str(output)] = {"ack": spread(acks, budgets["ack_p95_usec"], budgets["ack_max_usec"], "ACK")}
        mine = [j for j in joined if j["step"]["output"] == output]
        times = sorted(t for (o, _), t in complete.items() if o == output)
        before = [t for t in times if t <= start]
        inside = [*before[-1:], *(t for t in times if start < t < end), *[t for t in times if t >= end][:1]]
        require(before and before[0] <= start - budgets["workload_warmup_usec"] and inside[-1] >= end,
                f"output {output} frames do not span the warmup and soak")
        gap = max(b - a for a, b in zip(inside, inside[1:]))
        require(gap <= budgets["panel_gap_max_usec"], f"output {output} panel stopped updating")
        report[str(output)] = {
            "ack": spread([j["ack_usec"] for j in mine], budgets["ack_p95_usec"], budgets["ack_max_usec"], "ACK"),
            "client_linked_native": client_linked_latency(mine, complete, frames, budgets) if frames else None,
            "native_frames": len(inside), "longest_panel_gap_usec": gap,
        }
    return {
        "schema": 1, "status": "pass",
        "scope": "two_component_soak_virtual_input", "session_id": run["session_id"],
        "duration_usec": end - start,
        "workload": {"duration_usec": budgets["workload_usec"], "outputs": short}, "outputs": report,
        "launcher_open": verify_launcher(evidence, steps, offset, budgets),
        "storage_peaks_by_block": verify_storage(evidence, grants, blocks, offset, run["output_widths"], budgets),
        "processes": verify_processes(samples, blocks, run["clock_ticks"], budgets),
        "frames_without_qualified_completion": unqualified,
        "budgets": budgets, "unresolved": unresolved, "not_covered": NOT_COVERED,
    }


def pairs(path):
    return dict(line.split("=", 1) for line in Path(path).read_text().splitlines() if "=" in line)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        budgets = load_budgets(args.evidence / "soak_budgets.json")
        run = json.loads((args.evidence / "run.json").read_text())
        require(run["session_id"] == pairs(args.session_dir / "manifest")["session_id"],
                "evidence belongs to another session")
        client = args.session_dir / "untrusted-session-output.log"
        rows = [[json.loads(line) for line in (args.evidence / name).read_text().splitlines()]
                for name in ("steps.jsonl", "processes.jsonl")]
        result = verify(Evidence(journal.lines(args.session_dir)), pairs(args.session_dir / "health"),
                        pairs(args.session_dir / "outcome"), run, *rows, budgets,
                        client if client.exists() else None)
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({"schema": 1, "status": "fail", "reason": str(error) or repr(error)}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
