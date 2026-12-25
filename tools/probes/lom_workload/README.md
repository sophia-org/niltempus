<!-- Provenance: moved from Sophia tools/probes/lom_workload/README.md at 9fcaec782ce4fe9978568c0466ee17a78b3d4571 (Sophia rule 13). -->
# Lom causal workload evidence

This verifier checks the action-latency part of the planned two-output workload.
It also requires the exact final content-shutdown accounting record.
It is **not yet the complete attended gate**: it does not establish measured cadence,
process/GPU memory plateau, session recovery, GPU grant correctness
or healthy process lifetimes. Run those separate checks too. The tty4 launcher
combines these checks with the separate native gate.

The accepted workload shape is 60 seconds with 40 state-changing workspace
actions, 20 per output. Warmup and numerical ACK/native latency limits must be
written to a budget JSON file before the run. No historical numerical approval
was recovered. The checked-in `tools/fixtures/lom_workload_budgets.json` now
declares the candidate defaults: 10-second warmup, ACK p95/max 50/100 ms and
native p95/max 150/300 ms. They are workload gates, not driver guarantees.
The launcher copies and hashes this file before any GPU proof or native launch;
it cannot choose a budget retrospectively. The budget file requires exactly
these positive integer keys:

```text
warmup_usec, duration_usec, actions_per_output, output_count,
ack_p95_usec, ack_max_usec, native_p95_usec, native_max_usec
```

The observation window starts at the first issued action and lasts the declared
60 seconds. Every output must have completed its warmup before that first action
and keep presenting through the end. No clicks belong in warmup. All 40 intended
state-changing actions must complete; missing, rejected, no-op and timed-out
actions fail rather than disappearing from percentiles. Cancellation, stale and
no-op controls belong in their separate acceptance cases. Per-output p95 uses
the nearest-rank estimator, `ceil(0.95 * sample_count)`, and maxima are checked
independently. Timing values are microseconds in the shared monotonic epoch.

```sh
python3 tools/probes/lom_workload/verify.py \
  --host EVIDENCE/session/events.0.log \
  --client EVIDENCE/session/untrusted-session-output.log \
  --budgets EVIDENCE/workload-budgets.json
```

Host records establish issuance and exact validated ACK, actual WM queue serial,
committed policy revision, and native identity/completion. Lom's separate record
names the revision captured by the render job, candidate and presentation epoch.
The join follows those exact identities. It does not use a later snapshot,
queue time, ACK enqueue time or log-arrival timestamp as native completion.
Publication state proves the clicked slot was inactive before the action and
active in the causally committed revision. Identical repeated publication rows
are permitted; contradictory rows for the same identity fail.

Native binding requires complete head coverage of one current owner/frame and
stable targets. All-head completion is separate from Sophia's primary-driven
logical publication. Only exact kernel timestamps qualify for this latency
metric; local out-fence/missing-UST observation fallback does not. A missing
converged action result fails even when a later unrelated revision completes.
An unrelated candidate without qualifying all-head timing remains unavailable
and is counted as `unqualified_candidates`; it cannot supply a timing sample.
This matters when logical primary publication precedes a lagging mirror sibling,
including during final quiescence. It does not excuse any missing action result
or establish complete candidate/teardown settlement. Host evidence
cannot be supplied through the untrusted client log.

Run the synthetic transcript and real-command controls without any display:

```sh
python3 -B -m unittest discover -s tools/probes/lom_workload/tests -v
```

They are also registered in `tools/check_lom_gpu_content_proof_verifiers.sh`.
Fixtures do not run Session, Lom, WM, a GPU worker or native scanout. Passing them
establishes verifier behavior against the given transcript, not native latency.

## Native mode qualification

Each owned candidate binding includes `mode_refresh_millihz` from the current
native head render target. The verifier requires every head, including mirror
siblings, to have a stable mode of at least 60 Hz. Missing, zero, overflowing,
duplicate or changing refresh evidence fails; no 60 Hz default is supplied.
The report retains each head's selected mode rate. This is mode qualification,
not measured rendering cadence, VRR minimum cadence or a driver-health claim.
Kernel completion latency, process health and teardown remain separate checks.

