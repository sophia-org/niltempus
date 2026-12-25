#!/usr/bin/env python3
"""Check what the native guest exposes, without starting it."""
import importlib.util
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
SOURCE = Path(__file__).resolve().parents[1] / "native_guest" / "boot.py"
spec = importlib.util.spec_from_file_location("boot", SOURCE)
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)


class ExposureTest(unittest.TestCase):
    def setUp(self):
        self.arguments = boot.qemu(Path("/w"), "k", ["/nix/store/a-release"], [Path("/repo/tools/probes")], 60)

    def pairs(self, flag):
        return [tuple(self.arguments[i + 1:i + 3]) for i, a in enumerate(self.arguments) if a == flag]

    def test_only_the_results_file_is_writable(self):
        self.assertEqual(self.pairs("--bind"), [("/w/results", "/guest/results")])
        self.assertEqual(self.pairs("--dev-bind"), [("/dev/kvm", "/dev/kvm")])

    def test_shares_are_read_only_and_limited(self):
        shares = [self.arguments[i + 1] for i, a in enumerate(self.arguments) if a == "-virtfs"]
        self.assertEqual(len(shares), 3)
        self.assertTrue(all("readonly=on" in s and "path=/view/" in s for s in shares))
        view = {source for flag in ("--ro-bind", "--ro-bind-try") for source, to in self.pairs(flag) if to.startswith("/view/")}
        self.assertEqual(view, {*boot.PUBLIC, "/nix/store/a-release", "/repo/tools/probes"})

    def test_there_is_no_network_or_named_account(self):
        self.assertIn("--unshare-all", self.arguments)
        self.assertEqual(self.arguments[self.arguments.index("-net") + 1], "none")
        self.assertNotIn(Path.home().name, "".join(boot.accounts()))


if __name__ == "__main__":
    unittest.main()
