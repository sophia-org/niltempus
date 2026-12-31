# Building and installing the desktop

The desktop is one Nix build. Sophia, Hagia, narthex, Lom, Bemenu and kleis
are inputs of this repository's flake, and `flake.lock` records the commit
and content hash of each. Building the same lock gives the same release.

```sh
nix flake update           # optional: move every input to its branch head
nix build .#desktop        # the whole release, as one store path
tools/desktop install      # copy it into /opt and make it current
```

`nix build` rebuilds only what changed and takes everything else from the
Nix store. A change to one component rebuilds that component and the small
derivation that lays out the release; with nothing to compile it takes about
ten seconds.

## Compare the private Linux WM launchers

The three experimental packages in [wm-trial.nix](../nix/wm-trial.nix)
pin the same Sophia, Hagia, Lom, Bemenu and Kleis sources. The ordinary
`desktop` and `desktop-dock` still use `flake.lock`. Build from a clean
commit on x86-64 Linux.

```sh
native=$(nix build .#desktop-wm-native --no-link --print-out-paths)
control=$(nix build .#desktop-wm-control --no-link --print-out-paths)
fallback=$(nix build .#desktop-wm-fallback --no-link --print-out-paths)
tools/check_wm_releases.sh "$native" "$control" "$fallback"
```

The check stages all three store paths under a private installation
prefix. It verifies the files, login entry, selected WM and rollback.
It leaves the host's greeter and installed releases alone.

| Package | WM | Session option |
| --- | --- | --- |
| `desktop-wm-native` | `hagia-private` | `--wm-launch=native` |
| `desktop-wm-control` | Same private binary | `--wm-launch=private-bubblewrap` |
| `desktop-wm-fallback` | Ordinary Hagia | None |

Both private variants use the ordinary Hagia executable to check policy.
The session starts a second executable, `hagia-private`, with no arguments.
It reads its policy and checkpoint over the inherited 9P stream. The
sealed `share/sophia-niltempus-desktop/wm-launch` file records the launch
choice and the private checkpoint SDK. The manifest's C SDK entry describes
the ordinary executable. The native launcher uses the host glibc interpreter,
libc and libm. Other desktop processes still use their normal launchers.

Keep a known working release available. For an attended trial, use
`tools/desktop install "$native"` on a spare system with the login and lock
configuration in place. The daily profile expects Kitty with its
`kitten` helper, the configured browser, an installed application catalog
and private Lom and Kleis configuration files. This Sophia revision
also checks for `xterm` at startup. Each application listed in the
catalog must have a matching registration. Check the input guard, launcher, two terminals,
WM restart, lock, rejected and successful unlock, logout and a second
login. Use Ctrl+Alt+Shift+R to restart the WM. The private launchers
refuse live profile reload. Repeat with the control, then restore the
ordinary release. Switching launchers requires a new session.

### Verify watchdog recovery

Use the separate `bin/sophia-recovery-proof` entry in the trial release
on an attended test seat. It starts the same WM and desktop profile with
one terminal, an eight-second startup check and a 45-second watchdog.
Arm the independent guard when prompted and let the timer expire.
An ordinary login has no deadline. Setting a timeout on the ordinary
entry alone does not select the recovery proof.

The expected return status is 124. Verify the archived attempt as
the same user after the greeter returns.

```sh
/opt/sophia-niltempus-desktop/current/bin/sophia-verify-watchdog
```

Schema 5 stores the profile and first visible frame in `startup.log`
from Session's bounded identity journal. The verifier checks the
profile digest, launch ID, timing, readiness of every output, guard,
deadline, terminal recovery and handoff. A missing record fails the
attempt. The verifier still reads schema 4 archives.

## Qualified variants

The default and dock keep their locked Sophia, ordinary Lom, profile and
launcher. They include the raster helper when shipped by Sophia and pass
`--draw-raster=none` when absent. A build requiring the helper
calls `niltempus.lib.desktopWithDraw drawSophia` from a site flake. Pin
`drawSophia` to a revision that builds both executables in the same output.
For this explicit variant an absent helper, a separate helper path or an omitted argument fails closed.

