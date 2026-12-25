"""Check a two-component Nix candidate without installing or starting it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def revisions(repos, integration, manifest):
    def signed(name, rev):
        require(git(repos[name], "show", "-s", "--format=%H %G?", rev) == rev + " G",
                f"unverified commit for {name}")

    require(manifest["integration_commit"] == integration, "different integration")
    signed("niltempus", integration)
    nodes = json.loads(git(repos["niltempus"], "show", integration + ":flake.lock"))["nodes"]
    result = {}
    for name in ("sophia", "hagia", "narthex", "lom", "bemenu", "kleis"):
        rev = nodes[nodes["root"]["inputs"][name]]["locked"]["rev"]
        signed(name, rev)
        result[name] = rev
    for name, field in [("sophia", "commit"), ("hagia", "hagia_source_commit"),
                        ("narthex", "narthex_source_commit")]:
        require(manifest[field] == result[name], f"wrong {field}")
    return result


def controls(root, profile, work):
    bins = root / "target/release"
    env = dict(PATH="/usr/bin:/bin", LANG="C", HOME=os.environ["HOME"], DAILY_WM=str(bins / "hagia"))
    passed = []

    def check(name, args, message, code=1):
        r = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=20)
        require(r.returncode == code and message in r.stdout + r.stderr,
                f"{name} expected {message}, got exit {r.returncode}")
        passed.append(name)

    # Only a private staging tree is mutated. No binary copies.
    policy = [Path(__file__).resolve().parents[1] / "verify_packaged_policy.sh", work]
    (work / "target").symlink_to(root / "target")
    asset = work / "share/sophia-policy/hagia/default.kdl"
    asset.parent.mkdir(parents=True)
    for path in (asset, asset.with_name("c-sdk.manifest.json")):
        path.write_bytes((root / path.relative_to(work)).read_bytes())
    manifest = work / "manifest"
    original = (root / "manifest").read_text()
    manifest.write_text(original)
    check("policy", policy, "Native packaged policy executables verified.", 0)
    for exe, field in [("hagia", "hagia_binary_sha256"), ("narthex", "hagia_shell_binary_sha256")]:
        expected = field + "=" + digest(bins / exe)
        require(original.count(expected) == 1, field)
        manifest.write_text(original.replace(expected, field + "=" + "0" * 64))
        check(exe, policy, "invalid " + field)
    manifest.write_text(original)
    asset.unlink()
    check("missing resource", policy, "Packaged Hagia default profile is missing")

    checker = work / "policy-check"
    checker.write_text('#!/bin/sh\nexec "$DAILY_WM" config check --config="$1"\n')
    checker.chmod(0o700)
    cfg = work / "desktop.kdl"
    cmd = [bins / "sophia", "config", "check-session-profile", f"--desktop-profile={cfg}",
           f"--default-wm={bins}/hagia", f"--policy-checker={checker}"]
    cfg.write_text(profile)
    cfg.chmod(0o600)
    check("profile", cmd, "status=accepted policy=validated", 0)
    for name, old, new, message in [
        ("duplicate provider", '"menu" "application-launcher"', '"menu" "bar"',
         "duplicate shell component identity, exclusive role"),
        ("obsolete quota", "gpu denied", "gpu-memory-bytes 67108864", "gpu-memory-bytes was removed"),
    ]:
        require(profile.count(old) == 1, "profile fixture drift")
        cfg.write_text(profile.replace(old, new))
        check(name, cmd, message)
    cfg.write_text(profile)
    cfg.chmod(0o622)
    check("writable", cmd, "UnsafeMode")
    return passed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release", type=Path)
    p.add_argument("integration", help="expected full signed integration revision")
    p.add_argument("--dev", type=Path, default=Path.home() / "dev")
    p.add_argument("--bemenu", type=Path, default=Path.home() / "src/bemenu")
    args = p.parse_args()
    root = args.release.resolve(strict=True)
    repos = {name: args.dev / name for name in ("niltempus", "sophia", "hagia", "narthex", "lom", "kleis")}
    repos["bemenu"] = args.bemenu
    manifest = dict(line.split("=", 1) for line in (root / "manifest").read_text().splitlines() if line)
    revs = revisions(repos, args.integration, manifest)
    subprocess.run(["sha256sum", "--strict", "--quiet", "-c", "SHA256SUMS"], cwd=root, check=True)
    cfg = root / "share/sophia-niltempus-desktop/desktop.kdl"
    prefix = "/opt/sophia-niltempus-desktop/releases/" + manifest["release_id"]
    profile = cfg.read_text().replace(prefix + "/", str(root) + "/")
    programs = {}
    for name in ("sophia", "hagia", "narthex", "lom", "bemenu-sophia", "kleis"):
        exe = root / "target/release" / name
        if name not in ("sophia", "narthex"):
            require(f'"{exe}"' in profile, f"unbound {name}")
        programs[name] = digest(exe)
    private = {}
    for name in ("lom", "kleis"):
        path = Path.home() / ".config" / name / "config.kdl"
        st = path.lstat()
        require(f'config "{path}"' in profile and st.st_uid == os.getuid()
                and st.st_mode == 0o100600, f"unexpected {name} config or permissions")
        private[name] = digest(path)
    os.umask(0o077)  # Keep the staged policy private even under a shared development umask.
    with tempfile.TemporaryDirectory() as tmp:
        checks = controls(root, profile, Path(tmp))
    print(json.dumps(dict(release=manifest["release_id"], integration=args.integration,
                          sources=revs, binaries=programs, private_config=private,
                          manifest=digest(root / "manifest"), profile=digest(cfg),
                          sums=digest(root / "SHA256SUMS"), checks=checks),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
