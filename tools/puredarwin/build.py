"""Build the guest checks with Sophia's pinned toolchain and a private Nim library."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

HERE = Path(__file__).resolve().parent
SUITES = {
    "tpolicy_signals": 3, "tscroller_navigation": 14, "tgap_layout": 11,
    "tcolumn_sizing": 9, "tscroller_ops": 5, "tpolicy_endpoint": 3,
    "twm_file_client": 3, "tfile_wire": 6, "tpolicy_wire": 11,
}


def output(*args, **kwargs):
    return sp.check_output(args, text=True, **kwargs).strip()


def sophia_build(repo, dest):
    cargo = Path(output("rustup", "which", "cargo", cwd=repo))
    env = dict(os.environ, CARGO_SLOTS="1", PATH=f"{cargo.parent}:{os.environ['PATH']}",
               LIBRARY_PATH=output("brew", "--prefix", "libxkbcommon") + "/lib")

    def artifacts(*args):
        data = output("cargo-slot", "sophia", "cargo", *args, "--locked",
                      "--message-format=json-render-diagnostics", cwd=repo, env=env)
        for line in data.splitlines():
            event = json.loads(line)
            if event["reason"] == "compiler-artifact":
                yield event

    build = list(artifacts("build", "--lib", "-p", "sophia-config", "-p", "sophia-runtime"))
    libs = {item["target"]["name"]: Path(file) for item in build
            for file in item["filenames"] if file.endswith(".rlib")}
    # Cargo may put each dependency in a separate build directory.
    dirs = sorted({Path(file).parent for item in build for file in item["filenames"]})
    sp.run(["rustc", "--edition=2024", *(f"-Ldependency={d}" for d in dirs), "-L",
            "native=" + env["LIBRARY_PATH"], "--extern", f"sophia_config={libs['sophia_config']}",
            "--extern", f"sophia_runtime={libs['sophia_runtime']}", HERE / "probe.rs",
            "-o", dest / "probe"], cwd=repo, env=env, check=True)
    tests = list(artifacts("test", "--lib", "--no-run", "-p", "sophia-launch-authentication"))
    login, = [item["executable"] for item in tests if item["executable"]]
    shutil.copy(login, dest / "login")
    policy = output(dest / "probe", "policy", HERE / "desktop.kdl")
    (dest / "policy.kdl").write_text(policy + "\n")


def nim_build(repo, dest, *, private_wm=False, rejection_peer=False, policy_9p=False,
              checkpoint_sdk=None):
    info = json.loads(output("nim", "dump", "--hints:off", "--dump.format:json", "-",
                             cwd=repo, input=""))
    if info["version"] != "2.4.4":
        raise ValueError("Review std/sysrand for this Nim version before running")
    # Nim normally links Security.framework on Darwin. Use its 256-byte batch
    # loop and libc getentropy in a disposable copy, including error returns.
    lib = dest.parent / "lib"
    shutil.copytree(info["libpath"], lib)
    module = lib / "std/sysrand.nim"
    code = module.read_text()
    batch, branch = "batchImplOS = defined(freebsd)", "elif defined(openbsd):"
    if code.count(batch) != 1 or code.count(branch) != 1:
        raise ValueError("unexpected Nim sysrand layout")
    module.write_text(code.replace(batch, "batchImplOS = defined(puredarwin) or defined(freebsd)")
                      .replace(branch, """elif defined(puredarwin):
  proc getentropy(p: pointer, size: csize_t): cint {.importc, header: "<sys/random.h>".}
  proc getRandomImpl(p: pointer, size: int): int {.inline.} =
    result = getentropy(p, csize_t(size)).int

""" + branch))
    flags = ["nim", "c", "--hints:off", "--path:src", "--passC:-D_DARWIN_C_SOURCE",
             f"--lib:{lib}", "-d:puredarwin"]
    sources = {name: repo / f"tests/{name}.nim" for name in (*SUITES, "tgraceful_stop")}
    sources.update(hagia=repo / "src/hagia.nim", check_random=HERE / "check_random.nim",
                   check_failure=HERE / "check_failure.nim")
    if private_wm:
        flags.append("-d:sophiaPrivateWm")
        if policy_9p:
            flags.append("-d:sophiaPolicy9p")
        if checkpoint_sdk:
            flags.extend(["-d:sophiaCheckpoint9p", f"-d:sophiaCheckpointSdk={checkpoint_sdk}"])
        sources = {"hagia": HERE / "rejection_peer.nim" if rejection_peer else sources["hagia"]}
    for name, source in sources.items():
        extra = ["--passC:-Dgetentropy=test_entropy_error"] if name == "check_failure" else []
        cache = dest.parent / ("negative" if extra else "cache")
        sp.run([*flags, *extra, f"--nimcache:{cache}", f"--out:{dest / name}", source],
               cwd=repo, check=True)
    libraries = output("otool", "-L", dest / "hagia")
    print(libraries)
    if "Security.framework" in libraries:
        raise ValueError("guest cannot load Security.framework")
