---
id: qv6bqrkv
date: 2026-12-29
kind: plan
tags: [plan, milestone, puredarwin]
---
# Bring Niltempus to PureDarwin

## First experiment

**Can a separately launched Hagia commit a scroller layout through a real
Sophia Session on PureDarwin?** Use one virtual output and two synthetic
surfaces. Start headless so a failed launch cannot be mistaken for a
rendering bug. A visible follow-up must show that the committed layout
drives the guest display.

The [desktop decision](../decisions/ae6xvjl5-keep-the-niltempus-desktop-on-puredarwin.md)
explains the choice of components. Check the [starting evidence](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md)
before selecting source revisions.

### Run the two-window demo

Use an Apple silicon Mac with Nim 2.4.4 and the prerequisites in Sophia's
`docs/puredarwin-vm.md`. Build the development kernel as described in
Sophia's Procage plan. The pinned release kernel refuses the required
grant. For the [tested revisions](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#protected-two-window-session),
run from the Niltempus checkout with the five paths in this order.

```sh
python3 -B tools/puredarwin/session.py "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
python3 -B tools/puredarwin/session.py --check "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
```

Click a column or use Super+h and Super+l. The gold border follows
focus. R replaces Hagia while Sophia keeps the scene. Escape or Return
ends the guest. The second command checks the virtual display without
opening a window. Allow time for a 47-second idle check.

The launcher builds a private copy of Hagia, substitutes `/wm` for
`/hagia` in a temporary guest profile and calls Sophia's runner. It leaves
the installed desktop, pins and original disk alone. The two-window check
ends after focus, recovery and shutdown. Use the [workspace check](#switch-workspaces)
for the three-workspace run. Use the [rejection check](#reject-a-layout) for
an invalid projection. Other desktop roles remain follow-ups.

### Repeat on the full ARM64 image

Prepare `image-arm64-virt-full` using the instructions in Sophia's
`docs/puredarwin-vm.md`. Set `BUNDLE` to the local copy on the Mac.
Keep all five source and kernel arguments unchanged.

```sh
python3 -B tools/puredarwin/session.py --check --full "$BUNDLE" "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
python3 -B tools/puredarwin/session.py --full "$BUNDLE" "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
python3 -B tools/puredarwin/session.py --check --minimal "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
```

The first command checks the guest library and the upstream kernel's
refusal before it starts the protected session with the development
kernel. Require the same six display matches and both launch retirements.
Use the second command for a visible run. The third repeats the original
control. The [full runs passed](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#full-arm64-acceptance).
On the Mini, `~/.local/state/sophia-mini/puredarwin/session/start`
selects the full bundle by default. Add `--check` to automate the two
boots or `--minimal` to return to the smaller disk. The portable
`session.py` command still needs `--full "$BUNDLE"` to select that image.

The test disables Argon and console login in a disposable copy. It
does not install Hagia as a login session.

### Scroll three columns

On the Mini, start the demo and press 3. Hagia inserts the new green
column to the right of the focused one. With the first column focused
at startup, Super+l brings the original right column back into view.
Use Super+h twice to return to the original left column. Click a visible
column to focus it. Press R while scrolled to check recovery.

```sh
~/.local/state/sophia-mini/puredarwin/session/start --scroll-check
python3 -B tools/puredarwin/session.py --scroll-check --full "$BUNDLE" "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
```

The check compares ten complete frames. It checks the display positions
of all three columns, including the one beyond the output edge, and
requires the focused column to stay fully visible. Use `--check` for the
original two-window control.

### Switch workspaces

Press 3 and Super+l to bring the red column into view. Super+2 and
Super+3 each show an empty workspace. Super+1 should restore the red
column with its gold border on the right. Repeat after pressing R on
workspace 2.

```sh
~/.local/state/sophia-mini/puredarwin/session/start --workspace-check
python3 -B tools/puredarwin/session.py --workspace-check --full "$BUNDLE" "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
```

The check compares twelve complete frames and all three workspace
indicators on every step. It ends by moving left twice and clicking
the green column. Add `--minimal` to the Mini launcher to repeat the
check on the smaller disk.

### Reject a layout

```sh
~/.local/state/sophia-mini/puredarwin/session/start --rejection-check
python3 -B tools/puredarwin/session.py --rejection-check --full "$BUNDLE" "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
```

Only this run builds `rejection_peer.nim` as the WM. The peer uses
Hagia's policy loop and the same SDK. On the first Super+l it submits
one placement for a state generation that does not exist. Both ends
must see `RejectedInvalid`. Green must keep focus until the second
Super+l succeeds. Restart the WM with red focused and click green.

### Preview Bemenu on the full image

The standalone preview shows four sample labels. Press Space to move
the highlight, click a row to select it, or press R to reset. Return
and Escape both quit. Nothing launches.

```sh
~/.local/state/sophia-mini/puredarwin/menu/start
~/.local/state/sophia-mini/puredarwin/menu/start --check
```

On another Apple silicon Mac, use Sophia's full guest prerequisites
and a clean checkout of the Bemenu revision in `flake.lock`. The build
also needs pkg-config, Cairo, Pango and Fontconfig. From Niltempus run

```sh
python3 -B tools/puredarwin/menu.py "$SOPHIA" "$BEMENU" "$KC" "$BUNDLE"
python3 -B tools/puredarwin/menu.py --check --capture selection.png "$SOPHIA" "$BEMENU" "$KC" "$BUNDLE"
python3 -B -m unittest discover -s tools/puredarwin
```

The optional capture needs a new path. The runner builds Bemenu's
menu, input and raster code with the host headers and links the guest
executable to the full image's libraries. It uses the virtual display
directly. The [preview results](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#bemenu-cpu-preview)
cover rendering and input. The authenticated launcher still needs the
shared pixel path described below.

### Check Bemenu when the shell refuses access

Run the real launcher against a refusing test peer on macOS and in
a fresh overlay of the stock full ARM64 image. The check is headless.
On the Mini run

```sh
~/.local/state/sophia-mini/puredarwin/shell/start
```

Elsewhere use the preview prerequisites, Python 3.12 or later and
local clones of [Bemenu](https://github.com/sophia-org/bemenu)
and the [C SDK](https://github.com/sophia-org/sophia-desktop-sdk-c).
The runner exports two fixed revisions from Git, so each clone needs
the relevant history. The current branches and desktop pins stay put.

```sh
python3 -B tools/puredarwin/launcher.py "$SOPHIA" "$BEMENU" "$SDK" "$KC" "$BUNDLE"
```

The peer must see a `shell` / `launcher` authentication request and
refuse it. Bemenu must close both streams without retrying. On a second
run, stop Bemenu with the request still pending. It must exit cleanly.
The [results](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#bemenu-shell-refusal)
cover client behavior. Check the successful attach separately.

### Authenticate the protected launcher

On the Mini run

```sh
~/.local/state/sophia-mini/puredarwin/shell/attach/start
```

Elsewhere use the same clones as the refusal test and the full guest
build prerequisites. Use Sophia `bc45ed9f7` or later, PureDarwin
`5fce239` and the Procage fork at `2c8188c`. The development guest
uses the single-program sandbox. Set `KC` to its kernel collection.

```sh
python3 -B tools/puredarwin/attach.py "$SOPHIA" "$BEMENU" "$SDK" "$PD" "$PROCAGE" "$KC" "$BUNDLE"
```

The runner builds two headless clients from the same Bemenu sources.
The revision 7 test client must authenticate, read `api`, negotiate
the launcher role and check the welcome and limits before acknowledging
them. It must install the catalog, check the selected item against the
current opening and request a surface. Verify the grant before sending
its acknowledgement. Repeat with a new Factotum registration, a different
output and a different available item. The old authority must fail.
The second client uses the installed launcher's revision 10 offer.
Without an image channel Sophia must refuse it. Require all three
launches to retire and reject any guest code-signing error.
See the [results](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#protected-launcher-allocation).

Next, verify a CPU image from the protected launcher using Sophia's
portable pixel work. Keep the installed launcher's requirements intact.
Check the shortcut and catalog actions once pixels reach the guest.

### Portable Session prerequisite

Keep the Linux launcher and add host implementations behind the same
Session checks. Each must restrict the child before client code runs,
pass the launch channel, establish the supervised role's identity and
withdraw authority on exit. Run the same headless test on Linux and on
each new host. An ordinary application login cannot authorize a WM.
Keep a missing host operation visible as a refusal.

The [December controls](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#current-hagia-and-the-launch-boundary)
reached this refusal on macOS and PureDarwin. The private guest check
now exercises a protected alternative. The installed launcher still
needs its own qualification.

### Establish the controls

From a Sophia checkout containing the local VM commit, on the Apple
silicon Mac, follow the prerequisites in `docs/puredarwin-vm.md` and run

```sh
git rev-parse HEAD
git status --short
tools/darwin/run desktop-check
```

Keep that guest image and kernel fixed. Save the exit status and frame
digests. Use a separate worktree for the Darwin Session changes. Keep the
existing VM test as a control throughout the port.

In a clean build directory, compare the pinned Hagia with the newer
Darwin-capable revision in the starting evidence. Inspect each binary's
dynamic dependencies with `otool -L`. Check that the selected binary
loads in the guest, validates the staged policy, obtains OS entropy
and stops on SIGTERM. Repeat the 64 selected checks and record any
change to the test set. Apply an old workaround only after reproducing
its failure. Keep any Nim library changes private to the build.

### Prove the Session connection

1. Derive a disposable profile from [desktop.kdl](../../../profiles/desktop.kdl).
   Keep scroller, three workspaces on one output and the column bindings.
   Leave out the second output, PCI filters, host administration, startup
   applications and GPU requests. Use a private test session with no
   access to the installed login. Have Sophia stage the policy for Hagia.
2. Exercise Sophia's real WM service on macOS first, then inside the
   guest. Identify which launch, child identity, wakeup or lifetime
   operations still require Linux. Isolate each missing host operation in
   Sophia. A scripted peer can narrow a failure but cannot pass this test.
3. Have Session register and supervise Hagia, then authenticate through
   Factotum and attach to the WM export over 9P2000.L. Verify negotiation,
   profile activation and committed configuration before the first cycle.
   Refuse an unauthenticated attach. Stop here if authentication cannot
   be established.
4. Supply two opaque layout nodes. Record Hagia's submitted projection,
   the committed outcome and the resulting Engine layout. Exercise
   `focus-column-next` and `focus-column-prev`. Match focused handles
   and geometry to each committed result. Keep titles, application
   identifiers and pixels out of Hagia.
5. Exercise an invalid projection with a controlled test peer in a
   separate run. Require `RejectedInvalid` and unchanged committed state.
   Restart Hagia through Session. Require a fresh authenticated epoch,
   refusal of the old connection and a new committed layout. On shutdown,
   reap the child and verify the private endpoints are gone.

Follow Sophia's [WM startup and outcomes](https://github.com/sophia-org/sophia/blob/master/docs/sophia-wm-files.md#start-up-order)
and [launch authentication](https://github.com/sophia-org/sophia/blob/master/docs/factotum-launch-authentication.md).
Reuse cases from the [offline lifecycle work](../../wm-lifecycle.md).
The [physical gates](../../hagia-gates.md) remain separate.

### Show the result

Keep the guest framebuffer and virtual USB devices. Replace the example's
fixed placements with committed Engine geometry. Route keyboard and
pointer input through Sophia. Show two columns, then a third to force
scrolling at the profile's half-width setting. Switch workspaces and
return. Verify the active column, visible bounds and focus marker
against the committed state after each action. Repeat after WM restart.

Save source revisions, local changes, build flags, SDK and profile
digests, guest and binary hashes, outcomes, geometry, frame comparisons
and teardown results. Record macOS, headless guest and visible guest
results separately. A VM pass does not qualify hardware or a real login.

## After the first experiment

| Milestone | What demonstrates success |
| --- | --- |
| Bemenu | Use the authenticated shell role with GPU access denied. Super+Space opens the menu, Escape restores focus, and selecting one approved entry launches it exactly once. Use a small guest catalog. |
| Lom | Try CPU presentation through a supported shell image path. Reserve the top 24 pixels, verify the scroller respects the work area, then restart the panel without disturbing application focus. The daily profile currently requests direct GPU access. |
| PureDarwin applications | Supply an X11-enabled framework build and a guest Sophia X11 endpoint. Try Calculator with `PD_WINDOWSERVER=x11`. Verify map, keyboard input, resize, redraw and close. Record the first missing library, request or extension on failure. |
| Native application backend | Review a PureDarwin WindowServer backend only after measuring the X11 result and checking Sophia's supported native window, input, pixel and lifetime contracts. Keep clipboard and drag transfers under portal authority. |
| Login and packaging | Build a reproducible guest image from reviewed pins. Qualify lock, recovery, logout and rollback before proposing it for daily use. |

Bemenu and Lom both need a working shell presentation path. GPU denial
alone does not provide one. Coordinate with Sophia's
[portable pixel and shell work](https://github.com/sophia-org/sophia/blob/master/docs/notes/plans/93fqmk14-critical-path-to-portable-shared-pixel-memory-and-native-application-windows.md#t461).
The WM experiment can proceed independently. An X11 probe can run as soon
as the guest has the necessary libraries and X server. PureDarwin's
[backend selector](https://github.com/PureDarwin/PureDarwin/blob/main/src/Frameworks/WindowServer/rpc_select.c)
shows how to select X11. It does not establish application compatibility.

## Check Hagia policy over 9P

Use the full bundle and paired Sophia and Hagia checkouts that support the
private policy file. Run from the Niltempus checkout.

```sh
python3 -B tools/puredarwin/session.py --policy-check --full "$BUNDLE" \
    "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
```

This mode adds `-d:sophiaPolicy9p` to the private Hagia build. It checks
conflicting launch settings on the host, stock kernel refusal and two
protected launches in the development guest. Each Hagia reads its policy
from the authenticated WM root. Neither receives a candidate path or
checkpoint directory. Check the column dimensions, gap, focus and display
readback before and after replacement. Use `--check` for exact recovery
from a file checkpoint.

## Recover Hagia over 9P

Use the same full ARM64 bundle and the paired private builds. Set
`C_SDK` to a separate C SDK checkout at
`c31a9a00a694d00931cedbebb89ea5d5c170d129`. These two tests opt into that
SDK's uninstalled checkpoint extension. Leave the vendored SDK intact.

```sh
python3 -B tools/puredarwin/session.py --checkpoint-check "$C_SDK" \
    --full "$BUNDLE" "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
python3 -B tools/puredarwin/session.py --checkpoint-rejection-check "$C_SDK" \
    --full "$BUNDLE" "$SOPHIA" "$HAGIA" "$PD" "$PROCAGE" "$KC"
```

The first run restarts Hagia on empty workspace 2 and returns to the
scrolled workspace. The second uses a disposable peer that changes the
first action's surface generation. Restart immediately after rejection.
Require the last committed layout until a new Super+l. Both scenarios
check workspace indicators, geometry, focus, display readback and
retirement. Neither grants a host path for the policy or checkpoint.
Keep `--policy-check` and the file-based `--rejection-check` as controls.
See the [guest results](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#checkpoint-over-9p-on-the-full-guest).

## Compare the same Hagia launch on Linux

Use the private branches of Sophia `63c36c81f`, Hagia `8f648b5`
and C SDK `aef70c9` or compatible revisions. Set `SOPHIA`, `HAGIA` and
`C_SDK` to absolute checkout paths. Use an ordinary user on Crunch or a
matching x86-64 Linux host with Landlock ABI 6 or later, seccomp,
procfs, pidfds, Bubblewrap and unprivileged user and mount namespaces.
The loader must resolve beside the host glibc and libm files.
Start in the Niltempus checkout.

```sh
(
    set -eu
    umask 077
    run=$(mktemp -d)
    trap 'rm -rf -- "$run"' EXIT
    (cd "$HAGIA" && nim c --hints:off --path:src \
        -d:sophiaPrivateWm -d:sophiaPolicy9p -d:sophiaCheckpoint9p \
        -d:sophiaCheckpointSdk="$C_SDK" --nimcache:"$run/cache" \
        --out:"$run/wm" src/hagia.nim)
    sed "s|window-manager \"/hagia\"|window-manager \"$run/wm\"|" \
        tools/puredarwin/desktop.kdl > "$run/profile.kdl"
    check=$PWD/tools/check_private_wm_session.py
    cd "$SOPHIA"
    export SOPHIA_PRIVATE_PROFILE="$run/profile.kdl"
    export SOPHIA_PRIVATE_ACTION=focus-column-next
    cargo-slot sophia cargo test --locked --offline -p sophia-session --lib \
        --all-features private_linux_wm -- --include-ignored --nocapture
    cargo-slot sophia bash -ec '
        cargo build --locked --offline -p sophia-cli -p sophia-factotum \
            --features sophia-cli/experimental-linux-wm
        python3 "$1" "$CARGO_TARGET_DIR/debug" "$2"
    ' bash "$check" "$run/wm"
)
```

Session supplies policy and checkpoints over the authenticated WM
stream. In the [paired run](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#direct-linux-launch),
Sophia starts Hagia directly and again under Bubblewrap. Each path
replaces the WM once. Check both frames across launchers and the
restored scroll and focus after replacement. To run just the original
control, replace `private_linux_wm` with `a_private_wm_recovers_over_bubblewrap`.
The installed desktop still uses Bubblewrap.

### Two X windows in a normal Linux Session

The [Session check](../../../tools/check_private_wm_session.py) needs
Python 3.9 or later, libX11, xterm, a writable X socket directory and a protected
PAM service file for `other`. It gives the test a private home and
runtime directory and a new display. The PAM helper is `/usr/bin/false`.
The test exercises launch authentication only. It has no physical input,
scanout or login screen.

The command uses a separate scroller profile without physical
connector assignments. It maps and paints two X windows, waits for
Hagia to place and focus them and asks Sophia to restart Hagia. It
checks the second activation, both bounds and the focused window.
It logs out and repeats under Bubblewrap. See the [Linux results](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md#normal-session-on-linux).

Use `--wm-launch=native` for the direct launch. To roll back with the
same paired Hagia build, start a new Session with
`--wm-launch=private-bubblewrap`. To return to the installed desktop,
use the ordinary Hagia binary and profile and omit `--wm-launch`.
The private WM takes no arguments or extra grants. Restart Session to
change the profile. A failed native launch will never select Bubblewrap.
