# CPU reference for Sophia Frame Transactions

The `gpu_bar_prepare` stderr receipt is formatted with its newline before it is
written. Both legacy and SFT use the same writer: an accepting sink receives the
whole record in one write, instead of interleaving format pieces with the host's
log records. Short writes and errors follow `write_all`; this is not a general
atomicity guarantee for every sink. Native comparisons use this peer in both
arms. Record bytes, workload and protocol are unchanged; no CPU saving is claimed.

The standard CPU reference build requests revision 13 on the mapped control
ring. The host must be built with `experimental-native-frame-transaction` and
independently grant that mode to the authenticated, GPU-denied bar. The peer
refuses a failed negotiation.

```sh
cargo-slot niltempus cargo build --release --locked --manifest-path tools/sft-bar/Cargo.toml
```

The qualified 60 Hz CPU panel uses lean revision 13. Use the
[reference preset](cpu-panel.json) and grant all three options in the Session
invocation: `--experimental-native-frame-transaction`,
`--experimental-native-frame-terminal-only` and `--experimental-native-frame-lean`.
Six paired hardware runs measured 383.25 µs/frame combined, down from 558.22
with ordinary revision 13 on the same 1920×24 panel.

`matched_early` requires mapped control and defers journal formatting until
after the counted interval. Each ring offer supplies its own preparation
receipt at drain time, after the `frame_journal_dump` marker. A failed or
interrupted run before the drain can lose both receipts. A failed write
during the drain fails the run. Streaming configurations emit preparation
when they emit the offer. The owner test checks both modes on revisions
10 and 13 against the original resource IDs and timestamps.

For the ordinary revision 13 control, remove
`terminal_only` and `lean` from the preset. For the matched revision 10
control, also set `frame_transactions` to false. Existing
configurations that omit the revision select 13 with the standard build.
Building with `--no-default-features` selects 10 when the field is absent
and rejects an explicit request for 13. GPU, terminal-only and lean modes
have separate admission rules.

### Keeping producer costs visible

The normal suite checks receipt timing and values against the Session
owner. For changes to the SDK drive loop or the panel journal, also run
the work-count check on a separate x86-64 Linux guest capture. Use lean
revision 13, mapped control, matched early demand and 2,120 frames at
60 Hz. Verify the peer PID, complete presentations, predecessor releases,
monotonic DRM timestamps and zero trace loss before interpreting counts.

Save the uncompressed tracefs text with `raw_syscalls:sys_exit` filtered
to the producer TID and the trace clock set to `mono` as `panel.trace`.
In `panel.args` put three space-separated integers on one line, the TID
and the DRM presentation times in microseconds for frames 120 and 2,120
(one-based, start inclusive, end exclusive). Capture on both sides of
this window. Run from this directory.

```sh
PANEL_TRACE_BASE=/path/to/panel cargo-slot niltempus cargo test --locked --test producer_budget -- --ignored
```

The guest candidate measured three empty notification reads per frame
and zero journal writes during the window. The check allows four empty
reads per frame on average, requires evidence of notification traffic
and rejects any write or writev during the window. It measures this
specific workload. Keep paired hardware CPU and p99 latency comparisons
separate, with tracing disabled. Recheck the control as well as the
candidate whenever the build or SDK revision changes.

Both paths use exactly the held `shade_mod128_a255` CPU fill, two alternating
resource IDs, one opaque placement and one outstanding frame. The legacy path
keeps image acceptance/slot release, demand/permit, candidate and explicit
predecessor retirement. SFT opens once, submits the ring pixels and complete
scene in one commit, then waits for exact presentation, source settlement and
predecessor release before starting the next frame. It closes before the final
hold; the last displayed resource stays owned until disconnect. The SDK owns
stream credit and correlation; this peer does not implement a second ledger.

## Evidence journal

Legacy remains schema 7. SFT is schema 8 and has no `permit` records. Both carry
start/ring_ready, ring_offer, ring_accepted, slot_released, offer, terminal and end.
SFT adds exactly one frame_opened, one frame_prepared per frame in ordinary
revision 13 (zero in terminal-only mode), frame_retired
for each predecessor, and one frame_closed. A frame_retired carries its successor
candidate generation, exact predecessor ID/version and observation time. The end
counters require zero explicit retires and N-1 predecessor releases.

