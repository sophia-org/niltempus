---
id: uykok5x2
date: 2026-12-29
kind: investigation
status: investigating
tags: [investigation, puredarwin]
---
# PureDarwin desktop starting evidence

## What can we reuse?

Two experiments work independently. One renders synthetic surfaces inside
a guest. The other validates Hagia against a scripted peer. Neither shows
Hagia controlling a Sophia Session on PureDarwin.

### Display and input

Local Sophia commit `702c971ff5578ce7845a41f8131ea01ed6b3415a` adds
`tools/darwin/run desktop` and `desktop-check`. On the Mini, the check
booted the patched PureDarwin 2026.12.1 ARM64 virt image using QEMU and HVF.
Two virtual clicks changed and restored focus. The complete 1280 × 800
output matched the native renderer for both clicks and ten scene frames.
The guest responded after 47 seconds idle and exited on Return.

The example supplies its own placements. It starts no Session or WM.
The [minimal image](https://www.puredarwin.org/handbook/targets/arm64-virt.html)
also differs from the Wayland desktop image. The VM check says nothing
about AppKit, physical hardware, login or confinement.

### Hagia

On 29 December the Mini revalidated the saved 26 December results using
`python3 -I -B validate.py` in
`~/.local/state/sophia-mini/niltempus-darwin-814ccea80/evidence/`.
This checked recorded logs and hashes. It did not boot a new guest.

Niltempus `814ccea80` pinned Hagia `2ba92d984` with C SDK `93361918d`.
After a signal handling patch, 41 policy and layout checks and 23 endpoint
and wire checks passed on macOS and in the guest. The guest build also
needed a private Nim 2.4.4 library change to use OS entropy without
Security.framework. The wire checks used a scripted peer. The tested
policy was the candidate extracted by Sophia, not the full desktop profile.

[Later Hagia changes](https://github.com/sophia-org/hagia/compare/2ba92d984d0317ced163c1137d9641fddfce226d...f969e7b0ac30a47d696fc7d727038626734fc068)
include Darwin signal handling and a newer C SDK. The older result does
not establish that this revision builds or authenticates in PureDarwin.

### Candidate selection

At Niltempus `619233f`, [flake.lock](../../../flake.lock) still selects
Hagia `2ba92d984`, Lom `9245bd05b`, Bemenu `2a1a73fbe` and Sophia
`1c9638093`. The [qualification pin](../../../pins/sophia.toml) is Sophia
`58a481ebc`. Neither Sophia identifier is the local VM commit. Record
the test inputs separately and leave both pin sets intact.

### Current Hagia and the launch boundary

On 29 December 2026 the unmodified Hagia pin failed to evaluate SIGTERM
at compile time. Current Hagia `f969e7b0` with C SDK `331c4aa5` built
unchanged. The stock Nim 2.4.4 build linked Security.framework, and
the guest loader rejected the entropy probe with exit 134. The
[build helper](../../../tools/puredarwin/build.py) selects getentropy
in a temporary library copy. The resulting Hagia linked libSystem only.

From this checkout, using Apple silicon macOS, Nim 2.4.4, Python 3.11+
and the prerequisites from Sophia's `docs/puredarwin-vm.md`, run with
a new evidence directory and the two source checkouts as arguments.

```sh
python3 -B tools/puredarwin/check.py ~/dev/sophia-pd-merge ~/dev/hagia /tmp/pd-controls-1
```

Sophia `702c971ff` prepared the [single-output profile](../../../tools/puredarwin/desktop.kdl)
with three workspaces. Only the policy fragment went to Hagia. The host
and guest each passed 64 selected checks plus five scripted shutdown
cases against the real binary. Both skipped the Linux PID namespace
case. OS entropy succeeded across the 256-byte boundary and a separate
failure test refused an injected error. No system or vendored code
changed.

Both systems passed two real Factotum application login tests.
The ignored helper runs as a child. Independently the WM supervisor
refused a missing protection domain, then rejected the unavailable
`/usr/bin/bwrap`. Both attempts closed the channel and left no child.
The probe ends before role registration, attach or layout. Revisit its
expected refusal when a protected launcher becomes available.

The Mini retained `~/.local/state/sophia-mini/pd-hagia-f969e7b0/report/`
with the serial transcript, host output, policy and SHA-256 manifest.
The sibling `control.log` records the repeat of all 12 frame comparisons,
including two clicks and recovery after idle. No live login was involved.

The missing evidence is a real protected WM launch and a committed
projection. See the [first experiment](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#first-experiment).
