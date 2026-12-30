# One matched Void pull login

This is a launch boundary for an already authorized, fixed login. It does
not authenticate, open a seat, start a service, grant devices or change
system settings. Never install either program setuid. The separate
[Void activation package](../default-login/README.md) installs the boot
prerequisite and a release-specific login action on Crunch. The wrapper
refuses missing prerequisites. The panel owner checks identity and has
no login launcher interface.

## Build and handoff

Build both C programs with the identical immutable absolute release path
from the matched package. For example, in a trusted build with releaseDir
set by the release derivation, use

    cc -O2 -std=c11 -Wall -Wextra -Werror "-DRELEASE_DIR=\"$releaseDir\"" \
        verify.c -o verify
    cc -O2 -std=c11 -Wall -Wextra -Werror "-DRELEASE_DIR=\"$releaseDir\"" \
        $(pkg-config --cflags libelogind) login.c -o login $(pkg-config --libs libelogind)

For the matched Nix runCommandCC derivation, add pkg-config to
nativeBuildInputs and the Void-compatible elogind development and library
outputs to buildInputs. Use the libelogind flags above for login.c only.
The sd-login header is systemd/sd-login.h below the pkg-config include
directory. The runtime closure must include libelogind.so.0 and read the
host elogind state. The verifier and DISPOSABLE_TEST login have no such
dependency. Never ship the fixed-stub login as the real wrapper.

Only the approved launch owner can invoke login, as root with no arguments,
a clean environment and the authorized terminal on standard descriptors.
Require the reviewed release and both programs on root-controlled paths.
The login owner supplies a real user runtime directory, seat and access
policy. It must start the wrapper inside the existing local user login
before any cgroup move. Stdin must be the active foreground controlling
Linux ttyN (1 through 63). A PTY, including one allocated by a privilege
broker, fails this check. No change to system privilege policy is implied.

Before clearing the environment the wrapper looks up its own PID through
sd-login. Only the sole active user session on seat0 with uid 1000, local
origin and matching tty and VT is eligible. The child rechecks that pinned
ID and foreground VT after dropping privilege, immediately before exec.
Migration can break PID lookup, so this second check uses the original
ID against the current seat records. No display fallback or inherited
session variable selects a login. The fixed environment carries the checked
XDG_SESSION_ID, XDG_SEAT, XDG_VTNR and LIBSEAT_BACKEND=logind. This check covers the
handoff only. The seat backend handles later VT changes.

This wrapper targets niltempus uid 1000, /home/niltempus and
/run/user/1000. It resolves supplementary groups using the fixed account.
It closes extra descriptors, drops identity and executes only the compiled
release's bin/sophia-niltempus-desktop-session with a fixed environment.
It sets `LANG=en_US.UTF-8` and `LC_COLLATE=C` for Crunch and leaves
`LC_ALL` unset. Install the en_US.UTF-8 locale on the host.
No user command runs as root. The hard memlock limit applies to this login,
including any inherited limits in children.

The managed path then runs sophia-hagia-session, sophia-session,
session _supervise, tools/session/run_desktop_session.sh, and Sophia's
tools/run_sophia_session.sh through setsid and possibly dbus-run-session.
Only for the matched pull variant, insert the immutable verify executable
in that last script's session_command array immediately before SOPHIA_BIN.
Stage this through xtask's --sophia-tree. Keep preflight and check-launch
untouched. The verifier accepts only the matched target/release/sophia
session run invocation. It checks the canonical tree, membership, inventory,
hard limit and CPU profile prerequisites, sets the soft limit and replaces
SOPHIA_NATIVE_CGROUP_ROOT, SOPHIA_SHELL_CGROUP_ROOT and
SOPHIA_INTAKE_CGROUP_ROOT immediately before
exec. The launch path does not depend on forwarding these variables across
the supervisor or the bus. No changes to other profiles.

## Policy

Require a dedicated, predelegated root-owned cgroup v2 domain at
/sys/fs/cgroup/sophia-pull with memory and pids already enabled for
children, the initial cgroup namespace, swap controls, peak counters,
cgroup.kill and unprivileged disabled-ring registration available.
The wrapper never enables controllers above its own fresh u1000 domain.
Missing controls or an existing u1000 refuse launch.

| Domain | memory.max MiB | pids.max | One-use leaves | Each MiB / tasks |
|---|---:|---:|---:|---:|
| u1000 | 8192 | 4096 | | |
| owner | 4096 | 2048 | | |
| owner/session | 3072 | 1536 | | |
| owner/intake | 1024 | 512 | | |
| native | 3072 | 1536 | 64 | 256 / 24 |
| shell | 1024 | 512 | 32 | 128 / 24 |

Swap is zero and memory.high stays at max in every new group. The login
runs in owner/session. The trusted intake workers move to owner/intake
before exec. The verifier requires a fresh intake leaf and supplies its
absolute path. Both leaves share the existing owner limits. Pages already
allocated by Session stay charged there when a helper moves.

Only cgroup.procs for u1000, owner, owner/intake and each native or shell
pN is delegated to UID 1000. The two internal nodes are the common
ancestors for wrapper and intake migration respectively. The login parent
revokes both and the intake destination before draining. Directories,
controls and the owner/session destination stay root-controlled. Keep cgroupfs
out of payload namespaces. The trust boundary includes unsandboxed
same-UID code with host cgroupfs access. This cannot exclude an adversarial
process running with the same UID and the same filesystem view.

Each launch attempt consumes one leaf until logout. Session also limits
shell sources to 32 in total and 16 per component. Its separate 64 MiB
account covers sources and destinations, including page allowances.
The bar and its popout share one source and have two destinations each.
The launcher uses another source and two destinations. At 4 MiB each,
the six destinations hold 24 MiB of pixels. Adding both sources gives
32 MiB before page allowances. Closing and reopening a popout reuses
the bar's reservation.

The application account allows 1024 MiB in total and 512 MiB per launch.
Even the combined application and shell budgets of 1088 MiB fit under
the existing 1280 MiB locked-memory limit. On Linux 6.18.71, mlock counts
locked pages per address space and io_uring/rsrc.c checks per-user
locked_vm separately. A limit cannot reserve RAM or exclude competing
charges from that UID. Failed pins still refuse admission. No global
limit is raised.

The parent acts as a child subreaper. It waits for the login child,
reaps orphaned descendants, revokes common migration and
checks populated and task counts before bottom-up removal. Survivors
past the bounded drain force a kill confined to this fresh tree and a
failed receipt. An incomplete removal blocks reuse. Abnormal death of
the parent can require separately authorized cleanup. A drained cgroup
does not establish Session's reader retirement or kernel page release.

## Controls

Run bash check.sh for compilation, synthetic seat records and unprivileged
argument refusal. The seat test supplies all sd-login observations in
memory and uses synthetic device numbers. It never opens a terminal or
contacts a login service.
With separate guest authorization only, bash check.sh --guest /absolute/sophia
uses the pinned t461 boot script with a synthetic entry and Session, UID
1000 and no account database. Only guest PID 1 sets up that isolated
delegation. Tests exercise missing, disabled, writable and stale-tree refusal, argv and
memlock rejection, two real gated migrations, intake self-placement, both missing intake
delegations, exact limits, simultaneous
24 MiB locking, terminal removal and forced disposal of a residual child.
The guest does not exercise a real user, login stack, compositor, actual
pin registration, maximum memory pressure or physical equipment.