The SFT `offer` timestamp is recorded after the complete commit enters the local
SDK queue and before its first I/O drive. Source status, source release and
presentation may interleave: the journal records their actual observed order.
`slot_generation` and ring admission timestamps remain null because this SDK
API does not expose them. All timestamps are peer CLOCK_MONOTONIC observations,
not host event times. No invented permit or timing row fills the removed exchange.

The device-free owner test runs the actual reference loops and Sophia's real
Session file/image/copy/candidate owners at heights 24 and 512, with both r10 and
r13. It compares every captured byte and confirms 4 versus 0 demands, all four
Presented records, N-1 releases and quiescent teardown. Authentication verdicts,
allocation policy and native completion are supplied. It does not test Factotum,
protected launch, GL/DRM, physical tear-free display or native CPU/frame.

The native reference pins SDK ae473881, carrying the already reviewed journal
progress-before-sleep guard onto the SFT branch. Both r10 and r13 use this same
SDK. The guard prevents the internal wait drive from consuming SlotReleased and
then sleeping until the caller deadline. Evidence: sophia-frame-peer-wait-progress-01;
no native causality or performance claim. Host dev-test pin remains 502029a; its
wire contract is unchanged. The old GPU/W2 peer is not retargeted.

## Terminal-only SFT experiment

The optional `terminal_only` JSON boolean defaults to false and requires
`frame_transactions: true` plus the existing experimental build feature. The
owner must independently permit required r13 bit 19 using
`--experimental-native-frame-transaction --experimental-native-frame-terminal-only`.
Unsupported or missing grants refuse the connection; the peer never retries with
a weaker request. Ordinary r10 and r13 requests are unchanged.

The SDK rejects a Prepared frame outcome under this grant. The peer still waits
for accepted source, source release, actual Presented, predecessor release and
returned frame credit. Only Prepared logging disappears. This source option is
not a CPU claim or an installed-default change; native qualification is separate.

The terminal-only reference SDK pin is `fd9330b64fb415dab8daacb769bcca835b546661`,
a signed child of the held `ae473881` SDK, so the journal-progress wait fix remains.
The host used only by tests is `2fa54bd8469cf4a68a9531c1a0142dc2b90064b7`.
Registry versions/checksums are unchanged. The copied-ring owner test compares
r10, ordinary r13 and terminal-only r13 at heights 24 and 512, checks identical
pixels and drains resources. Evidence: `~/.local/state/sophia-sft-terminal-activation-01`.

## Optional complete FrameCommit submission

The current reference pins signed Rust SDK
`564be8c7a6c20b3100fd6345b2df7aa0b542737a` and host dev-test snapshot
`f3dd02fae087de08fe4b1f6c039227f669d8ae52`. The SDK discovers `frame-submit`
after opening the ordinary reusable writer and uses it only for a complete
eligible FrameCommit. The peer's rendering loops and JSON configuration are
unchanged. Absent nodes retain the paired path; no fallback follows uncertain
custody. r10 does not probe the node, and terminal-only remains independently
selected.

The pre-signing device-free trace removes one Twrite/Rwrite pair and 58 wire
bytes from each of 16 SFT commits, with identical payloads and frame-event kind
order. It does not establish fewer syscalls, owner passes or CPU time. Exact-pin
integration evidence is recorded separately at
`~/.local/state/sophia-sft-combined-submit-publication-01`; native qualification
and adoption remain outstanding. No new peer `.rs` behavior is introduced.

## Lean SFT experiment

The optional `lean` JSON boolean defaults to false and requires
`terminal_only: true`. It requests r13 bit 20 in addition to bit 19; the owner
must permit it with `--experimental-native-frame-lean` after the terminal-only
flag, and an unsupported or missing grant refuses the connection. Under the
grant the SDK carries the cumulative ACK in the FrameCommit header word, treats
the exact Rwrite as custody and rejects a Submitted record; the peer's loops
are unchanged because they settle on resource status, the terminal outcome and
releases, none of which lean removes. The owner test adds a lean arm with the
same pixel and drain checks. Pins: Rust SDK `0621e10dce8641998a4b15d43e874a5924e39cf1` (deferred events re-arm, opted into under lean)
and host `9406f7219f7e1a39195a14dd5e4eede8ef227982`, both local `file://`
sources until published. Not a CPU claim; native comparison is separate.
