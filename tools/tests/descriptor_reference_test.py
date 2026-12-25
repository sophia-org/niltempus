"""Device-free controls for descriptor acceptance, with synthetic observations."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "probes"))
from check_descriptor_reference import delivery, identities, installed_profile, lifecycle, stale_click

LOG = """sophia_live_wm schema=4 status=ready adapter=sophia_wm_fs_v1 socket=session_owned epoch=1 restarts=0
sophia_live_metadata_broker schema=1 status=ready protected=true peer_pid=17 revision=2 transport=9p
sophia_live_metadata_broker schema=1 status=descriptor_committed surface=33 content=redacted
sophia_live_metadata_broker schema=1 status=descriptor_committed surface=88 content=redacted
sophia_live_metadata_shell schema=1 status=ready protected=true peer_pid=18 revision=8 connection_epoch=1
sophia_live_metadata_shell schema=1 status=shortcut_admitted action=descriptor_switcher
sophia_live_metadata_shell schema=1 status=presented candidate_generation=4 presentation_epoch=11 output=1 visible=true
sophia_live_metadata_shell schema=1 status=proof_restart_triggered visible_presentation=1 retained_pixels=true
sophia_live_metadata_shell schema=1 status=reconnected protected=true peer_pid=19 revision=8 connection_epoch=2
sophia_live_metadata_shell schema=1 status=proof_inert_click observed=true activation=false
sophia_live_metadata_shell schema=1 status=shortcut_admitted action=descriptor_switcher
sophia_live_metadata_shell schema=1 status=presented candidate_generation=2 presentation_epoch=14 output=1 visible=true
sophia_live_metadata_broker schema=1 status=issuer_validated activation=5 target=redacted
sophia_live_metadata_shell schema=1 status=activation_admitted activation=5 outcome=Admitted target=redacted
sophia_live_wm schema=1 status=focus_committed transaction=22 target=surface
sophia_live_session_input_pipeline schema=1 status=focus_applied source=x11-control surface=88 generation=1 transaction=22
sophia_live_native_head schema=3 status=complete output=1 head=1
sophia_live_native_head schema=3 status=complete output=2 head=2
sophia_live_session_cleanup schema=1 status=clean app_groups=0 frontend_workers=0 namespace=revoked xauthority=removed
sophia_live_metadata_shell schema=1 status=stopped transport=disconnected process=terminated
sophia_live_metadata_broker schema=1 status=stopped transport=disconnected process=terminated
"""


class DescriptorReference(unittest.TestCase):
    def test_each_record_is_required(self):
        self.assertEqual(lifecycle(LOG)["surface"], 88)
        for line in LOG.splitlines():
            with self.subTest(line=line), self.assertRaises(ValueError):
                lifecycle(LOG.replace(line, "", 1))

    def test_stale_or_foreign(self):
        for old, new in [("connection_epoch=2", "connection_epoch=1"),
                         ("peer_pid=19", "peer_pid=18"), ("activation=false", "activation=true"),
                         ("issuer_validated activation=5", "issuer_validated activation=6"),
                         ("presentation_epoch=14", "presentation_epoch=11"),
                         ("generation=1 transaction=22", "generation=1 transaction=23"),
                         ("visible=true", "visible=false"),
                         ("proof_inert_click", "proof_inert_click\nsophia_live_wm schema=1 status=focus_committed"),
                         ("status=stopped", "status=stopped\nsophia_shell_component schema=1 status=negotiated")]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                lifecycle(LOG.replace(old, new, 1))

    def test_peer_separation_and_retirement(self):
        facts = lifecycle(LOG)
        programs = dict(hagia="a"*64, sophia="b"*64, narthex="c"*64)
        rows = [dict(connection_epoch=e, role=r, sha256=programs[k], mnt=f"mnt:[{p}]", pid=p, alive=True)
                for e in (1, 2) for r, k, p in [("wm", "hagia", 16), ("metadata_broker", "sophia", 17),
                                               ("metadata_shell", "narthex", 17+e)]]
        with self.assertRaises(ValueError):
            identities(rows, facts, programs)
        rows.append(dict(alive=False, role="metadata_shell", pid=18))
        identities(rows, facts, programs)
        for change in [dict(sha256=None), dict(mnt="mnt:[17]"), dict(pid=19)]:
            with self.assertRaises(ValueError):
                identities([rows[0] | change] + rows[1:], facts, programs)

    def test_stale_click_keeps_focus(self):
        left = dict(client="Left", surface=33)
        row = dict(step="reference.stale-click", event="observed", before=left, after=left)
        click = dict(step=row["step"], event="input", kind="click", target=None)
        stale_click([click, row])
        with self.assertRaises(ValueError):
            stale_click([row])
        with self.assertRaises(ValueError):
            stale_click([click, row | dict(after=dict(client="Right", surface=88))])

    def test_session_must_select_the_same_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release = "/opt/sophia-niltempus-desktop/releases/test"
            command = ["/usr/bin/bash", release + "/tools/run_sophia_session.sh", "--", "session", "run",
                       f"--desktop-profile={root}/desktop.kdl", f"--config={root}/core.kdl",
                       "--wm-process=" + release + "/target/release/hagia", "--shell-proof-restart-after-visible=1"]
            (root / "command.json").write_text(json.dumps(command))
            (root / "desktop.kdl").write_text(f'executable "{release}/target/release/narthex"')
            (root / "result.json").write_text(json.dumps(dict(name="reference", failures=0, exit_status=0)))
            self.assertEqual(len(installed_profile(root, "test")), 64)
            with self.assertRaises(ValueError):
                installed_profile(root, "other")
            (root / "desktop.kdl").write_text('executable "/tmp/narthex"')
            with self.assertRaises(ValueError):
                installed_profile(root, "test")

    def test_actual_delivery(self):
        left = dict(client="Left", surface=33, output="1")
        right = dict(client="Right", surface=88, output="1")
        events = [dict(event="begin", uptime=1),
                  dict(event="input", uptime=1.5, kind="chord", keys=["super", "p"]),
                  dict(event="input", uptime=2, kind="click", target=right),
                  dict(event="observed", uptime=3, before=left, after=right),
                  dict(event="end", uptime=4, result="pass")]
        delivery(events, "t018 2.9 Right", lifecycle(LOG))
        for text in ["", "t018 2.9 Left", "t018 5 Right", "t018 2.9 Right\nt018 3 Right"]:
            with self.assertRaises(ValueError):
                delivery(events, text, lifecycle(LOG))


if __name__ == "__main__":
    unittest.main()