## Final content accounting

Exactly one host shutdown record must follow the full workload and every
qualifying native completion, name the same connection/grant, confirm current
renderer workers joined and report zero for every actual owned store, byte,
input and response credit. The `quiescent` label alone is insufficient. Missing,
duplicate, malformed or mismatched fields fail; no empty default is supplied.
The reported settled-candidate count may be nonzero: these were disconnected
obligations resolved after rendering ended, not newly presented frames.

This validates the final protocol/storage snapshot emitted by Session, not
process RSS, global historical worker reclamation or GPU residency. It does not
replace the native gate's normal exit, cleanup, fatal/restart and recovery checks.

## In-run protocol storage

The existing bounded five-second owner-loop sampler observes actual content
stores and aggregate input/output charges without collecting owners or draining
responses. It records the actual immutable negotiated ceilings alongside each
sample. Workload verification requires samples bracketing the entire window,
no gap over six seconds and no grant or limit change.

For this one-panel-per-output workload the declared ceiling is two resource
slots per output (four total), with storage/backing bounded by twice the sum of
the exact panel pixel sizes. Allocations, candidates, permits, demands and
transport inventory have explicit numeric ceilings, also subject to negotiated
limits. Resource-ID population must not grow past its observed warmup high-water
mark. The report retains every inventory high-water and the bounds used. Final
shutdown still requires zero, including retiring owners and reserved credits.

These are sampled protocol/storage bounds and warmed ID stability, not proof
against every between-sample excursion or arbitrary-duration leak. Existing
production admission enforces its negotiated bounds continuously. Real retained
cache/consumer coverage in the separate 1000-cycle tests is not replaced by
these observations, and neither evidence class establishes process or GPU
memory residency.

## Installed two-component soak

`run.sh RELEASE_DIR NEW_EVIDENCE_DIR` runs one installed session (Lom bar and
Bemenu launcher on two outputs) on the isolated tty4 login that
`tools/native_vt4` opens. Never start it from a desktop. It:

1. checks the release directory, its owner and its `SHA256SUMS`, and that tty4 is
   the active login of this user;
2. starts the release's own login entry with `--frame-history=full`, and finds
   the session record by process ancestry, release commit and binary hash;
3. runs `soak.py`: 10 seconds of warmup, 60 seconds with 40 clicks (20 for each
   output), 60 seconds of warmup, then three blocks of 400 seconds of
   interaction and 200 seconds idle;
4. logs out with `sophia msg session logout`, over the admin socket whose server
   the kernel reports to be this session's own `sophia` process. The reply must be
   `completed`. A lost reply is accepted only if the session then exits 0 and its
   journal records a completed logout;
5. runs `verify_soak.py` on the ended session.

It takes about 34 minutes, so give the runner a bound of 2400 seconds. The exit
status is 0 only for a pass. The evidence directory gets `session.json`,
`soak/` and `verdict.json`; the journal stays in the session directory named in
`session.json`. It never signals the session. If the logout fails, the run
fails and the runner clears tty4.

Before every input, `soak.py` checks that tty4 is in the foreground, that the same
session still owns it, and that it has never locked. A change in the instant
between that check and the event cannot be excluded. Nobody else may use the
pointer or keyboard during the run, and only synthetic content may be shown: the
kept output file holds whatever applications print.

The limits in `soak_budgets.json` are the approved candidates. The driver copies
the file into the evidence before it sends any input.

Only Sophia's journal and the driver's process samples decide the result. Every
click must change the workspace and is followed through ACK, admission, commit
and published state. Other checks cover launcher opening, bar liveness by
qualified native completions, memory growth, idle CPU and wakeups, restarts,
locks, suspend and lost records.

The bar may own four panel buffers, which is twice the bytes of the two panels,
and neither component may own more than in the first block that used it. Sophia
records byte totals whenever a frame is shown, not a slot count, so four slots
follows from the byte limit and full-size panels.

