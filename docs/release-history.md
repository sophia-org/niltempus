# Earlier release records

These are dated records of releases that ran Lom and Bemenu. They are kept for
their findings. None of them describes the current desktop, which
[Building and installing](install.md) covers.

## Outputs removed with Lom and Bemenu

Commit `dbe11ca` is the last with these outputs.

| Output | Why it went |
| --- | --- |
| `desktop` from `flake.lock` | Its bar was Lom and its launcher Bemenu. `desktop` is now the Konche release. |
| `desktop-dock` | It added Provlita to that same Lom profile. The `provlita` package and its configuration check remain. |
| `lib.desktopWithPanel` | It qualified Lom's own panel sheet. |
| `lib.desktopWithDraw` | It required a raster helper in the `flake.lock` desktop. The release still ships the helper when Sophia has one. |
| `desktop-wm-native`, `desktop-wm-control`, `desktop-wm-fallback` | The window manager trials were not about Lom, but pinned it and Bemenu as their shell. A new trial needs Konche pins. |

## Keep authenticated clients in the release

The ISB-only Sophia release also requires ISB-capable image clients. The
2026-10-20 release `niltempus-f831f88dd353bb121cef` incorrectly paired Sophia
`ed881c265` with pre-ISB Lom `dc65f56`, Bemenu `6e2efd9`, and Kleis `7927c69`.
Lom negotiated revision 6 and repeatedly failed service; the operator saw no
bar. Do not use that release as an acceptance baseline. The compatible client
checkpoint is Lom `9245bd0`, Bemenu `2a1a73f`, and Kleis `5b31421`. Update all
three pins when integrating the ISB-only server; profile validation alone
does not exercise their image publication protocol.

The same attended session exposed a separate broker journal wake defect:
launching Kitty after idle ended Session with `broker service ended`. The
broker's local publication must wake its parked journal reader before waiting
for a response. Isolated real-process idle tests and the ordinary parked-read
driver test cover that boundary; a replacement release still needs attended
bar, application-launch, and lock/unlock acceptance.

When updating Sophia, verify the locked revisions of every supervised client,
not just Hagia. Profile validation checks configuration but does not exercise
each client's authenticated connection.

On 2026-10-14, release `niltempus-a986fef4f64b032edc11` paired authenticated
Sophia with pre-authentication Lom, Bemenu and kleis pins. The attended session
`00000001791981800712-f988d0e9-b6e5-4136-8422-852544cd789d` recorded repeated
shell negotiation failures and lock-provider reconnects; the operator reported
the missing bar. Do not use that release as a rollback target.

Release `niltempus-e8818395183f05263ccc`, integration commit `38b5b6d`, pins
Lom `dc65f56`, Bemenu `6e2efd9` and kleis `7927c69`. All three packaged
executables match the preceding working release
`niltempus-7b8051ace95f8581d57e` byte for byte. Its build, profile preflight
and checksum verification pass. After installing the correction and logging in
again on 2026-10-14, niltempus confirmed that the desktop looks normal and that
Lom, the application launcher, overview, workspaces, Alt-Tab and screen
lock/unlock work. These are attended operator observations, not completion of
the remaining t250 latency and recovery gates.
Keep the working release available: installing the
correction makes the faulty release the installer's immediate `previous`.

## Kleis image-channel repair, 2026-10-20

The first ISB-compatible client release, `niltempus-91f35cfc0899e1af92f9`,
still restarted Kleis at image discovery. Unlock authentication worked through
Session's cover, but the provider never drew matrix rain. Kleis configured
four image slots while Sophia's lock role granted two; the C adapter used the
caller estimate instead of the negotiated role Limits.

Kleis `574d400` pins C SDK `7a8f77e`, whose lock adapter derives the complete
role bounds from negotiated Limits, matching Rust. The C suite covers one,
two and four slots; the missing-fix control fails discovery. Twelve Rust
image tests also pass with two slots. The pinned Kleis package and format
checks pass. A protected production-owner test keeps the executable idle for
three seconds, then receives three sealed images/candidates under supplied
lock state, permits and outcomes. This is offline integration evidence;
visible rain and lock/unlock still require attended acceptance.

Evidence: `~/.local/state/sophia/development-evidence/kleis-matrix-20261020/`.
The c43 comparison remains on hold until the live desktop is accepted.

## Kleis per-output frame progress, 2026-10-20

The operator confirmed lock/unlock and rain in
`niltempus-9cceca44630d8a69d64f`, then reported that DP-1 stopped animating
while DP-2 continued. That release is not an accepted rain baseline.

Kleis `0907d29` settles submission receipts before each visible protocol
event. A receipt decoded alongside a permit or presentation outcome could
otherwise leave the presenter in its previous state, causing it to discard
the event and stall that output. A receipt can also be exposed by consuming
an earlier event, so settling only once per batch is insufficient.

The regression tests exercise continuing animation on two outputs with
coalesced receipts and an earlier visible event. Removing the fix fails the
single-output case; settling only once per batch fails the two-output case.
The full test suite and formatting checks pass. Sustained rain on both
physical outputs still needs an attended check. Session evidence also shows
Lom restarting while locked; that separate issue remains unresolved, and c43
remains on hold.