For a sheet release use a separate reviewed site flake. Keep its lockfile and
decision records together. The desktop repository carries no site key or
extra source snapshots. The site flake can expose a package like this.

```nix
packages.x86_64-linux.desktop = niltempus.lib.desktopWithPanel {
  inherit sophia recovery panelLom;
  owner = ownerPackage;
  site = builtins.fromJSON (builtins.readFile ./site.json);
  review = builtins.fromJSON (builtins.readFile ./review.json);
};
```

- Pin all three Git inputs. Sophia must export `sophia-review`. The recovery
  Lom flake supplies `lom-lean` and `vulkan-loader`. Use a `flake = false` input
  for the sheet Lom. Its Cargo.lock must pin all eleven SDK packages to
  the official Git URL with the exact requested and resolved commit in
  [sdk-pin.nix](../nix/sdk-pin.nix). Crane vendors that lock directly.
- The site record contains exactly `service` (`sophia-panel-owner`), `socket`
  (`/run/sophia-panel/owner.sock`), `publicKey` (32 bytes in lowercase hex)
  and the lowercase SHA-256 values `ownerSha256`, `runSha256` and
  `logRunSha256` for `sophia-panel-owner`, `run` and `log-run` in the owner
  output. Never supply signing material to Nix.
- The review record contains `inputs` with a `rev` and `narHash` for each
  of the three named sources, `sdkRev` equal to
  `71b3e74ed070688f403ab1790c5543643026d93c`, `siteSha256` over `builtins.toJSON site`,
  `sessionSha256` and `entrySha256` over the files in
  [panel-review.nix](../nix/panel-review.nix), and `siblingSha256` and
  `recoverySha256` over the independently reviewed post-fixup executables.
  Record these values before assembly. Do not generate approvals from
  whatever happens to be in the current build.

Only this variant passes the three lean frame flags and binds Session to
the reviewed sibling. The default profile has one direct GPU bar and
enables content input. Session also needs exactly one published output at
selection time. Two active outputs prevent sheet selection.
The installer still handles desktop files only.
Verify owner provisioning, listener and site policy separately before
switching. A matching owner artifact cannot establish live readiness.

