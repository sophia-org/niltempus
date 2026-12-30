# Default Sophia login on Crunch

This operator package targets the existing Void installation for niltempus
(uid 1000). The greeter already remembers the Sophia desktop entry. Keep
the previous release available and log out of Sophia before activation.
Run the build command in the [operator flake](../../docs/install.md#matched-void-pixel-login).

```sh
bundle=$(nix build --no-link --print-out-paths .#pull-default)
sudo "$bundle/activate"
```

This command installs the sealed release under /opt, enables the
memory and pids controllers at the cgroup v2 root and in a dedicated
sophia-pull domain, and registers a runit service to prepare that domain
on boot. Other groups keep their existing limits. This exposes the two
controllers to immediate children of the root. The installer checks the
remembered entry, retains the package closure and creates a fallback menu
entry for an unprotected predecessor. It switches current last. It leaves greetd, PAM and device policy alone.

The standard greeter authenticates the account. The release entry keeps
its user process alive while pkexec requests a single release-specific
action. The policy denies by default. The matching rule checks active
local niltempus, target root and the exact installed executable. The login
binary accepts no arguments, verifies the selected release and the user's
foreground VT, sets up the fresh login tree and drops privileges before
running the desktop. See [the login budget](../pull-login/README.md).
One login allows 64 native and 32 shell launch attempts. Ordinary desktop
programs inherit the 3 GiB Session group unless launched in another scope.

To restore the previous default from a console, log out of Sophia and run

```sh
sudo "$bundle/activate" rollback
```

This moves current back, removes the matching rule and action, and retains
the release and boot setup. Rollback leaves the shared controllers enabled.
If a login owner dies before removing its tree, a new login refuses that
tree. Check for surviving processes before any administrative cleanup.
Rebooting also recreates the empty boot domain.
