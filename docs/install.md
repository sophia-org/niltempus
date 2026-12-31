# Building and installing the desktop

The desktop is one Nix build of Sophia, Hagia, narthex, Konche and kleis.
Konche is both the bar and the application launcher. [release.nix](../nix/release.nix)
pins each source that changes often and holds the reviewed hash of every client
the login runs. [pull.nix](../nix/pull.nix) pins the rest. The same pins give
the same release.

```sh
nix build .#desktop        # the whole release, as one store path
nix build .#pull-default   # the release with its activation
```

A build stops when the hashes are missing or belong to other pins. It also
stops when the release, its profile or anything it can reach is Lom or Bemenu,
which this desktop no longer uses. Both remain projects of their own, and their
tests in this repository run only when asked for.

`nix build` rebuilds only what changed and takes everything else from the
Nix store. A change to one component rebuilds that component and the small
derivation that lays out the release; with nothing to compile it takes about
ten seconds.

## What a release contains

The release holds the Sophia session binaries, Hagia, narthex, Konche,
kleis, the session tools and the desktop profile. It is laid out by
`cargo xtask assemble-nix` and sealed with `SHA256SUMS`. Its `manifest`
records the Sophia, Hagia, narthex and integration commits and Hagia's
vendored C SDK revision, which the build checks file by file.

The release is named by a hash of every pinned source, for example
`niltempus-ecd0f9a391d5a6fc6b30`. That name is also its directory under
`/opt/sophia-niltempus-desktop/releases`, and the profile names each
component by its path there.

## The profile

The desktop profile is `profiles/desktop.kdl`. It names the window manager
and the components as `@hagia@`, `@konche@`, `@koncheLauncher@` and `@kleis@`; the
build replaces these with the installed paths. Konche and kleis read their own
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

The daily login is installed with [its own activation](../tools/default-login/README.md).
`tools/desktop install STORE-PATH` refuses that release. It installs a release
without the protected login. It copies it to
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

To try work in progress, publish or push the commit, put its full ID in a copy
of `nix/release.nix` and pass that to `lib.pullPackages`. Use cargo or nimble in
the component's own repository to edit and recompile, and Nix to assemble the
desktop. The login runs the release's own Hagia. A personal Hagia under
`~/.local/state` is not used by this login entry.

## Graphics

Sophia is built against the Mesa that its flake pins. Their
graphics libraries find that Mesa's drivers through paths compiled into the
binaries, with no environment variables, so the desktop does not depend on the
host's graphics packages, and programs that the desktop starts keep using the
host's own.

## Matched Void pixel login

This is the desktop above, for the x86-64 Crunch login. A separate operator flake
can build another set of pins with `niltempus.lib.pullPackages`, which takes the
same `pins` and `review` as `nix/release.nix`.

Use a signed, clean Niltempus revision. Supply full GitHub commit IDs
for `sophia`, `konche` and `focus` under sophia-org. Focus comes from
the private `pinentry-sophia` repository. The operator evaluating this
profile needs GitHub SSH read access. Supply the source NAR hash in SRI
form as `focusNarHash`. Keep credentials outside the flake and store.

[The package](../nix/pull.nix) fixes the daily Hagia,
Kleis and Narthex revisions separately. Sophia must carry both reviewed
SDK snapshots. Select a Sophia revision with the `sophia-pull-popout`
package. The bar needs one output. `konche` and `konche-launcher` are scripts that
clear the environment, give the shell an empty home and name Quickshell, their
QML and their fonts by store path. Each runs as its own process. `konche-closure`
records the content hash of every store path they can reach, so review the
three files together.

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

1. Build `nix build .#pull-clients`. Review the
   sources and final post-fixup files in `result/bin`. Verify their hashes
   against `result/SHA256SUMS`.
2. Record the exact reviewed pins independently as `review`, with
   `pins` and a `clients` attribute set of lowercase SHA-256 values for
   `konche`, `konche-closure`, `konche-launcher`, `sophia-colour-c`, `sophia-colour-rs` and
   `sophia-focus-demo`, and for the providers `sophia-battery`,
   `sophia-network` and `sophia-volume`. Never have the build approve its own outputs.
   Repeating a review after a pin changes prevents stale approvals.
3. Build `desktop-pull`, `pull-login` and `pull-default` from the same
   reviewed inputs. The release checks the client bytes before and after
   assembly. The bar and launcher use CPU pixels. Check the site output profile, desktop account, user
   configuration, installed en_US.UTF-8 locale, foreground VT, elogind,
   runit and cgroup prerequisites before any operator action. Keep
   config.native.kdl and the original config.kdl separate for recovery.

Use the [dedicated activation and rollback](../tools/default-login/README.md)
for this profile. Keep the prior release, policy, GC root and independent
fallback entry. A protected release can run only while selected. The
[console switch rule](../tools/pull-vt/README.md) is a separate operator
package for this login on tty7. Its activation requires a matching active
controller and has its own rollback.

For offline controls run `nix-instantiate --eval --strict nix/check-pull.nix`,
`bash nix/test-retired.sh`,
`bash tools/pull-login/check-entry.sh` and
`node tools/pull-login/check-policy.js`. None contacts a login service.
