# Installed desktop checks

Use only synthetic terminals in a separate, bounded tty4 login. The probes
require the installed helpers, two admitted outputs, the approved test input
device and the private profiles for the test account. Do not open a device
from a daily login. Keep raw output and captures private.

## Before a seat visit

Build the local integration checkout with its signed lock. Record the store
path, the full integration commit and the current rollback target. Run
`python3 -IB tools/probes/check_desktop_candidate.py STORE COMMIT` to generate
the candidate JSON. It checks signed revisions, release sums, provider
bindings, private config modes and rejection controls in scratch space.
Sign the JSON and store path together. Verify the signature and repeat the
checks before installation. This step never installs or starts a session.

After authorization, use `tools/desktop install STORE` and verify the current
and previous IDs with `tools/desktop status`. Compare the installed manifest,
sums and program hashes with the signed candidate. To restore the previous
release, end the test login, verify the previous ID again, run
`tools/desktop rollback` and check both IDs. Selecting Narthex for a separate
reference login does not require switching the whole release back.

## Independent visits

* For t039, select only Narthex with the signed Hagia and broker. Use
  `python3 -IB tools/probes/check_descriptor_reference.py REFERENCE CANDIDATE`
  on the finished reference phase. Keep the actual selected profile, process
  identities, driver receipts and release hash together. Check the PAM return
  and cleanup files separately. Compare the signed Sophia revision's WM
  snapshot schema and role separation tests against the reviewed version.
  Namespace separation and a schema review do not constitute a packet trace.
* For t101, prepare an unused private directory with
  `python3 -IB tools/probes/t101_components.py prepare DIR RELEASE`.
  Use the resolved installed release directory. In the bounded tty4 runner
  use `/usr/bin/python3 -IB /absolute/path/run_component_reference.py DIR CANDIDATE`
  with a 240 second bound. Pin the candidate, runner, imported probes,
  both profile variants, core configuration, terminal reader, release path
  file and private Lom and Kleis configurations. This starts two providers,
  changes the terminal shortcut recipe and retires only the identified test peers.
  The launcher uses a separate, unchanged catalog entry. Its receipt must
  identify that command and the same process must receive subsequent Enter
  events when focused. This visit does not test refreshing a catalog entry
  whose command changed during the session.
  For t081 it kills the menu and the bar three times each. The other one
  must keep its process and grant, and no replacement may hold more panel
  storage than the first process of its role. It then restarts Hagia and
  checks that the components, windows and focus stay. Release rollback is a
  separate check and is not covered here.
  Preserve the markers and component-results.json along with the PAM and
  cleanup reports. Check the original profile hash before use since the
  driver replaces the test copy during reload.
* For t081 navigation, prepare a fresh directory in the same way and add
  `--navigation` to the t101 command. It uses the same profile and grants and
  checks columns, last window, workspaces, outputs and the overview, including
  cancel and no change. Focus needs both Sophia's commit record and an empty
  line received by the expected terminal. The commit states come from the
  session console because the journal omits them. It takes no pictures, so it
  does not show what the overview looks like.
* For t081 follow the separate workload guide in lom_workload. Keep the
  full-history workload separate from reload and deliberate peer failures.

Any early exit, missing receipt, unexpected replacement or failed cleanup
requires investigation. Keep failed attempts and use a new directory on
retry. Console lines may include application output. Require independent
identity and delivery evidence. Virtual input makes no claim about the
physical devices.
