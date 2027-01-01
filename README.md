# niltempus

My desktop assembled from Sophia, Hagia, Konche and kleis. Konche is the bar and
the application launcher. This
repository holds the flake that builds it, the desktop profile, the session
launchers and the tests and physical gates for this choice of components. It
is also an example for anyone assembling their own desktop. Sophia stays shell
and WM agnostic, and the C and Rust desktop SDKs are separate repositories.

## Building and installing

```sh
nix build .#desktop        # the whole release, as one store path
nix build .#pull-default   # the release with its activation and rollback
```

`nix/release.nix` pins the sources and holds the reviewed hashes of the clients.
The profile is `profiles/desktop.kdl`. [Building and installing](docs/install.md)
covers the release, the profile, installing and rollback.

Conformance tests for Sophia's generic contracts stay in Sophia; tests of this
desktop's components and their combinations live here. Session recipes select
shell components from the desktop profile.

## Documentation

- [Building and installing](docs/install.md), and
  [earlier release records](docs/release-history.md).
- [PureDarwin desktop plan](docs/notes/plans/qv6bqrkv-bring-niltempus-to-puredarwin.md)
  and [why keep the Niltempus components](docs/notes/decisions/ae6xvjl5-keep-the-niltempus-desktop-on-puredarwin.md).
  [Run the two-window demo](docs/notes/plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#run-the-two-window-demo)
  to see Hagia manage two synthetic surfaces in a QEMU window.
- [Operations](docs/operations.md): the installed session's runbook, logs and
  recovery, bound Nim dependencies and prepared physical inputs.
- [Physical runners](docs/physical-runners.md): every attended hardware gate
  and what it requires.
- [Hagia gates](docs/hagia-gates.md) and [Hagia workspaces](docs/hagia-workspaces.md).
- [Narthex reference sheets](docs/narthex-reference-sheets.md).
- [Same-hardware desktop comparison](docs/desktop-comparison.md).
- [Lom content](docs/lom-content.md) (9P transport and scoped proof coverage).
- [Provlita's protected file-export join](docs/provlita-files.md) (device-free
  negotiation and the separate GPU boundary).
- [Quickshell](docs/quickshell.md): the X11 trace probe and panel probe, with
  the old coverage map.
- [E1 descriptor hosts](docs/E1-descriptor-hosts.md): retained coverage of the
  descriptor host modes (a 9P seam for the Narthex half).
- [Output file native](docs/output-file-native.md).

## Inputs and pins

- Sophia's public crates (`sophia-runtime`, `sophia-protocol`) come from
  `https://github.com/sophia-org/sophia.git` at the revision in
  `pins/sophia.toml`. No sibling path is named anywhere.
- `pins/c-desktop-sdk/manifest.json` is Sophia's vendored C SDK manifest at
  that revision; `pins/contracts.sha256` holds the sixteen protocol contract
  digests a client's SDK snapshot must carry.
- `assets/fonts/` holds the pinned test font and its license, copied from
  Sophia at that revision.
- `assets/wallpaper/` holds the source of the desktop background and its origin.
  The build draws it at the exact size of each named output.
- A Bemenu artifact is named only by explicit arguments and environment
  variables; no client checkout path is built in.

`cargo xtask check-pins` checks, offline, that `pins/sophia.toml`, every Cargo
manifest and `Cargo.lock` agree on that one revision and that every copied
file still hashes to its pin. `cargo xtask audit-pins ABSOLUTE-SOPHIA-REPO`
re-derives the copied files and contract digests from a Sophia clone.

## Your own wallpaper

Put this in `~/.config/sophia/desktop.kdl`, or add the `wallpaper` line to the
`session` block already there:

```
schema 1
session {
    wallpaper "*" color="#142E50" image="/home/you/picture.jpg" mode="fill"
}
```

Give the image by its full path. It can be a PNG, JPEG, WebP, binary PPM (P6)
or a still SVG drawing. An SVG with text, filters, masks, patterns or embedded
images is not shown. `fill` is the default and crops to cover the screen,
`fit` shows the whole image with the colour around it, and `stretch` distorts
it.

Saving the file applies it. To get the desktop's own picture back, remove only
the `wallpaper` lines and leave the rest of the file. If the file has a mistake
in it, the previous setting stays. If the file is right but the new image
cannot be read, you may see only the colour. After changing only the image
file, press Ctrl+Alt+R to read it again. `desktop.kdl` must be a regular file of
yours that no one else can write to, not a symbolic link.

`"*"` means every monitor. To set one monitor, use its name, such as `"DP-2"`,
or its graphics card and name, such as `"pci-0000:03:00.0/DP-2"`. For each
monitor the most exact of your lines is used: card and name, then name, then
`"*"`. Any of them replaces the desktop's own picture there. A monitor that
none of your lines match keeps the desktop's own picture. Niltempus reads
nothing else from this file.

## Attended Lom, launcher and dock gates

These test Lom, Bemenu and Provlita as other clients of Sophia. The desktop above
contains none of them.

The 9P Lom runners (see [Lom content](docs/lom-content.md)) moved
from Sophia (rule 13): the Lom GPU/content proof, the tty4 panel,
launcher and dock runners, their transcript verifiers, the workload budgets
and fixtures, and the `xtask dock` profile generator and verifier. See
[tools/probes/README.md](tools/probes/README.md). Every input is explicit:

    cargo xtask prepare-product-artifact lom|provlita|hagia REPO SIGNED-COMMIT NEW-DIR \
        --build-dir=/ABS [--nim-deps=/ABS --nim-deps-sha256=SHA]   # Hagia: reviewed deps required
    cargo xtask prepare-bemenu-artifact BEMENU-REPO SIGNED-COMMIT NEW-DIR
    SOPHIA_LOM_NATIVE_GATE_ARM=1 SOPHIA_SOURCE=/abs/sophia SOPHIA_GATE_BUILD_DIR=/abs/build \
    CARGO_HOME=/abs/private-cargo-home SOPHIA_INTEGRATION_XTASK=/abs/xtask \
    SOPHIA_SESSION_PREFLIGHT=/abs/active-session-preflight \
    SOPHIA_LOM_ARTIFACT=DIR SOPHIA_LOM_COMMIT=REV SOPHIA_LOM_SHA256=SHA SOPHIA_LOM_CONFIG_SHA256=SHA \
    SOPHIA_HAGIA_ARTIFACT=DIR SOPHIA_HAGIA_COMMIT=REV SOPHIA_HAGIA_SHA256=SHA \
    [SOPHIA_BEMENU_ARTIFACT=DIR SOPHIA_BEMENU_COMMIT=REV SOPHIA_BEMENU_SHA256=SHA] \
    [SOPHIA_PROVLITA_ARTIFACT=DIR SOPHIA_PROVLITA_COMMIT=REV SOPHIA_PROVLITA_SHA256=SHA \
     SOPHIA_PROVLITA_CONFIG_SHA256=SHA] \
        tools/run_current_lom_panel_gate_tty4.sh [launcher|dock]

These runs are manual (tty4, real hardware). They also require
`SOPHIA_GATE_BUILD_DIR` (an absolute private directory outside every source
tree; every build and the staged Sophia tree live there) and, per product,
`SOPHIA_<PRODUCT>_SHA256` (and `_CONFIG_SHA256` for Lom and Provlita), the
digests printed by the prepare command. `SOPHIA_SOURCE` must be a clean
checkout whose HEAD is exactly the signed revision in `pins/sophia.toml`; the
gate stages that revision's exact tree (`git archive`, tree hash proven) and
reads Sophia only from there. Source authorization (the signed revision) and
artifact binding (the expected digests) are separate checks. Rust products
build `--offline --locked`, so run `cargo fetch --locked` in the product
repository first. Their verifier
self-tests are part of the offline gate (`crates/xtask/tests/verifier_self_tests.rs`).

The read-only timing join is available separately:

    cargo xtask shell-timing collect CLIENT_NDJSON EXPECTED_OFFERS > CLIENT_JSON
    cargo xtask shell-timing metrics CLIENT_NDJSON EXPECTED_OFFERS
    cargo xtask shell-timing cost-metrics HOST_COUNTERS PEER_COUNTERS CLIENT_NDJSON EXPECTED_OFFERS
    cargo xtask shell-timing join HOST_LOG CLIENT_JSON MODE_MILLIHZ EXPECTED_OFFERS

`collect` reads the generic comparison peer's complete, paced journal. It
requires a start, a permit/offer/terminal sequence for every declared frame,
and matching final counts. Truncation, repeated records, changed identities,
backward clocks, rejection and records after the end all fail the command.
Keep the original journal: it also contains demand-to-permit times. Collection
validates the recorded sequence; it does not attest how the journal was captured.
The peer timestamps each offer before flushing its record and submitting it,
so the measured interval includes that logging cost on both wires.

Schema 2 also requires an upload offer and matching acceptance before each
permit. It binds the resource identity, dimensions and RGBA byte count to that
candidate. Upload time starts before flushing the offer record and sending
ResourceBegin, and ends after decoding Accepted; pixel preparation is excluded.
`metrics` exports these timestamps and demand-to-permit timestamps alongside
the candidate offers. It retains slow samples, including uploads over 2000 ms;
budget assessment is separate. Missing acceptance invalidates the whole journal.
Schema 1 remains readable for old diagnostics and has no upload measurements.
The native runner includes these metrics in its schema 2 report. Neither format
establishes CPU/MiB accounting or the full B9 verdict by itself.

The peer configuration may set `probe_bytes` to `4194304`; absent or zero keeps
the original workload. Each frame then uploads a separate 1024×1024 RGBA
resource, waits for Accepted, retires it and waits for Released before uploading
the ordinary bar. This measures the 4 MiB transfer bound without changing bar
geometry or pretending those pixels were displayed. Metrics label the probe
`transfer_probe` and the bar `presentation`; the probe's release is required.
The prepared configuration hash binds this choice, and capture rejects a
different declared probe size. Run latency-only bar measurements with the probe
disabled. A probe-enabled process counter interval includes both uploads and
their preparation and retirement; it is not a pure transfer CPU measurement.

`cost-metrics` requires a complete schema 2 journal and both counter streams.
Every upload, permit and terminal must lie inside its frame's counter interval.
The report divides whole-workload CPU by exact uploaded bytes (one MiB is
1,048,576 bytes), and allocation operations by the exact frame count. It keeps
probe bytes separate from presentation bytes and rounds bounds outward.
Native instrumented reports use the same calculation. Old offer-only `costs`
reports remain unnormalized; they cannot establish a bytes denominator.
CPU covers all threads in Session and the peer, including foreign code.
Allocations cover their Rust global allocators, counting alloc and realloc.
Both exclude other processes; allocation counts also exclude foreign allocators.
These explicit limits do not approve this scope as the full B9 acceptance method.

Progress schema 3 adds owner-pass activity observations. These report work
seen on the owner thread, not why it woke. Setup includes core 9P walk/open
requests across roles; record, submit and pixel fields distinguish shell file
writes. IPC records are classified when decoded (resource chunks as pixels);
IPC has no separate submit request. Cadence means a due pacing/deadline predicate
was observed, not that a frame was presented. Other includes core reads, writes
and clunks and IPC input bytes, so it overlaps refined shell categories.
Categories can overlap, and `owner_mixed` includes that Other overlap: one shell
write or one decoded IPC frame may be mixed without multiple kinds of shell work.
Other is not a residual category. These counts cannot identify an ACK/read pair
or the order of requests and replies; that requires a separate ordered trace.
Flush-only means output bytes with none of those other observations; unattributed
means no instrumented activity was observed. Neither proves a pass did no work.
Completed passes are counted on scope exit, including early returns; a sampler
may see a started pass before completion. Normalize bounded deltas by joined
frames in separate progress runs; never substitute these counts for CPU or
allocation evidence. The reader retains schema 1 and 2 support but rejects mixed
schemas within a capture.

`HOST_LOG` contains captured `sophia_shell_native_binding` and
`sophia_shell_native_completion` records. `CLIENT_JSON` is an array of every
offered candidate, with integer `connection_epoch`, `content_grant_epoch`,
`output`, `candidate_generation`, `submitted_monotonic_usec`, and string
`outcome`. This paced workload requires every outcome to be `presented`.
The explicit mode must be exactly `60000` or `120000` mHz; the expected offer
count must match. The checker requires complete head bindings and kernel
timestamps, preserves repeated redraws, and reports the first exact completion.
Its `joined_only` result proves sample provenance, not B9 acceptance, artifact
identity or the completeness of the client recorder. The campaign must bind
those inputs and compare the paired distributions separately.

Campaigns freeze their complete arm matrix before any launch:

    cargo xtask shell-timing freeze-campaign REQUEST_JSON /ABS/EXISTING_CAMPAIGN_ROOT

For current ISB-only qualification, use manifest schema `3`: 72 arms at either
60,000 or 120,000 mHz, scale 1000, with A (IPC bytes) and C (files ISB). Keep
the condition/pair/workload/measurement order below; each group is CA for pairs
1 and 3, AC for pair 2. Freeze a separate campaign for each refresh rate. Both
cost methods and latency remain required, with the same frame counts, warmup,
16-worker load and per-pair gates. The report omits retired B measurements,
labels their status as not run, and applies every C-versus-A and absolute gate.
No passing verdict is inferred for the absent byte-upload arm.

Historical schema `2` retains its exact 108-arm, 120 Hz matrix and reports.
The nine-arm cost pilot and byte/sealed calibration commands also retain their
historical format; they cannot qualify the ISB-only candidate.

The request contains `manifest` and `plans`. `plans` maps each arm ID to an
existing `prepare-native` plan path. The manifest has schema `2`, a unique `id`,
`connector`, `width: 1920`, `height: 1080`, `mode_millihz: 120000`, `vrr: false`,
`environment: {card, output, scale_milli}`, `load_workers: 16`, a nonempty
`quiet_window` declaration, and `arms`. The environment target names the card
node, nonzero output ID and applied integer scale before the first run; it is
not selected from whichever capture passes. Schema 1 is refused.

The 108 arms are ordered by condition (`idle`, then `load`), pair (1–3),
workload (`panel`, then `bulk`), and measurement (`latency`, `cpu-only`, then
`rust-global`). Each group has variants A/B/C in order CBA, ABC or BCA for
pairs 1, 2 or 3. This preserves files-first pairs 1/3 and IPC-first pair 2
from the accepted method; it is not a Latin-square design. A means IPC bytes, B files bytes, and C files sealed. Every arm
has a unique `id`, those five labels, `plan_sha256`, `peer_config_sha256`,
`frames`, `warmup`, and `runtime_ms`. Latency uses 1100 frames with 100 warmup;
cost uses 1000 with zero warmup; every arm lasts 60,000 ms.

Freeze rechecks plan argv, artifact digests, signed clean source identities,
workload labels and common campaign inputs. Profiles may differ only in the
peer executable/config paths and wire choice; panel height is 24 throughout.
Owner and peer binaries must match within each instrumentation method. It saves
exact plan bytes under each arm ID and writes `READY` last. An existing campaign
directory is never overwritten, including after partial failure.
Preparation also checks each run's environment socket against the Unix-socket
address limit. Use a short campaign root; execution repeats this check before
claiming an arm, so an overlong path cannot consume its single-use attempt.

The campaign library provides `claim_attempt` and `read_finished`. Claims and
results form a checked hash chain in arm order. Each arm can be claimed once;
an unfinished claim blocks later arms, and a failed result stays in the chain.
Finishing rechecks the predecessor chain. `Captured` records named evidence
digests, not a passing measurement. These APIs are not yet wired to an attended
campaign command.

This command prepares evidence only. It does not launch arms, enforce run order,
collect actual connector/VRR or load evidence, or establish a cost or latency
verdict. Those execution controls must be in place before this frozen matrix is
used as an acceptance campaign; `READY` is not acceptance. The physical output
still needs operator confirmation and runtime verification.

The load controller uses an explicit worker command:

    cargo xtask shell-timing cpu-worker DURATION_MS

This starts one CPU worker, not a campaign. It performs integer work without
forking or opening devices and checks a monotonic deadline every 1024 iterations.
The duration must be 1–600,000 ms; scheduling delays can extend wall time. It
inherits scheduling and affinity, which the campaign must verify independently.
Its JSON report is execution evidence, not a performance or load-validity verdict.
The campaign controller must also record every worker's lifetime and reject an
early exit; successful cleanup alone does not prove maintained load.

The `shell_timing_environment` library checks supplied captures and returns
`environment_complete` only when all required facts match their declared sources
and expectations. It neither captures the machine nor authenticates those sources.
Output mode, scale and VRR require host observations; renderer identity requires
the active host GL context. Configuration values cannot replace either record.

An attended native timing run has two separate commands:

    cargo xtask shell-timing prepare-native REQUEST_JSON /ABS/NEW_PLAN.json
    /ABS/PREPARED_XTASK shell-timing run-native /ABS/NEW_PLAN.json PLAN_SHA256 /ABS/NEW_RUN

Preparation reads files and signed source identities; it opens no devices and
starts no session. The request is a JSON object with these fields:

| Field | Required value |
| --- | --- |
| `sophia_source`, `integration_source` | Objects with an absolute repository `path` and full signed `commit`; both checkouts must be clean. |
| `artifacts` | Exactly `sophia`, `peer`, `wm`, `factotum`, `pam-helper`, `preflight`, `runner`, `core`, `profile`, `peer-config`; each has an absolute `path` and lowercase `sha256`. The first seven must be executable. The authenticator is required for both wires. |
| `tty`, `display`, `input_seat` | Explicit console `/dev/tty1`–`/dev/tty63`, private display number 90–99, and seat name. |
| `runtime_ms`, `frames` | 60,000–600,000 milliseconds and 1–10,000 offered frames. The peer reuses two resource IDs with fresh generations after retirement. |
| `wire`, `output`, `mode_millihz` | `files` or `ipc`, positive output ID, and exactly 60,000 or 120,000 mHz. |
| `instrumentation` | `none` for latency; `rust-global` for `comparator-allocation-counting`; `cpu-only` for `comparator-cpu-counting`; `profile` for `comparator-profiling`. Instrumented runs are limited to 60,000 ms. Build both binaries in the same mode; Sophia also requires `native-session`. |

The `progress` diagnostic uses `comparator-progress` on Sophia and its peer.
It records bounded numeric totals for owner/component passes, core server
turns/flushes, readiness handoff/fallback, core bytes and replies, pending-read
attempts, and peer content polls/waits. Core totals include all 9P servers in
the process; replies include errors and are not presentation completions.
Snapshots are independently timestamped, not atomic across counters. Use the
validated journal for offered frames and outcomes. Reports retain progress
samples with `costs: null`; cost/latency arms reject progress records. This mode
cannot be combined with CPU, allocation or phase profiling features and does
not establish a performance verdict. Native progress arms retain the same
60-second bound and attended-console checks.

CPU-only builds use the ordinary allocator. Their reports mark allocation
results as `null`, not zero. Profiling builds add bounded phase observations;
they cannot supply a cost or latency acceptance arm. Phase CPU belongs to the
calling thread, but allocation deltas include the whole process while each
scope is open. Scopes overlap and their totals must not be added. Match their
monotonic sample bounds to the workload interval before comparing service counts.
Neither mode subtracts estimated instrumentation overhead from a result.

The PAM helper and every ancestor of its canonical path must be root-owned
and not writable by group or others, matching Factotum's startup check. An
immutable file under a group-writable Nix store is not sufficient; select a
verified installed helper with the same bytes.

The flattened desktop profile must select exactly one bar component with the
prepared peer/config paths, denied GPU access, an explicit transport and empty
startup. Use `9p2000.L` for files or `comparison-ipc` in the isolated comparator.
Core and profile includes are refused. The peer JSON must match the declared
wire, output and frame count, with `height` 1–128 and `hold_msec` equal to the
full session runtime so it cannot restart after finishing the workload.
Validate the full profile with the prepared Sophia configuration checker too;
this runner checks workload bindings, not every desktop setting.

After authorization, execution requires `SOPHIA_SHELL_TIMING_ARM=1` on the
prepared console while that console is in the foreground. It checks all hashes
and signed source revisions again and requires the exact prepared runner.
The shared session wrapper owns the input guard, watchdog and console recovery;
the runner keeps its logs, bounds output, and verifies normal recovery. It then
preserves every client JSON record, extracts native witnesses, validates the
journal and writes `native-samples.json` only if every offer joins successfully.
No binaries are copied into evidence. `result.json` records wrapper capture and
recovery; `native-samples.json` reports `joined_only`, never B9 acceptance.

The source commits and executable digests are separate assertions: preparation
does not prove how an executable was built. Retain build commands and source
evidence. The expected refresh rate is checked against native completion
bindings; it does not change the monitor mode. The campaign still needs a
reviewed hardware/output selection, accounting scope and frozen
sample, warmup, load and comparison rules.

Allocation runs retain separate Session and peer counters. The peer records
before pixel preparation/upload and after presentation plus retirement; Session
samples cumulative Rust global-allocation and process-CPU counters every two
milliseconds, subject to scheduling. Each snapshot carries clock bounds. The
report brackets each peer frame with enclosing and enclosed host snapshots,
giving upper and lower counts without interpolation. It also brackets the full
workload once, preserving the between-frame work. Missing samples, process
changes, backward counters or incomplete windows fail verification. Allocation
operations include allocations and reallocations; foreign allocators and other
processes are outside this scope. The instrumentation's own work is included.

    cargo xtask shell-timing costs HOST_COUNTERS PEER_COUNTERS CLIENT_JSON

This command checks recording independently of native presentation. The native
runner requires both checks and rejects instrumented data in a latency-only run.
Counter bounds alone do not freeze the B9 accounting scope or warmup/aggregation
rules, and a diagnostic run cannot qualify the native path.

## Provisioning

    sh tools/provision.sh --cargo-home ABSOLUTE-DIR [--source ABSOLUTE-SOPHIA-REPO] \
        [--generate-lockfile | --update-lockfile]

This fetches every dependency into an explicit private `CARGO_HOME` that must
lie outside this repository and the Sophia source (inside it, Cargo's upward
workspace search from the pinned checkout's vendored SDK reaches this
repository's workspace and skips those packages), seeded by copying the operator's `~/.cargo/registry` index, cache
and src (never credentials or config, never a link back), and accepts it
(`.provision/accepted`, binding the pin's url and rev, the `Cargo.lock`
sha256 and the `CARGO_HOME` path) only after `check-pins` passes. `.provision/provision.log` records
whether the registry index or git database changed and every crate that was
downloaded. The default fetches the pinned revision from its public URL;
`--source` redirects that URL to a local clone for the script's own cargo and
git children only. A private `CARGO_HOME` rather than `cargo vendor` is used
because `sophia-conformance` builds only from an exact git checkout.
Afterwards every command is offline:

    CARGO_HOME=/abs/private-cargo-home cargo <command> --offline --locked

## Gates

All with a private target outside this tree and a hard timeout. Builds use
the caller's priority and every CPU; set `CARGO_BUILD_JOBS` (or prefix
`nice`) to limit them:

    export CARGO_HOME=/abs/private-cargo-home CARGO_TARGET_DIR=/abs/private-target
    timeout -s KILL 600 cargo run --offline --locked -p xtask -- check-pins
    timeout -s KILL 600 cargo run --offline --locked -p xtask -- check-provision
    timeout -s KILL 3600 cargo test --workspace --offline --locked
    timeout -s KILL 3600 cargo clippy --workspace --all-targets --offline --locked -- -D warnings
    cargo fmt --check

The workspace tests supply both helper paths to the Lom verifier.
To repeat it separately after the test build, use the same target
directory and a private writable `XDG_RUNTIME_DIR`.

    export INTEGRATION_TEST_XTASK="$CARGO_TARGET_DIR/debug/xtask"
    export INTEGRATION_TEST_PREFLIGHT="$CARGO_TARGET_DIR/debug/active-session-preflight"
    timeout -s KILL 600 bash tools/check_lom_gpu_content_proof_verifiers.sh

The live Bemenu gate is ignored by default and fails closed on any missing or
mismatched input:

    cargo xtask prepare-bemenu-artifact SOURCE-REPO SIGNED-COMMIT NEW-OUTPUT-DIR
    SOPHIA_BEMENU_ARTIFACT=OUTPUT-DIR SOPHIA_BEMENU_SHA256=BINARY-SHA256 \
    SOPHIA_BEMENU_COMMIT=SIGNED-COMMIT \
    cargo test --offline --locked -p live-tests --test bemenu_files -- --ignored --nocapture
