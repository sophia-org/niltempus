"""Unprivileged entry: run the prepared command on tty4 and record its status."""
import json
import os
from pathlib import Path
import subprocess
import time

base = Path(__file__).resolve().parent
assert os.getuid() == os.geteuid() == 1000
assert os.ttyname(0) == '/dev/tty4'
os.umask(0o077)
command = json.loads((base / 'run.json').read_text())['command']
with (base / 'user.log').open('x') as log:
    os.dup2(log.fileno(), 1)
    os.dup2(log.fileno(), 2)
    started = time.monotonic()
    status = subprocess.run(command, cwd=base).returncode
    print(f'command exited {status} after {time.monotonic() - started:.1f}s', flush=True)
    (base / 'user-result.json').write_text(json.dumps({'exit_status': status}) + '\n')
raise SystemExit(status)
