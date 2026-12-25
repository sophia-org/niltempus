"""Synthetic soak evidence. No session, device or component runs here."""

import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import journal
from records import CLIENT, HOST, InvalidEvidence, decode, read
import soak
import verify_soak

OFFSET = 7_000_000  # Boot clock ahead of the monotonic clock.
START = 100_000_000


def budgets():
    return {**verify_soak.load_budgets(HERE / "soak_budgets.json"),
            "blocks": 2, "warmup_usec": 10_000_000, "interaction_usec": 40_000_000, "idle_usec": 20_000_000}


def words(record, /, **fields):
    return " ".join([record, "schema=1", *(f"{k}={v}" for k, v in fields.items())])


def soak_run(limits):
    """(rows [(boot usec, text)], run, steps, samples, Lom lines) of a passing soak."""
    rows, steps, blocks, lom = [], [], [], []
    add = lambda usec, text: rows.append((usec + OFFSET, text))
    for slot, (role, revision, gpu) in enumerate((("bar", 13, "direct"),
                                                  ("application_launcher", 10, "denied"))):
        add(1_000_000, words("sophia_shell_component", status="negotiated", slot=slot, role=role,
                             connection_epoch=slot + 1, content_grant_epoch=slot + 1, revision=revision,
                             gpu_mode=gpu))
    state = {"candidate": 0, "revision": 1, "event": 0}
    active, shown = {1: 0, 2: 0}, {}

    def publish(when):
        for output in (1, 2):
            for slot in range(3):
                add(when, words("sophia_shell_indicator_state", connection_epoch=1,
                                indicator_generation=state["revision"], output=output,
                                indicator=3 * output + slot, action=10 * output + slot, slot=slot,
                                state_bits=int(slot == active[output]), entries=6))

    def frame(when, output, epoch=1):
        state["candidate"] += 1
        n = state["candidate"]
        sizes = dict(staging_bytes=0, resident_bytes=9600, retiring_bytes=0, backing_bytes=9600)
        add(when - 9000, words("sophia_shell_native_binding", connection_epoch=epoch,
                               content_grant_epoch=epoch, output=output, candidate_generation=n,
                               native_owner=1, native_frame=n, head=output, target_generation=1, heads=1,
                               mode_refresh_millihz=60000))
        add(when, words("sophia_shell_native_completion", output=output, native_owner=1, native_frame=n,
                        heads=1, monotonic_usec=when, timestamp_source="kernel",
                        missing_kernel_timestamp=0, drm_timestamp_monotonic=1))
        add(when, words("sophia_live_shell_content", status="presented", output=output,
                        candidate_generation=n, presentation_epoch=n, **sizes,
                        connection_epoch=epoch, content_grant_epoch=epoch))
        if epoch == 1:
            shown[output] = n
            lom.append(f"lom_panel_candidate schema=2 status=presented connection_epoch=1 "
                       f"content_grant_epoch=1 output={output} candidate_generation={n} "
                       f"presentation_epoch={n} indicator_generation={state['revision']} width=100 "
                       f"height=24 bytes=9600 checksum=unavailable raster_source=rendered")

    def click(when, output):
        slot = (active[output] + 1) % 3
        steps.append({"usec": when, "kind": "click", "output": output, "slot": slot})
        state["event"] += 1
        event, action = state["event"], 10 * output + slot
        same = dict(connection_epoch=1, content_grant_epoch=1, event_id=event, output=output,
                    candidate_generation=shown[output], presentation_epoch=shown[output],
                    target_id=slot + 1, target_generation=1, action=action)
        for status, delay, disposition in (("issued", 5000, 0), ("acknowledged", 7000, 1)):
            add(when + delay, words("sophia_shell_action_receipt", status=status, **same,
                                    monotonic_usec=when + delay, disposition=disposition))
        add(when + 7000, words("sophia_shell_action_cause", connection_epoch=1, event_id=event,
                               output=output, action=action, activation_serial=event,
                               policy_connection_epoch=1, admission="Admitted"))
        state["revision"] += 1
        active[output] = slot
        add(when + 8000, words("sophia_shell_action_policy", policy_connection_epoch=1,
                               activation_serial=event, action=action, transaction=event,
                               request_id=event, indicator_generation=state["revision"],
                               outcome="Committed"))
        publish(when + 8000)
        frame(when + 45_000, output)

    publish(2_000_000)
    for output in (1, 2):
        frame(START - 500_000, output)
    for output in (1, 2):
        frame(START - limits["workload_warmup_usec"], output)
    at, count = START, 0
    for kind in ["workload", "warmup"] + ["interaction", "idle"] * limits["blocks"]:
        if kind != "idle":
            count = 0
        length = limits[kind + "_usec"]
        every = {"workload": verify_soak.workload_interval(limits),
                 "interaction": limits["action_interval_usec"]}.get(kind)
        for tick in range(0, length, 500_000):
            if every and tick % every == 0:
                output = 1 + count % 2
                click(at + tick, output)
                if kind == "interaction" and count % limits["launcher_every"] == limits["launcher_every"] - 1:
                    opened = at + tick + 500_000
                    steps.append({"usec": opened, "kind": "launcher", "output": output, "slot": None})
                    for delay, status in ((10_000, "open_requested"), (11_000, "open_sent"),
                                          (60_000, "open_presented")):
                        add(opened + delay, words("sophia_native_launcher", status=status,
                                                  output=output, opening=1))
                    frame(opened + 60_000, output, epoch=2)
                count += 1
            for output in (1, 2) if tick % 1_000_000 == 0 else ():
                frame(at + tick + 900_000, output)
        if kind != "warmup":
            blocks.append({"kind": kind, "start": at, "end": at + length})
        at += length
    for output in (1, 2):
        frame(at + 900_000, output)
    for slot in (0, 1):
        add(at + 5_000_000, words("sophia_shell_component", status="process_exited", slot=slot,
                                  connection_epoch=slot + 1, exit="signal"))
    add(at + 6_000_000, words("sophia_shell_components_shutdown", status="quiescent"))
    add(at + 6_100_000, words("sophia_live_session_quiescence", status="complete", reason="logout_complete"))
    samples = [{"usec": when, "name": name, "pid": 10 + i, "start": 5, "rss_kib": 1000, "threads": 1,
                "cpu_ticks": when // 10_000_000, "switches": when // 1_000_000}
               for i, name in enumerate(limits["rss_growth_kib"])
               for when in range(START - 5_000_000, at + 1_000_000, 5_000_000)]
    first = 500_000
    add(first, words("sophia_live_session_startup"))
    run = {"status": "complete", "reason": None, "session_id": "s", "clock_ticks": 100, "blocks": blocks,
           "output_widths": [100, 100],
           "start_usec": 3_000_000, "start_boot_usec": 3_000_000 + OFFSET,
           "end_usec": at, "end_boot_usec": at + OFFSET}
    rows.sort(key=lambda row: row[0])
    return rows, run, steps, samples, lom


def lines(rows):
    return [f"{n}\t0\t{boot // 1000}\t{text}" for n, (boot, text) in enumerate(rows, 1)]


def number(value):
    out = bytearray()
    while value >= 128:
        out.append(value & 127 | 128)
        value >>= 7
    return bytes([*out, value])


def segment(entries):
    """Encode [(tag, sequence, boot msec, text or field values)] as Sophia does."""
    out = b""
    for tag, sequence, boot, body in entries:
        body = body.encode() if tag == 0x10 else b"".join(map(number, body))
        out += bytes([tag]) + b"".join(map(number, (len(body), sequence, 5, boot))) + body
    return out


class SoakTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.limits = budgets()
        cls.good = soak_run(cls.limits)

    def setUp(self):
        self.rows, self.run_file, self.steps, self.samples, self.lom = copy.deepcopy(self.good)
        self.health = {"recording": "stopped", "discarded": "0", "storage_errors": "0"}
        self.outcome = {"status": "exited", "exit_status": "0"}

    def verify(self, client=False):
        with tempfile.NamedTemporaryFile("w") as log:
            log.write("\n".join(["some application text", *self.lom]) + "\n")
            log.flush()
            return verify_soak.verify(verify_soak.Evidence(lines(self.rows)), self.health, self.outcome,
                                      self.run_file, self.steps, self.samples, self.limits,
                                      log.name if client else None)

    def edit(self, match, old, new, which=0):
        found = [i for i, (_, text) in enumerate(self.rows) if match in text]
        boot, text = self.rows[found[which]]
        self.assertIn(old, text)
        self.rows[found[which]] = boot, text.replace(old, new)

    def refuse(self, reason):
        with self.assertRaisesRegex(InvalidEvidence, reason):
            self.verify()

    def test_complete_soak_passes_and_names_what_it_cannot_show(self):
        result = self.verify()
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["outputs"]["1"]["ack"]["count"], 40)
        self.assertEqual([result["workload"]["outputs"][o]["ack"]["count"] for o in "12"], [20, 20])
        self.assertEqual(result["outputs"]["1"]["ack"]["max_usec"], 2000)
        self.assertIn("no Lom frame rows", result["unresolved"][0])
        opened = {s["output"] for s in self.steps if s["kind"] == "launcher"}
        self.assertEqual(opened, {1, 2})

    def test_lom_rows_are_reported_but_never_scored(self):
        native = self.verify(client=True)["outputs"]["1"]["client_linked_native"]
        self.assertEqual((native["scored"], native["count"], native["max_usec"], native["within_budget"]),
                         (False, 40, 40_000, True))
        self.lom = [re.sub("indicator_generation=[0-9]+", "indicator_generation=1", line) for line in self.lom]
        result = self.verify(client=True)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["outputs"]["1"]["client_linked_native"]["clicks_without_frame"], 40)
        self.assertIn("only Lom states it", result["unresolved"][0])

    def test_lom_cannot_claim_a_frame_the_host_did_not_present(self):
        self.lom[3] = self.lom[3].replace("presentation_epoch=", "presentation_epoch=9")
        with self.assertRaisesRegex(InvalidEvidence, "did not present"):
            self.verify(client=True)

    def test_click_failures(self):
        for match, old, new, reason in (
                ("status=acknowledged", "disposition=1", "disposition=2", "acknowledged exactly"),
                ("action_cause", "Admitted", "Duplicate", "not admitted"),
                ("action_policy", "Committed", "TimedOut", "no committed policy"),
                ("status=issued", "output=1", "output=2", "no action of its own")):
            with self.subTest(match):
                self.setUp()
                self.edit(match, old, new)
                self.refuse(reason)

    def test_missing_and_extra_clicks_fail(self):
        self.rows = [r for r in self.rows if not ("action_receipt" in r[1] and " event_id=7 " in r[1])]
        self.refuse("differ from scripted clicks")
        self.setUp()
        self.steps.pop(3)
        self.refuse("differ from scripted clicks")

    def test_slow_ack_fails(self):
        when = self.steps[0]["usec"]
        self.edit("status=acknowledged", f"monotonic_usec={when + 7000}", f"monotonic_usec={when + 200_000}")
        self.refuse("ACK latency budget")

    def test_unchanged_workspace_fails(self):
        self.edit("indicator_state schema=1 connection_epoch=1 indicator_generation=1 output=1",
                  "slot=1 state_bits=0", "slot=1 state_bits=1", which=1)
        self.refuse("did not change the workspace")

    def test_component_failures(self):
        cases = (("role=bar", "revision=13", "revision=6", "another revision"),
                 ("role=application_launcher", "gpu_mode=denied", "gpu_mode=direct", "GPU permission"),
                 ("components_shutdown", "quiescent", "retained", "quiescent"))
        for match, old, new, reason in cases:
            with self.subTest(match):
                self.setUp()
                self.edit(match, old, new)
                self.refuse(reason)
        self.setUp()
        self.rows.insert(200, (self.rows[200][0], words("sophia_shell_component", status="catalog_failed")))
        self.refuse("catalog_failed")

    def test_stalled_panel_and_failed_launcher_fail(self):
        middle = self.run_file["blocks"][2]["start"]
        self.rows = [r for r in self.rows if not (
            "native_completion schema=1 output=2" in r[1]
            and middle < r[0] - OFFSET < middle + 5_000_000)]
        self.refuse("stopped updating")
        self.setUp()
        self.edit("open_presented", "open_presented", "open_dropped")
        self.refuse("launcher did not open")

    def test_storage_growth_and_the_four_slot_ceiling(self):
        def hold(size, block):
            end = self.run_file["blocks"][block]["end"]
            last = [t for u, t in self.rows if "status=presented output=1" in t and u - OFFSET < end
                    and "content_grant_epoch=1" in t][-1]
            self.edit(last, "bytes=9600", f"bytes={size}")

        hold(9601, 3)
        self.refuse("bar owned_bytes grew after warmup")
        self.setUp()
        hold(4 * 9600, 0)  # Exactly four panel buffers, reached while warming up.
        self.assertEqual(self.verify()["storage_peaks_by_block"]["bar_byte_bound"], 4 * 9600)
        self.setUp()
        hold(4 * 9600 + 1, 0)
        self.refuse("outside its panel slots")

    def test_short_workload_needs_twenty_changes_on_each_output(self):
        self.run_file["blocks"][0]["end"] += 1
        self.refuse("differ from the declared plan")
        self.setUp()
        drop = self.steps.pop(39)["usec"]
        event = next(t for _, t in self.rows if f"monotonic_usec={drop + 5000} " in t)
        event = re.search(r" event_id=\d+ ", event)[0]
        self.rows = [r for r in self.rows if not ("action_receipt" in r[1] and event in r[1])]
        self.refuse("workload click count")

    def test_process_failures(self):
        end = self.run_file["blocks"][-1]["start"]
        for change, reason in ((lambda r: r.update(rss_kib=90_000), "memory grew"),
                               (lambda r: r.update(pid=99), "replaced"),
                               (lambda r: r.update(cpu_ticks=r["usec"] // 1000), "idle CPU"),
                               (lambda r: r.update(switches=r["usec"] // 100), "idle wakeup")):
            with self.subTest(reason):
                self.setUp()
                for row in self.samples:
                    if row["name"] == "lom" and row["usec"] >= end:
                        change(row)
                self.refuse(reason)

    def test_lost_evidence_fails(self):
        self.health["discarded"] = "1"
        self.refuse("lost records")
        self.setUp()
        self.edit("session_quiescence", "logout_complete", "signal")
        self.refuse("did not end by logout")
        self.setUp()
        self.rows.append((self.rows[-1][0], words("sophia_session_record_budget", status="share_spent",
                                                  name="sophia_shell_native_binding")))
        self.refuse("suppressed")
        self.setUp()
        self.rows = [r for r in self.rows if r[0] >= START]
        self.refuse("rotated past the start")
        self.setUp()
        self.run_file.update(status="aborted", reason="tty4 is not in the foreground")
        self.refuse("driver did not finish")

    def test_the_driver_stays_for_a_frame_after_the_last_block(self):
        limits, now = budgets(), [START]
        homes = []
        device = mock.Mock()
        driver = soak.Driver(None, limits, device, None, mock.Mock())
        driver.calibrate = lambda: None
        device.move.side_effect = lambda dx, dy: homes.append((now[0], dx, dy))

        def interact(start, end, *_):
            self.assertEqual(driver.position, (0, 0))
            driver.position = (2564, 12)
            now[0] = end

        driver.interact = interact
        driver.wait = lambda until: now.__setitem__(0, max(now[0], until))
        with mock.patch.object(soak, "usec", lambda: now[0]):
            driver.run()
        self.assertEqual(homes, [(block["start"], -20000, -20000)
                                 for block in driver.blocks if block["kind"] != "idle"])
        self.assertEqual(driver.blocks[-1]["kind"], "idle")
        self.assertGreaterEqual(now[0], driver.blocks[-1]["end"] + limits["panel_gap_max_usec"])

    def test_only_the_teardown_unlock_agent_record_is_accepted(self):
        lock = lambda status: words("sophia_live_session_lock", status=status)
        failed, logout = lock("authenticator_failed"), next(
            i for i, (_, text) in enumerate(self.rows) if "logout_complete" in text)
        when = self.rows[logout][0]
        self.rows.insert(logout + 1, (when, failed))
        self.verify()
        for at, extra, reason in ((logout, failed, "unlock agent failed"),  # Before the logout, in the same millisecond.
                                  (logout + 2, failed, "after logout"),
                                  (logout + 2, lock("authenticator_ready"), "after logout"),
                                  (logout + 2, lock("locked"), "after logout")):
            with self.subTest(at=at, extra=extra):
                self.setUp()
                self.rows.insert(logout + 1, (when, failed))
                self.rows.insert(at, (when, extra))
                self.refuse(reason)

    def test_lock_and_sleep_fail(self):
        self.rows.append((START + OFFSET + 5, words("sophia_live_session_lock", status="locked")))
        self.rows.sort(key=lambda row: row[0])
        self.refuse("locked")
        self.setUp()
        self.rows.insert(0, (OFFSET, words("sophia_live_session_lock", status="authenticator_ready")))
        self.verify()
        self.setUp()
        self.run_file["end_boot_usec"] += 60_000_000
        self.refuse("slept")

    def test_sweep_finds_button_centres(self):
        states = [{"output": o, "action": 10 * o + s, "slot": s} for o in (1, 2) for s in (0, 1)]
        clicks = [(i * 1000, i // 6, 4 + 8 * (i % 6)) for i in range(12)]
        receipts = [{"status": "issued", "monotonic_usec": when + 5, "output": origin + 1,
                     "action": 10 * (origin + 1) + (x > 24)} for when, origin, x in clicks if x < 44]
        outputs, slots = soak.slots_from_sweep(clicks, receipts, states)
        self.assertEqual((outputs, slots), ({0: 1, 1: 2}, {1: {0: 12, 1: 32}, 2: {0: 12, 1: 32}}))
        receipts[0]["action"] = 99
        with self.assertRaises(InvalidEvidence):
            soak.slots_from_sweep(clicks, receipts, states)

    def test_process_sample_reads_this_process(self):
        import os
        row = soak.sample("self", os.getpid())
        self.assertGreater(row["rss_kib"], 0)
        self.assertGreater(row["switches"], 0)

    def test_guard_accepts_only_the_unlocked_session_on_the_test_terminal(self):
        import os
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch)
            (path / "events-format").write_bytes(b"sophia-events-v1\n")
            newest = path / "events.0.v1"
            newest.write_bytes(segment(JournalTests.ROWS))
            manifest = {"owner_pid": os.getpid(), "owner_start_ticks": 7,
                        "owner_boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip()}
            write = lambda **change: (path / "manifest").write_text(
                "".join(f"{k}={v}\n" for k, v in {**manifest, **change}.items()))
            fields = ["S", "1", "1", "1", str(os.makedev(4, 4))] + ["0"] * 14 + ["7"]
            with mock.patch.object(soak, "stat_fields", lambda pid: fields):
                write()
                guard = soak.Guard(path, "tty4")
                self.addCleanup(guard.close)
                guard.check()
                for vt, change in (("tty7", {}), ("pts/3", {}), ("tty4", {"owner_boot": "other"}),
                                   ("tty4", {"owner_start_ticks": 8})):
                    write(**change)
                    with self.assertRaises(InvalidEvidence):
                        soak.Guard(path, vt)
                write()
                # The lock row arrives across a rotation, in the renamed segment.
                with newest.open("ab") as out:
                    out.write(segment([(0x10, 900, 9, "sophia_live_session_lock schema=1 status=locking")]))
                newest.rename(path / "events.1.v1")
                newest.write_bytes(segment([(0x10, 901, 9, "sophia_live_session_startup schema=1")]))
                with self.assertRaisesRegex(InvalidEvidence, "session locked"):
                    guard.check()
                guard.check()  # Only new rows are read; the driver has already stopped.
                with self.assertRaisesRegex(InvalidEvidence, "has locked"):
                    soak.Guard(path, "tty4")

    def test_a_refused_guard_sends_no_input(self):
        device = mock.Mock()
        guard = mock.Mock()
        guard.check.side_effect = InvalidEvidence("the session locked")
        driver = soak.Driver(mock.Mock(output=[(0, 0, 100)]), self.limits, device, mock.Mock(), guard)
        driver.origins, driver.slots = {1: (0, 0, 100)}, {1: {0: 12, 1: 30}}
        for call in (driver.home, lambda: driver.click(1, 0), driver.calibrate):
            with self.assertRaises(InvalidEvidence):
                call()
        self.assertEqual(device.method_calls, [])

    def test_budget_file_is_strict(self):
        for change in (lambda b: b.pop("blocks"), lambda b: b.update(extra=1),
                       lambda b: b.update(launcher_every=10), lambda b: b["rss_growth_kib"].pop("lom"),
                       lambda b: b.update(panel_slots=0)):
            value = json.loads((HERE / "soak_budgets.json").read_text())
            change(value)
            with tempfile.NamedTemporaryFile("w") as out:
                json.dump(value, out)
                out.flush()
                with self.assertRaises(InvalidEvidence):
                    verify_soak.load_budgets(out.name)


class JournalTests(unittest.TestCase):
    ROWS = [(0x10, 1, 9, "sophia_live_session_startup schema=1"),
            (0x11, 2, 9, [1, 2, 3, 4, 5, 6, 7, 8, 1, 59940]),
            (0x12, 300, 9, [3, 5, 6, 1, 467547158665, 1, 0, 1]),
            (0x14, 301, 9, [3, 4, 11, 0, 9600, 0, 9600, 1, 2])]

    def directory(self, *segments):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        path = Path(scratch.name)
        (path / "events-format").write_bytes(b"sophia-events-v1\n")
        for index, data in enumerate(segments):
            (path / f"events.{index}.v1").write_bytes(data)
        return path

    def test_binary_rows_become_the_host_records(self):
        path = self.directory(segment(self.ROWS[2:]), segment(self.ROWS[:2]))
        self.assertEqual([line.split("\t")[0] for line in journal.lines(path)], ["1", "2", "300", "301"])
        host = read(path, HOST)
        self.assertEqual(host["sophia_shell_native_binding"][0]["mode_refresh_millihz"], 59940)
        done = host["sophia_shell_native_completion"][0]
        self.assertEqual((done["timestamp_source"], done["drm_timestamp_monotonic"]), ("kernel", "1"))

    def test_damage_is_refused_and_only_a_live_tail_may_be_partial(self):
        whole = segment(self.ROWS)
        cut = self.directory(whole[:-1])
        with self.assertRaisesRegex(InvalidEvidence, "inside a record"):
            journal.lines(cut)
        self.assertEqual(len(journal.lines(cut, live=True)), 3)
        for data in (b"\x20" + whole, segment(self.ROWS[::-1]), segment([(0x12, 1, 1, [1] * 9)])):
            with self.assertRaises(InvalidEvidence):
                journal.lines(self.directory(data))

    def test_lom_rows_with_and_without_a_checksum(self):
        base = ("lom_panel_candidate schema={} status=presented connection_epoch=1 content_grant_epoch=1 "
                "output=2 candidate_generation=2 presentation_epoch=4 indicator_generation=2 width=1280 "
                "height=24 bytes=122880 checksum={}")
        for schema, checksum in ((2, "unavailable"), (1, "0123456789abcdef")):
            decode(base.format(schema, checksum), CLIENT)
            decode(base.format(schema, checksum) + " raster_source=reused", CLIENT)
        for schema, checksum in ((1, "unavailable"), (2, "0123456789abcdef")):
            with self.assertRaises(InvalidEvidence):
                decode(base.format(schema, checksum), CLIENT)

    def test_output_hook_waits_for_the_supervisor(self):
        # A script file, as in the real launch: `bash -c` can skip BASH_ENV under ssh.
        script = self.directory() / "inner.sh"
        script.write_text('echo "${SOPHIA_UNTRUSTED_SESSION_OUTPUT_LOG:-none} ${BASH_ENV:-gone}"\n')
        hook = str(HERE / "keep_component_output.sh")
        for extra, expected in (({}, f"none {hook}"),
                                ({"SOPHIA_DIAGNOSTIC_DIR": "/x"}, "/x/untrusted-session-output.log gone")):
            out = subprocess.run(["bash", str(script)], env={"PATH": "/usr/bin:/bin", "BASH_ENV": hook, **extra},
                                 capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(out, expected)


if __name__ == "__main__":
    unittest.main()
