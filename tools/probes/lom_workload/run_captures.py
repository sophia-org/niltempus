"""One short synthetic session on tty4 for the capture probes: launch, look, log out over 9P, verify.

It runs `empty_workspaces` and then `calendar_popup` in one session of an
installed release. That session gets a private copy of the release's own profile
with the launcher and every application removed, and a private core file that
lets one developer recipe capture the two panels. Installed files are only read.
The caller owns activation, PAM and the time bound, as for run_session.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex

import calendar_popup
import empty_workspaces
import journal
import run_session
from records import InvalidEvidence
import soak
from verify import exactly_one, require
import verify_soak

PROFILE = "share/sophia-niltempus-desktop/desktop.kdl"
STORE = Path("/nix/store")
ROLES = {"bar": verify_soak.ROLES["bar"]}
PROBES = {"empty": empty_workspaces.Check, "calendar": calendar_popup.Check}
# Everything that can start another program. Each must be in the profile exactly once.
APPLICATIONS = (
    r' *bind Super\+Return session:spawn-terminal\n', r' *bind Super\+b session:spawn-browser\n',
    r' *bind Super\+Space session:application-launcher [^\n]*\n',
    r' *application "terminal" \{[^\n]*\}\n', r' *terminal "terminal"\n', r' *browser "[^"\n]*"\n',
    r'    shell-component "menu" "application-launcher" \{\n.*?\n    \}\n', r' *application-catalog "installed"\n',
)


def private_profile(profile):
    """The release's profile with lines removed and none added or changed."""
    for pattern in APPLICATIONS:
        profile, count = re.subn(rf"^{pattern}", "", profile, flags=re.M | re.S)
        require(count == 1, f"the profile has {count} of: {pattern}")
    code = re.sub(r"//.*", "", profile)
    require(re.findall(r'^ *shell-component "\w+" "([\w-]+)"', code, re.M) == ["bar"], "another component remains")
    require(re.findall(r"^ *startup\b(.*)$", code, re.M) == [""], "the profile starts applications")
    require(not re.search(r"^ *(application|terminal|browser)\b|session:(spawn|application)", code, re.M),
            "an application remains")
    return profile


def private_core(profile):
    """Only the capture recipe, for exactly the enabled outputs."""
    names = []
    for name, body in re.findall(r'^\s*named "?([\w-]+)"? \{(.*?)^\s*\}', profile, re.M | re.S):
        if re.search(r"^\s*enabled #true", body, re.M):
            gpu = re.search(r'^\s*gpu "([^"]+)"', body, re.M)
            names.append(f"{gpu[1]}/{name}" if gpu else name)
    require(len(names) == len(set(names)) == 2, "expected two enabled outputs")
    return "\n".join([
        "schema 2", "session {", "    namespace-policy {",
        f'        recipe "{empty_workspaces.RECIPE}" profile="observer" developer-launch=#true {{',
        *(f'            capture-output "{name}"' for name in names), "        }", "    }", "}", ""])


def session_command(release, core):
    """The release entry's own final command, so its flags are never copied here."""
    entry = (release / "bin/sophia-niltempus-desktop-session").read_text()
    words = shlex.split(entry[entry.rindex("\nexec ") + 6:].replace("\\\n", " "))
    require(words[0] == "$release/bin/sophia-hagia-session" and words[-1] == "$@", "unknown session entry")
    words = [w.replace("$release", str(release)).replace("$wm", str(release / "target/release/hagia"))
             for w in words[:-1]]
    require(not any("$" in w for w in words), "unknown session entry")
    return [*words, "--frame-history=full", f"--config={core}"]


