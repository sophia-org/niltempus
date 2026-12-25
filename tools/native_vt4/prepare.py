"""Prepare one native tty4 run: prepare.py DIRECTORY BOUND_SECONDS [--pin FILE]... -- COMMAND..."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
TOOLS = ("campaign.py", "vt4.py", "vt_session.py", "user.py")


def prepare(directory, bound, command, files):
    ssh = Path(directory).resolve() / "ssh"
    if not command or not Path(command[0]).is_absolute() or not 30 <= bound <= 3600:
        raise SystemExit("an absolute command and a bound of 30 to 3600 seconds are required")
    ssh.mkdir(mode=0o700)
    for name in TOOLS:
        shutil.copyfile(HERE / name, ssh / name)
    pinned = [*(ssh / name for name in TOOLS), *(Path(f).resolve() for f in files)]
    pins = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in pinned}
    (ssh / "run.json").write_text(json.dumps(dict(bound=bound, command=command, pins=pins), indent=1) + "\n")
    return ssh


def main(argv):
    if "--" not in argv or argv.index("--") < 2:
        raise SystemExit(__doc__)
    cut = argv.index("--")
    options = argv[2:cut]
    if len(options) % 2 or any(flag != "--pin" for flag in options[::2]):
        raise SystemExit(__doc__)
    ssh = prepare(argv[0], int(argv[1]), argv[cut + 1:], options[1::2])
    print(f"sudo bash ~/dev/sophia/tools/run_cpu_campaign.sh {ssh.parent}")


if __name__ == "__main__":
    main(sys.argv[1:])
