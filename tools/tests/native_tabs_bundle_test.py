"""The files a staged copy of native_tabs.py needs, proved by importing only them."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROBES = Path(__file__).resolve().parents[1] / "probes"
# Keep in step with tools/native_vt4/README.md.
BUNDLE = ("native_tabs.py", "tab_matrix.py", "desktop_target.py", "uinput_desktop.py", "uinput_text_injector.py")


class Bundle(unittest.TestCase):
    def test_the_listed_files_import_alone(self):
        with tempfile.TemporaryDirectory() as staged:
            for name in BUNDLE:
                shutil.copy(PROBES / name, staged)
            # -I: nothing from the environment or the working directory can help.
            code = ("import sys; sys.path.insert(0, sys.argv[1]); "
                    "import native_tabs, tab_matrix, desktop_target, uinput_desktop, uinput_text_injector")
            done = subprocess.run([sys.executable, "-I", "-B", "-c", code, staged], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