def session_environment(release, root):
    """What that entry exports, with the private profile and a private state directory."""
    wm = str(release / "target/release/hagia")
    environment = run_session.clean_environment()
    return {**environment, "XDG_STATE_HOME": str(root / "state"), "SOPHIA_DESKTOP_PROFILE": str(root / "desktop.kdl"),
            "SOPHIA_INSTALL_PREFIX": str(release.parents[1]), "SOPHIA_HAGIA_BIN": wm, "SOPHIA_WM_BIN": wm,
            "SOPHIA_INSTALLED_ATTEMPT_MODE": "hagia", "SOPHIA_SESSION_STARTUP": "none",
            "PATH": f"{release}/bin:{release}/target/release:{environment['PATH']}"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def store_program(release, store=STORE):
    """The capture sandbox shows only /usr and the Nix store, so find the same program there."""
    found = list(store.glob(f"*-niltempus-desktop-{release.name}/target/release/sophia"))
    require(len(found) == 1 and digest(found[0]) == digest(release / "target/release/sophia"),
            "the release's own store path is missing")
    return found[0]


def look(session, evidence, vt, binary, store, outputs):
    """Run both probes, the second even if the first found a fault."""
    return {name: int(empty_workspaces.main(
        ["--session-dir", str(session), "--vt", vt, "--sophia", str(binary), "--store-sophia", str(store),
         "--evidence", str(evidence / name), *run_session.output_arguments(outputs)], kind))
            for name, kind in PROBES.items()}


def verify(evidence, health, outcome, budgets, core_sha256):
    """The ended session's own journal: clean end, one bar, no launcher, the private core file."""
    verify_soak.verify_end(evidence, health, outcome)
    loaded = [r["digest"] for r in evidence.rows["sophia_session_profile"]
              if (r.get("status"), r.get("role")) == ("loaded", "core")]
    require(loaded == [core_sha256], "the session did not load the private core file")
    end = next(r for r in evidence.rows["sophia_live_session_quiescence"] if r.get("reason") == "logout_complete")
    verify_soak.verify_components(evidence, budgets, evidence.frames[0]["seq"], end["boot_usec"], ROLES)
    require(not evidence.rows["sophia_native_launcher"], "the launcher was used")
    # Sophia writes this one record only when nothing was left behind.
    exactly_one(evidence.rows["sophia_live_session_cleanup"], "clean session cleanup")
    return {"schema": 1, "status": "pass", "scope": "capture_session"}


def verify_session(session, root):
    require(soak.pairs(session / "manifest")["profile_root_sha256"] == digest(root / "desktop.kdl"),
            "the session did not load the private profile")
    returned = [line for line in (session / "lifecycle.log").read_text().splitlines() if "status=returned" in line]
    require(len(returned) == 1 and " exit_status=0 emergency=false " in returned[0], "the terminal was not returned")
    return verify(verify_soak.Evidence(journal.lines(session)), soak.pairs(session / "health"),
                  soak.pairs(session / "outcome"),
                  verify_soak.load_budgets(Path(__file__).with_name("soak_budgets.json")), digest(root / "core.kdl"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("evidence", type=Path, help="new private directory")
    args = parser.parse_args(argv)
    os.umask(0o077)
    manifest = run_session.check_release(args.release)
    installed = (args.release / PROFILE).read_text()
    outputs, profile, core = run_session.panel_outputs(installed), private_profile(installed), private_core(installed)
    binary, store = args.release / "target/release/sophia", store_program(args.release)
    run_session.check_terminal()
    root = args.evidence.absolute()
    root.mkdir(mode=0o700)
    (root / "state").mkdir()
    (root / "desktop.kdl").write_text(profile)
    (root / "core.kdl").write_text(core)

    def work(session, result):
        result["probes"] = look(session, root, run_session.VT, binary, store, outputs)

    session, result = run_session.visit(session_command(args.release, root / "core.kdl"),
                                        session_environment(args.release, root), root, manifest, binary, outputs,
                                        ROLES, work)
    try:
        require(result.get("session_exit") == 0, "the session did not end normally")
        verdict = verify_session(session, root)
        require(result.get("probes") == dict.fromkeys(PROBES, 0), "a capture probe failed")
    except (InvalidEvidence, OSError, ValueError, LookupError) as error:
        verdict = {"schema": 1, "status": "fail", "reason": str(error) or repr(error)}
    (root / "verdict.json").write_text(json.dumps(verdict) + "\n")
    print(json.dumps(verdict), flush=True)
    return verdict["status"] != "pass"


if __name__ == "__main__":
    raise SystemExit(main())