The sheet variant needs one active output and a single direct GPU bar.
For a managed login, check the bar's connection and grant epochs in
`${XDG_STATE_HOME:-$HOME/.local/state}/sophia/managed-session/current/notable.log`.
Require revision 17 and a sheet record with `status=shown`. The ordinary
lean recovery bar negotiates revision 13. See [Sophia's panel
guide](https://github.com/sophia-org/sophia/blob/master/docs/panel-sheet.md)
for the display and recovery rules.

Run the fixture checks from the repository root.

```sh
bash nix/check-qualified.sh
cargo test --locked --offline -p xtask --test nix_assembly
```

## What a release contains

The `desktop-dock` candidate adds Provlita to the bar and launcher:

```sh
nix build .#desktop-dock
```

It uses `profiles/provlita.kdl`, a bottom reservation of 64 pixels on each
active output, and the same pinned Vulkan loader as Lom. The package checks
Provlita's configuration and the combined desktop profile before assembly.
Its release identity includes Provlita's exact source, which is also recorded
in `share/sophia-niltempus-desktop/provlita-source`. Unavailable catalog pins
remain unavailable; the dock cannot turn a configured label into launch authority.

This is the t252 acceptance candidate. Building it does not install it or
establish GPU, native input, performance or attended acceptance. `desktop`
retains the two-component baseline while those gates run.

The release holds the Sophia session binaries, Hagia and narthex, Lom,
Bemenu, kleis, the session tools and the desktop profile. It is laid out by
`cargo xtask assemble-nix` and sealed with `SHA256SUMS`. Its `manifest`
records the Sophia, Hagia, narthex and integration commits and Hagia's
vendored C SDK revision, which the build checks file by file.

The release is named by a hash of every locked input, for example
`niltempus-ecd0f9a391d5a6fc6b30`. That name is also its directory under
`/opt/sophia-niltempus-desktop/releases`, and the profile names each
component by its path there.

## The profile

The desktop profile is `profiles/desktop.kdl`. It names the window manager
and the components as `@hagia@`, `@lom@`, `@bemenu@` and `@kleis@`; the build
replaces these with the installed paths. Lom and kleis read their own
configuration files from your home directory at login.

Before the release is laid out, the build checks the profile with Sophia
(`sophia config check-session-profile`) and checks Hagia's policy, as the
login does. The build cannot read your home directory, so in that check each
component's configuration file is an empty stand-in; only its presence is
checked there.

The daily layout prefers DP-1 at 2560x1440, 120 Hz, with workspaces 1 through 6.
Its adaptive output policy resolves available outputs before activating heads.
If the preferred output is absent, one eligible connected output receives the
desktop and workspace affinity 1. The current fallback is retained while it
remains eligible; DP-1's return restores its preferences and affinity. Other
unnamed outputs remain disabled ordinarily, and HDMI-A-2 is explicitly disabled.

Unsupported preferences use advertised safe settings without changing the
profile. A fallback normally uses the monitor's preferred timing with VRR off.
A hardware refusal permits one conservative attempt on one complete logical
output group at an advertised timing near 60 Hz, unit scale and VRR off.
With no usable output, startup waits before launching applications; a running
session retains its application and workspace state while waiting for return.
A settings reload that would leave a working desktop without an output is
declined. These paths still need attended acceptance on the installed release.

The session also excludes the development GPU by its exact udev identity,
`pci-0000:16:00.0`, before opening KMS or render nodes. This is separate from
disabling a connector. Keep the host's iGPU seat1 rule as well; the profile
exclusion only narrows which devices this desktop may use. Another KMS session
still needs separate card and seat/VT ownership. The profile and the Sophia
version that understands it must be released together.

## Installing

`tools/desktop install` builds the release, copies it to
`/opt/sophia-niltempus-desktop/releases/<name>`, and makes it `current`; the
release that was current becomes `previous`. It asks for sudo for the copy.
Log out and log in again to use the new release.

The copy belongs to root and no one else can write it, because Sophia's PAM
helper refuses to start under a directory that others can write, and the Nix
store is one. Before switching, the script compares the copy with the store
path, file for file and executable for executable, and refuses a copy that
differs. A release directory that is already there must match its store path
the same way; a damaged one is refused until it is removed. Each link is
replaced by renaming a complete new link over it.

Install, rollback and prune hold one lock, `/opt/sophia-niltempus-desktop/.lock`,
for as long as they change anything, so a second command waits for the first.
A build runs before the lock is taken. `tools/check_desktop_tool.sh` checks
all of this against a private prefix, without sudo.

The script also keeps a garbage-collection root for each installed release in
`~/.local/state/sophia-niltempus-desktop/gcroots`, so the libraries its
binaries load stay in the store, and it installs the login entry
`Sophia niltempus Desktop` into `/usr/share/wayland-sessions` when that entry
changes.

`tools/desktop install STORE-PATH` installs a release that is already built.

## Rolling back, status and pruning

```sh
tools/desktop rollback     # swap current and previous
tools/desktop status       # current and previous, with their commits
tools/desktop prune [N]    # keep current, previous and the N newest others (default 2)
```

If a login fails, switch to a text console, run `tools/desktop rollback`, and
log in again. A second rollback swaps the same two releases back.

Pruning removes old release directories and their roots. The store paths
they held are freed at the next garbage collection (`nix-collect-garbage`, or
automatically with the `min-free` and `max-free` settings in
`/etc/nix/nix.conf`).

## Working on a component

### Keep authenticated clients in the release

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

To build the desktop with work in progress, override that input:

```sh
nix build .#desktop --override-input hagia 'git+file:///home/niltempus/dev/hagia?ref=my-branch'
tools/desktop install ./result
```

The override applies to that build only; `flake.lock` is unchanged. Commit the
work first, since an input is read from its git history. Use cargo or nimble in
the component's own repository to edit and recompile; use Nix to assemble and
install the desktop.

The login runs the release's own Hagia. A personal Hagia under
`~/.local/state` is not used by this login entry; build Hagia changes into a
release as above.

## Graphics

Sophia and Lom are built against the Mesa that the flake pins. Their
graphics libraries find that Mesa's drivers through paths compiled into the
binaries, with no environment variables, so the desktop does not depend on the
host's graphics packages, and programs that the desktop starts keep using the
host's own.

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

## Matched Void pixel login

An operator flake can export the outputs of `niltempus.lib.pullPackages`
for the dedicated x86-64 Crunch login. The ordinary packages, lockfile and
three WM trials keep their own inputs and entry scripts.

```nix
packages.x86_64-linux = niltempus.lib.pullPackages {
  pins = import ./pins.nix;
  # Add this only after independent review of the installed client bytes.
  # review = import ./review.nix;
};
```

Use a signed, clean Niltempus revision. Supply full GitHub commit IDs
for `sophia`, `konche`, `bemenu` and `focus` under sophia-org. Focus comes from
the private `pinentry-sophia` repository. The operator evaluating this
profile needs GitHub SSH read access. Supply the source NAR hash in SRI
form as `focusNarHash`. Keep credentials outside the flake and store.

[The package](../nix/pull.nix) fixes the daily Hagia,
Kleis and Narthex revisions separately. Sophia must carry both reviewed
SDK snapshots. Select a Sophia revision with the `sophia-pull-popout`
package. The bar is Konche and needs one output. Its executable is a
launcher that clears the environment, gives the shell an empty home and
names Quickshell, its QML and its fonts by store path. `konche-closure`
records the content hash of every store path the launcher can reach, so
review that file and the launcher together.

Before the first login, write the bar's settings file. Session refuses to
start the desktop when it is missing.

```sh
mkdir -p ~/.config/konche
echo 'timezone America/New_York' > ~/.config/konche/settings
```

Each line holds a name and a value. `timezone` takes a name from the tz
database and is the only setting. An empty file gives a clock in UTC. The bar
reports an unknown name or zone in the session log and ignores it. The file is
read as data and no program in it is run.

A popout must fit the output, the advertised
image and scene budgets and the 1024-pixel limit on each dimension.
The bar and its popout share one pixel source. A lock dismisses the
popout and leaves the bar running.

1. In the operator flake, build `nix build .#pull-clients`. Review the
   sources and final post-fixup files in `result/bin`. Verify their hashes
   against `result/SHA256SUMS`.
2. Record the exact reviewed pins independently in `review.nix` as
   `pins` and a `clients` attribute set of lowercase SHA-256 values for
   `bemenu-sophia`, `konche`, `konche-closure`, `sophia-colour-c`, `sophia-colour-rs` and
   `sophia-focus-demo`, and for the providers `sophia-battery`,
   `sophia-network` and `sophia-volume`. Never have the build approve its own outputs.
   Repeating a review after a pin changes prevents stale approvals.
3. Build `desktop-pull`, `pull-login` and `pull-default` from the same
   reviewed inputs. The release checks the client bytes before and after
   assembly. The bar uses CPU pixels. Bemenu indexes only the four bundled
   DejaVu faces. Check the site output profile, desktop account, user
   configuration, installed en_US.UTF-8 locale, foreground VT, elogind,
   runit and cgroup prerequisites before any operator action. Keep
   config.native.kdl and the original config.kdl separate for recovery.

Use the [dedicated activation and rollback](../tools/default-login/README.md)
for this profile. Keep the prior release, policy, GC root and independent
fallback entry. A protected release can run only while selected. The
[console switch rule](../tools/pull-vt/README.md) is a separate operator
package for this login on tty7. Its activation requires a matching active
controller and has its own rollback.

Do not use this package for the WM watchdog trial. The privileged login
clears the environment. A watchdog request outside the managed group
therefore fails before pkexec, so it cannot become an ordinary login
without its deadline. The WM trials retain the normal manual recovery
guard, first-frame check and watchdog records.

For offline controls run `nix-instantiate --eval --strict nix/check-pull.nix`,
`bash tools/pull-login/check-entry.sh` and
`node tools/pull-login/check-policy.js`. None contacts a login service.
