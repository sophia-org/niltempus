---
id: utb3z9do
date: 2027-01-01
kind: plan
tags: [plan, milestone]
---
# Make Niltempus installable by anyone

## Scope and exit

### Niltempus 0.1

A person with a supported Void Linux x86-64 machine and an eligible local
account can install one signed build without editing the source or borrowing
the maintainer's profile. The two requirements are [generic defaults](#n003)
and [first installation and login](#n005). Find them with
`zk tasks ls +v0-1`. Niltempus owns that result. Sophia owns the platform
changes and its own release decision.

Record the Niltempus release ID, the exact Sophia revision and component
pins from `nix/release.nix`, and the hashes
of the installed files. The projects can start at 0.1.0 and take separate
patch releases. Recheck affected workflows when a pin changes.

Use the same package for both checks.

1. Install on a clean Void system with a different login name, UID other
   than 1000 and a different home. Start with no personal configuration,
   prior Niltempus release, saved greeter session or private build input.
   Follow the published instructions as written. Record any manual step
   they omit. An unmet prerequisite must leave the existing login usable.
2. Start the desktop. Check the defaults below, a working terminal,
   browser and launcher, lock, unlock and clean logout. Check that the
   laptop panel survives an unsupported dock and that a directly connected
   second monitor works. Record hardware observations separately from
   the guest login.
3. Keep a way back to the original login on first install. Test an upgrade
   and rollback with a real previous release separately. Retain the package
   identities, account and display conditions, observed results and limits.
   A successful build alone leaves the install check open.

### Later work

Personal overrides follow the
[accepted decision](../decisions/zhn4zqxw-ship-defaults-and-keep-personal-settings-personal.md).
Keep the existing workstation profile available until its owner can reproduce
the layout and refresh rates with [n004](#n004). Arch support and the setup
tool belong to [n006](#n006). Claim hardware support only after observing it.

## Task details

### n003

Generic defaults.

| Setting | Default |
| --- | --- |
| Monitors | Every usable monitor on, preferred mode, automatic scale |
| Workspaces | Three on each monitor, with no fixed `output-key` |
| Wallpaper | One `"*"` rule that fills any size |
| Focus | Click |
| Pointer | Adaptive speed; natural scrolling on touchpads only |
| Num Lock | Off |
| Browser | The user's default browser |
| Terminal | Kitty, or another installed terminal |
| Launcher | Applications installed for everyone, including terminal programs |
| Agent access | Off until the user allows it |
| Demo programs | Not shipped |

Layout, gaps, media keys, the lock and the other shortcuts stay.

Sophia work needed first:

- An explicit option to enable unnamed monitors. With `inherit-sophia #true` the
  [adaptive resolver](https://github.com/sophia-org/sophia/blob/393810dac8f2d8dd0dfd8f00540978a4df6aeb40/crates/sophia-config/src/output_reconcile/adaptive.rs)
  copies each monitor's current state, which may be off.
- Skip and report a monitor whose card has no render node. A DisplayLink dock
  is one. The host inventory decides this, not the configuration.
- A scrolling setting for touchpads apart from mice. Tap-to-click is already on.
- Home-relative component and lock `config` paths. A missing optional file means
  defaults.
- The host's time zone name for the bar.
- A home-relative application source, so that the launcher also lists what a user
  installs for themselves. The installed default cannot name a home directory.

Konche t002 supplies the solid background. The build refuses a home directory,
PCI address or connector name in the shipped profile.

### n004

Personal settings. Sophia's
[personal reader](https://github.com/sophia-org/sophia/blob/393810dac8f2d8dd0dfd8f00540978a4df6aeb40/crates/sophia-session/src/live_session/background/personal.rs)
keeps its file checks, limits and last accepted value.

It may set outputs, input, workspace assignment and focus. It names the terminal
and browser by ID from a trusted catalogue, and gives no path or argument.
Shortcuts may use only approved actions and applications that already exist. It may
not set components, service grants, control, GPU access, the lock provider,
includes, new executables or any privileged action. Agent access needs a separate
setting owned by root.

A bad file at login gives the defaults. A bad edit during a session keeps the last
accepted values. Both are reported.

Move the two-monitor desktop in this order:

1. Install a release that reads the file and still has the old defaults.
2. Check that the file reproduces the current layout and refresh rate.
3. Install the release with the new defaults.

### n005

Login for any user on Void.

The login helper in `tools/pull-login/login.c` runs as root and gets its
own security review. It takes the caller from `PKEXEC_UID`, checks that caller
against the seat's session, and reads the name, home and group from the account
database. It refuses root and system accounts. Members of one dedicated group
may use it. Memory groups and runtime paths follow the uid. Installation no longer
requires tuigreet's remembered entry.

### n006

Arch, and a setup tool.

Separate the init steps in `tools/default-login/activate`.
Keep the runit service and add a systemd unit. First test whether systemd leaves
the memory group alone at its present path. If it does not, make that path
configurable in the helper, its verifier and Sophia. Build the helper against
both login libraries.

`setup check` changes nothing. It reports the init system, cgroup v2, polkit,
sandbox support, PipeWire links, render nodes, unsupported monitors, the
terminal and the browser, with package names for the distribution. `setup apply`
shows each system change before making it. Prebuilt releases remove the need for
a compiler or a private repository.

Sophia's launchers and a normal Session have
[already passed on Debian 13.8 and Arch guests](https://github.com/sophia-org/sophia/blob/393810dac8f2d8dd0dfd8f00540978a4df6aeb40/docs/notes/investigations/uen9g46f-which-linux-dependencies-block-a-portable-sophia-session.md#normal-session-on-three-linux-systems).
Those runs did not cover this login, its memory groups or a physical display.
Use fresh disposable guests from the same official images. Run the setup check
on Debian as well, which finds its gaps early without claiming support.

## Checks

Use the defaults, display and Void rows for 0.1. The personal override
and Arch rows apply when their respective tasks ship.

| Where | Must pass |
| --- | --- |
| Laptop with a DisplayLink dock | Starts, skips the dock's screen, shows the wallpaper |
| Laptop with a directly connected monitor | The monitor turns on by itself |
| The two-monitor desktop | Its personal file gives today's layout and refresh rate |
| No personal file | Every default, no errors |
| Broken personal file | Login works and the mistake is reported |
| Personal file asking for a permission | Refused, with the desktop unaffected |
| Void guest, second user with another uid | Install, log in, lock, log out, roll back |
| Arch guest, then hardware | The same, with memory limits confirmed |

Each stage also runs `nix build .#desktop .#pull-default`,
`cargo xtask check-pins`, `tools/check_desktop_tool.sh` and
`tools/pull-login/check.sh`, and Sophia's own checks for its changes.

## Connections

Later work, outside this exit: DisplayLink output, locking when idle or when the
lid closes, a first-login hint for the shortcut list, and then Fedora, Debian and
Ubuntu, NixOS and musl distributions.