Click to native result is reported as `client_linked_native` and never scored.
Both of its times come from Sophia, but only Lom states which workspace state a
frame shows. `unresolved` and `not_covered` in the result list the rest. Passing
says nothing about physical input devices.

## Empty workspaces

`empty_workspaces.py` checks that an empty workspace looks empty on both
outputs. On each one it captures workspace A, clicks B on the bar, captures,
clicks A and captures again. Everything below the bar must be black, and only
the active workspace may be highlighted. It is untimed, stops after two minutes
and is not part of the soak.

It needs its own synthetic session with no applications, started with
`--frame-history=full`, its component output kept, and a private core
configuration that permits capture. "Capture session" below starts one. The
core file names the two outputs under test:

```kdl
schema 2
session {
    namespace-policy {
        recipe "capture" profile="observer" developer-launch=#true {
            capture-output "DP-2"
            capture-output "HDMI-A-2"
        }
    }
}
```

The installed profile has no such recipe, so the check fails there; do not add
one. Each picture is reduced to a few colours inside the capture sandbox and is
never saved. The expected colours are those of Lom's `minimal` theme at scale 1.
The result describes the image Sophia composed, not what a monitor displays.

## Calendar

`calendar_popup.py` drives Lom's calendar (Lom t005) in the same kind of
session, with the same `capture` recipe and arguments. It captures once before
any input, so it stops there in a session that does not permit capture. On each
output it opens the calendar from the first and last pixel of the clock, pages
back and forward, and closes it. It then dismisses the calendar by clicking
another workspace's button, which must not switch workspace, and clicks the
same place again, which must.

The two kinds of evidence are kept apart:

* The journal decides the actions. Each click needs one issued receipt for that
  exact target and one matching acknowledgement. An outside click has no record
  of its own, so it is recognised by the one event number it uses up.
* Untrusted session output carries the colours of each capture back, limited to
  64 KiB for one capture. It decides only what the composed image showed.

The calendar must be 340 by 280 at the place Sophia's placement rule gives. For
a clock at the right end of a top bar that is the clock's left side, 5 pixels
from the top, so the calendar covers part of the bar. Positions come from the
layout Lom 2338b8a gives the installed `~/.config/lom/config.kdl` (workspaces and
a `%H:%M:%S` clock only) at scale 1 and widths 1280, 1920 and 2560. Any other
width is refused. Measure again if that profile, its fonts or the header change. It says nothing about displays or physical devices.

## Capture session

`run_captures.py RELEASE_DIR NEW_EVIDENCE_DIR` runs both checks above in one short
session on the isolated tty4 login, with the same release, terminal, identity and
logout checks as the soak. Start it through `tools/native_vt4/prepare.py` with a
bound of 600 seconds. Pin every `*.py` file of this directory, its budgets and
`keep_component_output.sh` as well as the release's `SHA256SUMS`; for example:

```sh
python3 tools/native_vt4/prepare.py RUN 600 --pin RELEASE_DIR/SHA256SUMS --pin ABS/run_captures.py ... \
  -- /usr/bin/python3 -B ABS/run_captures.py RELEASE_DIR ABS/NEW_EVIDENCE_DIR
```

Installed files are only read. The new directory holds a private copy of the
release's profile with the launcher, its catalog, the terminal, the browser and
their shortcuts removed, and a private core file whose only content is the
`capture` recipe for the two enabled outputs. Every other profile line, including
the bar's grants, is unchanged. Session state is private too, in `state`. The
release's own entry supplies the session's flags. Its recipe tool still registers
a default terminal command, as in every session, but nothing here can start it.

The release must also be in `/nix/store`, because the capture sandbox sees only
that and `/usr`. The two checks run one after the other, the second even if the
first finds a fault. `verdict.json` passes only if both pass and the ended session
loaded exactly the two private files, had one bar and no launcher, never locked,
logged out, ended quiescent with a clean cleanup record, and returned the terminal.
Nothing is signalled: if the logout fails, the run fails and the runner cleans up.
