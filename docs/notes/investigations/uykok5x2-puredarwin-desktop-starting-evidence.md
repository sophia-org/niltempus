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

That control stopped before a protected WM launch or a committed
projection. See the [first experiment](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#first-experiment).


## Protected two-window session

The Mini passed the [two-window check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#run-the-two-window-demo)
on December 29, 2026. The five arguments select these inputs.

| Argument | Build |
| --- | --- |
| `SOPHIA` | `darwin/wm-session`, `74c30b60d`, Rust 1.101.0 with `experimental-private-wm-test` and the guest build flag |
| `HAGIA` | `darwin/private-wm-stream`, `70f69d8`, Nim 2.4.4 with `-d:puredarwin -d:sophiaPrivateWm` and the private entropy library copy |
| `PD` | PureDarwin `sandbox/single-program`, `5fce239`, strict SBPL compiler |
| `PROCAGE` | `darwin/native-program-probe`, `2c8188c`, `puredarwin-probe` |
| `KC` | Development ARM64 kernel collection from that PureDarwin revision |

The C SDK came from Hagia's manifest at
`331c4aa5a4bec4f17d2890932aff62fe652289e8`. The guest used Sophia's
pinned minimal `v2026.12.1` disk in snapshot mode. The runner recorded
these SHA-256 digests after staging. Build paths may affect binary hashes.

```text
Development kernel SHA256 d7ce119b2aeacff9343980a99fde51184618819c8c5e964a4f22d1eadc01b676
wm SHA256 a39de2e94b7a968e1d9cb416648532bf048885b2b2dd1b7dc4c115c2dba59cf4
desktop.kdl SHA256 ba75e804cbb33f3ddca4425e973fb215770d9d52519ecb661763e2e9e40ca43a
payload SHA256 bd0c520d8ee5974a4717043c015c47a5367c73ef29f9c5a35221392fc79f74aa
virt-frame SHA256 273e503ce2221569e68a983dcc1013f0d899bc2e84441b4966502f71deb38e03
```

On macOS, Hagia's layout and policy suites passed with the documented
platform skips. The private build rejected a conflicting socket, an
aliased relay and a standard I/O descriptor. Its only dynamic dependency
was libSystem. In the headless guest, the Session worker admitted Hagia,
committed the two columns, changed focus in both directions and admitted
a replacement under a new launch.

On the virtual head, the columns measured 308 × 344 at (8, 8) and
(324, 8). All six 1280 × 800 frame comparisons passed, including keyboard
input after 47 seconds idle, a click, restoration and a key after restart.
Hagia requested a fresh cycle after reconciling its checkpoint. The
runner required that refresh and the retirement of both launches.
A separate Cocoa run kept the right column focused across two restarts
and exited on Escape. QEMU supplied input in both runs.

This is a private two-surface fixture. It leaves the installed session,
application launch, desktop shell, login and lock untested. No desktop
pins changed.

## Which ARM64 image carries the desktop libraries?

The [December release](https://github.com/PureDarwin/PureDarwin/releases/tag/v2026.12.1)
publishes one ARM64 QEMU disk, `virt-minimal`. Its other ARM64 disk
targets the ThinkPad X13s. [Issue 350](https://github.com/PureDarwin/PureDarwin/issues/350#issuecomment-8195728388)
concerns adding a library to the minimal image.

The desktop test uses `image-arm64-virt-full`.
The [image definitions](https://github.com/PureDarwin/PureDarwin/blob/329c9a1302ea96fe5ea733496beaacc6c43f73bb/nix/image-contents.nix#L1024-L1066)
distinguish it from `image-arm64-virt`. The full build inherits
[the Argon and AppKit packages](https://github.com/PureDarwin/PureDarwin/blob/329c9a1302ea96fe5ea733496beaacc6c43f73bb/nix/arm64.nix#L2154-L2189).
Their [framework package](https://github.com/PureDarwin/PureDarwin/blob/329c9a1302ea96fe5ea733496beaacc6c43f73bb/nix/pkgs/apple/app-frameworks.nix#L300-L359)
installs `/usr/lib/libsandbox.1.dylib`.

An offline Nix dry run on Crunch for `image-arm64-virt-full` selected
`puredarwin-libsandbox-1`, the application frameworks and Argon.
The [full image check](#full-arm64-acceptance) tested symbol loading
and the kernel grant independently. The minimal demo links the compiler directly
and still requires the development kernel for supervised launch. Its
disk offsets and serial startup commands belong to that image alone.

## Image selection controls

On December 29, 2026, `session.py --check --minimal` passed with Sophia
`7dbc52380`, Hagia `70f69d8`, PureDarwin `5fce239` and Procage `2c8188c`.
The guest build emitted no warnings. The six display comparisons covered
both focus directions, a click, recovery and input after recovery.

A rehearsal of `--check --full` used a modified minimal disk with a
locally built sandbox library and an Argon job. Both boots compiled a
profile. The pinned kernel refused the grant and the development kernel
ran Hagia. A separate Cocoa run restored focus after two restarts.
This rehearsal tests the runner only. Full image acceptance requires
the actual `image-arm64-virt-full` build and its own library.

## Full ARM64 acceptance

On December 29, 2026, the Mini ran the protected two-window check with
Niltempus `89037c1`, Sophia `4093122e0`, Hagia `70f69d8`, Procage `2c8188c`
and the PureDarwin development kernel from `5fce239`. Crunch built the
full image from upstream `b2385bf56d37946682209cd46994c95c7c43cc72`.
The original image SHA-256 was
`67f3f9b1b1917edbee2c2f128deb056e1be10e83b5de6bdf0722f2ea0288f6e6`.
The stock kernel refused the launch grant. Both boots compiled a profile
with the guest's own sandbox library.

A repeat reached automatic console login without the test startup marker.
After disabling the console login job on the copy, three consecutive
stock boots passed before the combined check. The final bundle manifest
SHA-256 was `429e3493d31e7ed3231f5254a55ed542f2eeb464db434d39dffb3eef82bc7408`.

| Full check without console login | SHA-256 |
| --- | --- |
| Hagia | `e50940f7e652f8f29c09cc267d5554ec99ef711a5a56dbf47e279c868905f959` |
| Temporary profile | `ba75e804cbb33f3ddca4425e973fb215770d9d52519ecb661763e2e9e40ca43a` |
| Session | `80561e1c4fa9cd0a798d81222f0c5dec0c56eba3fc8f51bd38b3b4454de24495` |
| Framebuffer helper | `7346f8e046704592e1a7baee080ff48dfbd5e2fcfd5c8f51cb9511bd5594fa2a` |

With the development kernel, both columns kept their 308 × 344 layout.
Focus went left, right, left, right, right after restart, then left.
All six frames matched. Both launches encountered the expected denial
and retired. Return exited cleanly. The Cocoa window kept focus on the
right through two restarts and exited on Escape. The build emitted no
warnings. These were synthetic surfaces with virtual input.

The Mini keeps `verified.log`, `cocoa.log`, the bundle manifest and the
two Cocoa captures under `~/.local/state/sophia-mini/puredarwin/full/`.

## Three-column scrolling

On December 29, 2026, the [scroll check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#scroll-three-columns)
ran against Sophia `d3e59bb75` with the same Hagia, Procage, development
kernel and profile as the two-window check. The full guest's test job
once missed startup even with console login disabled. The disposable
disk now starts the test from `/etc/rc.server`. The new bundle manifest
SHA-256 is `f8aa273c27a017b5dfc71a4d86e4e3e863bafcccdf200dca8747d30391ebd406`.

Hagia inserted green between blue and red. All columns were 308 × 344
at y = 8. Each scroll moved the strip 316 logical pixels. These are the
committed x positions, including the column beyond the visible output.

| Input | Blue | Green | Red | Focus |
| --- | ---: | ---: | ---: | --- |
| Start | 8 | absent | 324 | Blue |
| 3 | 8 | 324 | 640 | Green |
| Super+l | −308 | 8 | 324 | Red |
| Click left | −308 | 8 | 324 | Green |
| Super+h | 8 | 324 | 640 | Blue |
| Click right | 8 | 324 | 640 | Green |
| Super+l | −308 | 8 | 324 | Red |
| R and checkpoint refresh | −308 | 8 | 324 | Red |
| Super+h | −308 | 8 | 324 | Green |
| Super+h | 8 | 324 | 640 | Blue |

The full and minimal guests matched all ten 1280 × 800 frames and passed
the six-frame two-window control. Both protected launches encountered
the expected denial and retired. In a separate visible full guest, the
captures immediately before and after restart were identical. Escape
exited cleanly. The Mini keeps the traces, build hashes and captures in
`~/.local/state/sophia-mini/puredarwin/full/scroll/`.

## Returning to the scrolled workspace

On December 29, 2026, the Mini ran the [workspace check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#switch-workspaces)
with Sophia `89bc12200` and Hagia `a6c895e`. The PureDarwin and Procage
inputs were unchanged from the three-column run.

Hagia `70f69d8` restored remembered focus only for maximized windows.
After Super+1 the red column remained visible on the right, but focus
fell back to blue at x = −308. The new navigation test reproduced the
failure. Hagia now restores the most recent eligible focus before layout.
The empty view still has no focus.

On the full and minimal ARM64 disks all twelve frames matched. The
first workspace stayed occupied while Super+2 and Super+3 selected
different empty workspaces. R on workspace 2 restored an empty screen
with workspace 2 still active. Super+1 returned to red at x = 324.
Super+h moved to green and then blue. A click on the right focused green.
Both protected launches retired cleanly.

The visible full guest produced identical captures at cycles 1/3, 1/6
and 2/3. The Mini keeps the original failure under
`~/.local/state/sophia-mini/puredarwin/workspaces/before/` and the
corrected captures under `workspaces/visible/`. The headless logs record
the binary hashes. These checks cover virtual USB input and synthetic
windows. Bemenu, Lom, login and lock remain separate.

## Rejected layout in the guest

On December 29, 2026, the [rejection check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#reject-a-layout)
with Sophia `15cc49b7f` and Hagia `a6c895e` matched six frames on each
ARM64 image. After the refused move, green kept focus at x = 324 and
red remained offscreen at x = 640. Repeating the key moved red to
x = 324 and focused it in the same epoch. Restart preserved that
frame. Clicking the left column then focused green. Both launches
encountered the sandbox denial and retired cleanly.

The older host and minimal guest controls also passed. The probe now
uses Cargo's artifact directories because Rust 1.101 placed dependency
archives outside `debug/deps`. Its expected refusal of an ordinary WM
launch is separate from the protected private session above.

## Bemenu needs a portable shell image path

On December 29, 2026, the Mini tried the launcher in isolation. The
Niltempus pin `2a1a73f` uses C SDK `25be47d4`. Its Mac build stopped
in `desktop_connection.c` at peer credentials and the two socket
creation flags `SOCK_NONBLOCK` and `SOCK_CLOEXEC`.

A scratch build paired Bemenu `f494e88` with the C SDK `331c4aa5`
from Hagia. Apple's Make 3.81 did not understand the target-specific
`private` rules. Compiling the launcher directly with Clang exposed
a second issue. Its idle wait uses `ppoll`. For this experiment only,
a local `pselect` wait changed the signal mask during the sleep and
a zero-timeout poll collected the event flags. The executable linked
against Homebrew's Cairo, Pango and Fontconfig libraries. It printed
help and refused to serve without a Session endpoint. The wait and
the renderer have no guest acceptance.

The launcher in `lib/renderers/sophia/files_frame.c` needs a revision
10 ring. The SDK's `src/shell_session/ring.c` calls
`sophia_ip_ring_create`. A Mac probe requested two 640 × 360 BGRA
slots. It returned `SOPHIA_IPR_REFUSED`, `errno = ENOTSUP` and fd −1,
as specified by the non-Linux branch in `src/image_producer/ring.c`.
The SDK's experimental Mach storage is separate from this API.

Keep the desktop pins unchanged. Before wiring Super+Space, test a
protected shell producer and reader using the portable pixel path in
[Sophia t461](https://github.com/sophia-org/sophia/blob/master/docs/notes/plans/93fqmk14-critical-path-to-portable-shared-pixel-memory-and-native-application-windows.md#t461).
Then check the launcher with a small approved catalog and guest-built
libraries. No menu or panel was shown in this experiment.

## Bemenu CPU preview

On December 29, 2026, the Mini displayed the [standalone preview](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#preview-bemenu-on-the-full-image)
on the full ARM64 guest with Sophia `15cc49b7f` and the Niltempus
Bemenu pin `2a1a73fbec1e0c5552d965b3b7aa3fd6b2e4977b`. Bemenu's
`lib/renderers/sophia/raster.c` measures text through Pango and paints
with Cairo. [Lom uses Vello](../../lom-content.md).

The guest supplied the libraries and Inter fonts. The preview used
Bemenu's menu, font setup, semantic input and CPU raster code. The
preview harness supplied the four labels and translated the virtual
keyboard and tablet events. It never connected to a desktop or
requested a launch. The full guest's fixed boot hook copied three
unused empty files in place of the WM, profile and keyboard library.

The check read all 1280 × 800 pixels from QEMU, verified the margins
and doubled pixels, and compared the reconstructed RGB checksum with
the guest's 640 × 360 raster. It also checked text and highlight colors
in each row. Space moved the highlight from Terminal to Calculator.
A tablet click selected Text Editor. Reset restored the exact Terminal
frame. Escape ended the guest test.

In a visible Cocoa window, two Space presses selected Calculator and
then Files. R restored the first frame and Return ended the run.
Calculator's PNG matched the headless capture byte for byte. The Mini
keeps it at `~/.local/state/sophia-mini/puredarwin/menu/selection.png`.

This leaves the revision 10 ring refusal unchanged. Super+Space, a
Session-supplied catalog, protected presentation over the desktop,
focus restoration and application launch still require a shell test.

## Bemenu shell refusal

On December 29, 2026, the [launcher check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#check-bemenu-when-the-shell-refuses-access)
passed on the Mini and in QEMU on the stock full ARM64 guest. Crunch
passed Bemenu's Linux `make check-sophia EXTRA_WARNINGS=-Werror` with
its own SDK pin. The four-frame CPU preview also passed again.

The Mac built [Bemenu 63fdce0](https://github.com/sophia-org/bemenu/commit/63fdce07cf3ed954c6577809490a6b8631c4a942)
with [C SDK 331c4aa5](https://github.com/sophia-org/sophia-desktop-sdk-c/commit/331c4aa5a4bec4f17d2890932aff62fe652289e8)
in a temporary directory. The Darwin service wakes `poll` through a
pipe when it receives a stop signal. Its font scan starts at
`/System/Library/Fonts`. The first trial linked Homebrew's HarfBuzz
directly and dyld could not find `/usr/lib/libharfbuzz.0.dylib`.
Linking only the libraries the launcher uses let the guest load its
own dependencies.

Sophia `15cc49b7f` ran the test through the full image's control hook.
The test occupied the hook's `rust-launch` slot. The two unused probe
files were empty. The SHA256 of `stock.qcow2` was
`6c169e4aa17b7f928b3c0e92867e98d12476ae745cd7b937f4fa6402eb7998fe`.
The guest launcher SHA256 was
`83f8cafaf1a932a79af82a1f436ecb5963632306cc3295c9ba5f2c0109561fb3`.
The peer SHA256 was
`693b24e48c868c109f82f388bd18d62e2663d87b3bc0e465dddb9cf505b4f1c6`.

The peer started `bemenu-sophia --serve` with a private shell socket
and an inherited relay. It saw both 9P2000.L version exchanges, a walk
to the relay's `rpc` file and a shell `Tauth` naming `launcher`. On
`EACCES` the process exited with status 1. Neither stream carried
another request and no new connection arrived. On a fresh launch the
peer sent SIGTERM during authentication. Bemenu exited with status 0.

The peer supplied the relay responses. It issued no credentials.
This leaves positive Factotum admission, confinement, the portable
image path, focus and catalog activation untested by this check.

## Protected launcher login

On December 29, 2026, the [protected check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#authenticate-the-protected-launcher)
passed on macOS and the full ARM64 development guest. Sophia
`962c10f3b` launched [Bemenu's headless client](https://github.com/sophia-org/bemenu/commit/1db9565285986595aa41405715e820e1a465557e)
with the C SDK at `331c4aa5`. The development kernel and compiler came
from PureDarwin `5fce239` and the guest launcher from Procage `2c8188c`.

The client shares `files_login.c` with `bemenu-sophia --serve`. The
test entry point takes two private streams instead of a socket path.
The Session fixture starts the child with only the metadata shell role.
Its 9P server saw the first walk to `api` on the authenticated root.
Factotum confirmed a fresh launch on restart. The owner retired both
launches and refused stale access. The full executable still passed
the separate refusal test on macOS and the stock guest.

An earlier headless build linked the graphics libraries. The Mac
verified its signature, but the guest reported `cs_invalid_page`.
Changing the signing page size and linking directly against guest
library names both reproduced the warning. The final headless build
uses only libSystem and the static SDK. No signing warning appeared.
This leaves the cause in the graphics build open.

| Artifact | SHA256 |
| --- | --- |
| Headless client | `f2db5cca5aa906e5a6a7b4e43277c87f3aadf6b5ad24e3ebc05b66e1917b0719` |
| Mac owner | `b1c5429f3a65a13d6fb88f205e1e4e9bd3bec1e2492a096f6dd692ff0d032ca7` |
| Guest owner | `40dabbe7e7d4687e66a5ebdbbb5b274e899c5c68532e2250b8b4760edde25c66` |

The first test root had no `api` file. That run ended at the first
authenticated request.

## Protected launcher negotiation

On December 29, 2026, the [protected check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#authenticate-the-protected-launcher)
passed on macOS and the full ARM64 development guest. Sophia
[`4a9a12b76`](https://github.com/sophia-org/sophia/commit/4a9a12b76e5ea227dd0ad0d38d46823b9097c527)
served the shell export. Both headless clients used Bemenu
[`30c70c3`](https://github.com/sophia-org/bemenu/commit/30c70c3a919e51e386f2f6718fdb3599eb6aeede)
and C SDK `331c4aa5` with the same kernel, compiler and Procage fork
as the login test.

The revision 7 test client read the welcome and limits and acknowledged
the journal on both launches. The owner rejected stale authority on
restart and released each reservation. The SDK can report
`SOPHIA_9P_BUSY` while an acknowledgement is in flight. The test client
keeps dispatching until the owner observes the acknowledgement.

The normal revision 10 offer requires the owned ring. Sophia refused
it because this guest has no authenticated image channel. No client
retried at a lower revision. The full executable passed its separate
authentication refusal test on macOS and the stock guest. The desktop
pins stayed put.

| Artifact | SHA256 |
| --- | --- |
| Revision 7 client | `3da67e1b903178efcbaaa6503c96e0c0120a0be9f9b0cc54d3b757db5a844498` |
| Revision 10 client | `439b1a6ca26fec8a0dadfe73cb7f6888ff188574e7a3f933dcf7c9e41d64f7c6` |
| Mac owner | `66c7afe8fe323e22633714ed0d37ed99090de26be861ce528ee464012a258380` |
| Guest owner | `2ac1ff4798e54dbd84cfab1494ee18e4c45124423af87d8210fd5f4555b87a40` |

No signing warning appeared in the protected run. Protected pixels,
input and catalog activation remain open.

## Protected launcher allocation

On December 29, 2026, the [protected check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#authenticate-the-protected-launcher)
passed on macOS and the full ARM64 development guest. Sophia
[`bc45ed9f7`](https://github.com/sophia-org/sophia/commit/bc45ed9f7bd38e0dc7e79509017cb7ebdaa126be)
supplied the opening, catalog and display facts. Bemenu
[`0e02174`](https://github.com/sophia-org/bemenu/commit/0e02174a0c69f1643773e3c918132a1d67ea59e0)
used its normal catalog, menu, sizing and geometry code in a revision 7
test client. The kernel, compiler, Procage fork and C SDK matched the
negotiation run.

Each catalog offered two labels. Only one was available. Bemenu checked
that only that item appeared in its model and that the selected slot
belonged to this connection and catalog generation. At unit scale,
the 50 percent coverage limit bounded the requested height.

| Launch | Selected label | Supplied output | Acknowledged surface |
| --- | --- | --- | --- |
| 1 | Editor | 640 × 360 | 640 × 180 |
| 2 | Viewer | 480 × 320 | 480 × 160 |

Two disposable Mac builds expected the wrong label or height. Neither
passed. The normal revision 10 request still failed without the image
channel. The regular executable passed the separate authentication
refusal test on macOS and the stock guest.

| Artifact | SHA256 |
| --- | --- |
| Revision 7 client | `6d1e66391823e7e109f1cf70cde19018c3b0b6d2c28b32b0a9255cb7770b8dd2` |
| Revision 10 client | `5b587f44a09b8d3e2a9667872c25dc2bd82cf5679256aa9f4cbeb6a560c40741` |
| Mac owner | `1779fd58b30eaa186be58c8140fd8d716902b3df2138e74410762e713d0822a4` |
| Guest owner | `04fd33df482a357cb339f8ed8bc1ea569daf14214dd6f3ebc408c874fb0d9f7a` |

The protected check still ends before painting. The standalone CPU
preview exercises the raster separately. Neither run establishes
protected pixel delivery, keyboard focus or activation.

## Policy over 9P on the full guest

2026-12-30. The [private policy check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#check-hagia-policy-over-9p)
passed on the existing full ARM64 development guest. The stock control
refused the unsupported launch. Both Hagia processes activated policy
and the four display readbacks matched. Focus went left, right, right,
left across startup, Super+l, replacement and Super+h. With no checkpoint
Hagia placed the columns at x coordinates 0 and 316 after replacement,
then 8 and 324 after Super+h. Session retained scene focus. A fresh
process does not imply a reset scene.

## Checkpoint over 9P on the full guest

2026-12-30. The [two recovery checks](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#recover-hagia-over-9p)
ran on Apple silicon under QEMU with the full ARM64 bundle. Both stock
boots compiled a sandbox profile and refused the unsupported grant.
The protected launches used the existing development kernel from
`5fce239`, PureDarwin `b6c30b345a` and Procage `95702b79db`.
Sophia `04bbb48def` and Hagia `de634da711` used the
private C SDK fixture `c31a9a00a6`. The guest
build used Nim 2.4.4 with `puredarwin`, `sophiaPrivateWm`, `sophiaPolicy9p`,
`sophiaCheckpoint9p` and the explicit `sophiaCheckpointSdk` checkout.

All 12 workspace frames matched. Hagia restarted on empty workspace 2.
Super+1 returned to the three columns at x = −308, 8 and 324, with focus
on the right. Super+h twice scrolled back and a click focused the middle
column. The rejection peer made an invalid proposal in cycle 3. No save
was recorded for it. The replacement restored x = 8, 324 and 640 and
middle focus until a fresh Super+l. All five frames matched. Both runs
retired both launches and exited successfully.

The policy-only and file-backed rejection controls passed separately.
Only the WM restarted. Persistence across Session exit, physical input
and stock kernel enforcement remain open.

| Artifact | SHA256 |
| --- | --- |
| Stock disk | `6c169e4aa17b7f928b3c0e92867e98d12476ae745cd7b937f4fa6402eb7998fe` |
| Development disk | `97ad0ca8af6266ac7397254c58cac5f56493c7c03d7fc51048afc8af5324bc97` |
| Development kernel | `d7ce119b2aeacff9343980a99fde51184618819c8c5e964a4f22d1eadc01b676` |
| Channel profile | `15198f10113d90ae21769bf68abd398b9f6b699bbf97b072097906a5ebf96a69` |
| Desktop profile | `ba75e804cbb33f3ddca4425e973fb215770d9d52519ecb661763e2e9e40ca43a` |
| Hagia | `3234348fe1d2d45b84bd9f516270475401de10defd432d52e4c13c4d6445b5e6` |
| Rejection peer | `06e91f70b8ce13adbcb6ddc2965e9475b7beb6436a551c53a84549c00f5a0719` |
| Session payload | `6f2540136cd1fc18b3eb9e688d2da81e91d4296023cbbf172c49e9759c8b093b` |
| Display bridge | `a42d0f8c2257077fcd5a499d6736fcd589eac914102b86a818b367efe0e56b7d` |

## Linux WM control

2026-12-30. The [Linux comparison](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#compare-the-same-hagia-launch-on-linux)
passed on Crunch with Sophia `b458c59290`, Hagia `8f648b5` and C SDK
`c31a9a0`. GCC needed a const vector of names in the single-name walk.
The updated binding passed the full ARM64 guest recovery check again.

In twelve headless runs the private 9P service carried all 60 checkpoints.
The replacement restored columns at x = −308, 8 and 324 with focus on the
right and a byte-identical frame. In 20 of the 24 retirements Hagia logged
a stale pending read after Session began revocation. All 24 launches had
live authority before that point. Bubblewrap provided Linux isolation.

## Direct Linux launch

2026-12-30. The [private comparison](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#compare-the-same-hagia-launch-on-linux)
passed on Crunch with Sophia `9d997ce04`, Hagia `8f648b5`, C SDK
`c31a9a0` and the profile from Niltempus `2d8c830`. Only the executable
path changed in the profile. The new path used Landlock and seccomp.
The control used Bubblewrap 0.13.1.

Twelve pairs restored the same scrolled layout at x = −308, 8 and 324
with focus on the right. Before and after the focus action the 640 by 360
CPU frames matched byte for byte. Each launcher saved 60 checkpoints
and retired 24 processes. The test used no seat, guest or live desktop.

| Input | SHA-256 |
| --- | --- |
| Linux Hagia | `7639976a5e50949c789b83ef95f9748d4e08f9b57540907d0ed5b870b51599b3` |
| Profile with temporary executable path | `82069cbf2cb4c90f5314a5cd3d5774f615fe9ea6cd665f0eab68df5cda5ef79b` |

Bean-void passed twelve pairs first with the Crunch binaries and then
with its own build of Sophia `a44283666`. Rebuilding Hagia on Crunch
against C SDK `aef70c9` gave the same binary hash. The second Bean-void
profile, with its own temporary WM path, had SHA-256
`f93ab8cf8187ebd608cedb4d2eded312144ee8c3c55713860be9ef023ac06f90`.
Use `umask 077` before creating the profile and binary. The test on
WSL2 correctly refused group-writable inputs.

## Normal Session on Linux

2026-12-30. The [two-window check](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md#two-x-windows-in-a-normal-linux-session)
passed on Void `6.18.71_1` on the x13 and in two KVM guests there,
Debian 13.8 `6.12.122+deb13-amd64` and Arch `7.3.11-arch1-2`.
Bean-void built Sophia `63c36c81f`. Crunch built Hagia `8f648b5` against
C SDK `aef70c9`. The same three binaries ran on all three systems.

| Input | SHA-256 |
| --- | --- |
| Sophia | `65ccf1a19f975f8fcd29cecf830c6f5f4f1ee7d213658655efbaf0ea1ad0453b` |
| Factotum | `9f4e6aa76d6ddc8b507b1d20455beeeb8c10faa0a698a047fe8182892fd74b7d` |
| Hagia | `ed78c12d7381ec5c2c16cf63309a5268185db2ee1c4a78b6833ee20ef82c5188` |

Four runs on each system gave 24 Sessions. Each started the WM twice
through Factotum. The two X windows measured 626 by 702 at (9, 9) and
(645, 9). They kept those positions and focus stayed on the second
window after replacement. Every Session logged out cleanly. On all
three systems the direct launch refused an executable with mode
`0770` before the WM became ready.

The PureDarwin profile assigns workspaces to an output key. The Linux
headless Session supplies no connector key. Hagia rejected that
combination under both launchers. The test therefore uses an unassigned
profile on its one virtual display. It exercises the WM and two X
windows only. The installed desktop and the PureDarwin profile are
unchanged.
