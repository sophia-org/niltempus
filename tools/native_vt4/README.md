# Bounded native runs on tty4

A developer tool for tests that need the real displays. It is not part of a
release or of the daily desktop, and nothing starts it automatically.

```sh
mkdir -m 0700 RUN
python3 tools/native_vt4/prepare.py RUN 900 --pin PROFILE --pin PROGRAM -- /usr/bin/bash /abs/run.sh
```

This writes `RUN/ssh` and prints the one `sudo` command that starts it. Log
out of the desktop first. The run then:

1. checks every pinned hash, that tty4 is an idle login prompt, and that the
   user has no active or graphical login on the seat;
2. parks that prompt and opens a real PAM session on tty4;
3. runs the command as the user, for at most the given number of seconds;
4. ends whatever is left, closes the session and restores the prompt.

It survives a dropped SSH connection. `RUN/ssh` keeps `launch.log`,
`user.log`, `user-result.json` and `vt-session-result.json`. A directory runs
once; prepare a new one to repeat. `campaign.py --check-only` performs step 1.

A staged copy of `tools/probes/native_tabs.py` needs five files beside each
other, all pinned: `native_tabs.py`, `tab_matrix.py`, `desktop_target.py`,
`uinput_desktop.py` and `uinput_text_injector.py`, plus `tools/fixtures` one
level up. `tools/tests/native_tabs_bundle_test.py` imports exactly that list in
an empty directory. The first t039 visit stopped because the last file was
missing.
