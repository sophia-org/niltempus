# Console switching for the Crunch desktop

Void's elogind 252.39 looks up ordinary caller processes by the first
component of their cgroup path. After login Sophia runs under
`/sophia-pull/u1000/owner/session`. Its seat and input devices work,
but the default change-VT policy sees a caller with no local session.
The installed launcher can therefore receive Ctrl+Alt+Fn, release scanout
and then have its SwitchTo request refused.

This package adds one polkit rule for `org.freedesktop.login1.chvt` on
this specific host. The unprivileged, argument-free helper prints the
eligible PID. It checks the active local greetd session on seat0 and
tty7, uid 1000, elogind's root-owned session record, the controller's
unique system bus name, its current credentials and its exact cgroup.
It rechecks the controller and active seat before returning. Polkit
compares the PID with the caller on each request. All other requests
continue through normal host policy. The helper does not change VTs
and has no authority to grant access on its own.

Build in the [operator flake](../../docs/install.md#matched-void-pixel-login). Run the operator command from Kitty inside the active Sophia desktop.

```sh
bundle=$(nix build --no-link --print-out-paths .#pull-vt)
node "$niltempus_source/tools/pull-vt/check.js" "$bundle"
sudo "$bundle/activate"
```

The operator command installs the rule, checks the current controller's
authorization without switching and removes a newly installed rule if
that check fails. Test Ctrl+Alt+F2, then Alt+F7 on the text console.
To remove the rule, run `sudo "$bundle/activate" rollback`. No display
manager restart or login release change is needed. The rule depends on
the Void elogind state format and the matched login layout. A change
to either needs a new check.
