# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"examples"/"flashlight"))
import clid_sim_acceptance as acceptance
import clid_sim_collect as collect


class AcceptanceTests(unittest.TestCase):
    def test_full_quality_config_is_local_and_has_explicit_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/"acceptance"
            report = acceptance.run(output, ["sewer"])
            config = collect.CollectionConfig.load(Path(report["environments"][0]["configuration"]))
            self.assertEqual(config.environments, {"sewer": 1})
            self.assertEqual(config.value["capture"]["integration_samples"], 8)
            self.assertEqual(config.value["capture"]["render_scale"], 2)
            self.assertEqual(config.value["wandb"]["mode"], "disabled")
            self.assertNotIn("ceiling_enclosure", config.value["pose_source"]["runtime_gate_names"])
            self.assertFalse((output/"captures").exists())
            self.assertTrue((output/"index.html").is_file())

    def test_busy_gpu_never_launches_or_modifies_capture_data(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(acceptance, "gpu_blockers", return_value=["123, training-python"]), \
                mock.patch.object(acceptance, "run_command") as launch:
            output = Path(directory)/"acceptance"
            report = acceptance.run(output, ["sewer", "museum"], execute=True)
            self.assertEqual([row["state"] for row in report["environments"]], ["blocked", "planned"])
            launch.assert_not_called()
            self.assertFalse((output/"captures").exists())
            self.assertEqual(json.loads((output/"report.json").read_text()), report)

    def test_denser_proposals_are_explicit_and_keep_physical_gates(self):
        with tempfile.TemporaryDirectory() as directory:
            report = acceptance.run(Path(directory)/'dense', ['home_interior'], proposal_distance_m=0.25)
            config = collect.CollectionConfig.load(Path(report['environments'][0]['configuration']))
            self.assertEqual(config.value['pose_source']['candidate_triggers']['distance_m'], 0.25)
            self.assertIn('expected_camera_height', config.value['pose_source']['runtime_gate_names'])
            self.assertIn('rig_collision_clearance', config.value['pose_source']['runtime_gate_names'])

    def test_bad_proposal_distance_fails_before_writing_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            for value in (0, -1, float('nan')):
                output = Path(directory)/'unused'
                with self.assertRaises(ValueError):
                    acceptance.run(output, ['home_interior'], proposal_distance_m=value)
                self.assertFalse(output.exists())

    def test_gpu_ownership_check_fails_closed(self):
        with mock.patch.object(acceptance.subprocess, "run", side_effect=FileNotFoundError()):
            self.assertTrue(acceptance.gpu_blockers())
        def checked(command, **kwargs):
            output = "<nvidia_smi_log><gpu><processes/></gpu></nvidia_smi_log>" if command[0] == "nvidia-smi" else ""
            return subprocess.CompletedProcess(command, 0, output, "")
        with mock.patch.object(acceptance.subprocess, "run", side_effect=checked):
            self.assertEqual(acceptance.gpu_blockers(), [])

    def test_graphics_runtime_is_a_blocker_before_gpu_context_creation(self):
        def checked(command, **kwargs):
            output = "<nvidia_smi_log><gpu><processes/></gpu></nvidia_smi_log>" if command[0] == "nvidia-smi" else "123 UnrealEditor\n"
            return subprocess.CompletedProcess(command, 0, output, "")
        with mock.patch.object(acceptance.subprocess, "run", side_effect=checked):
            self.assertEqual(acceptance.gpu_blockers(), ["123 UnrealEditor"])

    def test_idle_pid_exception_is_bound_to_process_identity(self):
        document = ('<nvidia_smi_log><gpu><processes><process_info><pid>123</pid>'
                    '<process_name>python</process_name></process_info></processes></gpu></nvidia_smi_log>')
        def checked(command, **kwargs):
            return subprocess.CompletedProcess(command, 0, document if command[0] == 'nvidia-smi' else '', '')
        identity = {'start_ticks': '1', 'command_sha256': 'original'}
        with mock.patch.object(acceptance.subprocess, 'run', side_effect=checked), \
                mock.patch.object(acceptance, 'process_identity', return_value=identity):
            self.assertEqual(acceptance.gpu_blockers({'123': identity}), [])
            self.assertEqual(acceptance.gpu_blockers({'123': {'start_ticks': '2'}}), ['123, python'])

    def test_existing_outputs_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory)/"preserve"
            marker.write_text("original")
            with self.assertRaisesRegex(ValueError, "exists"):
                acceptance.run(directory, ["sewer"])
            self.assertEqual(marker.read_text(), "original")

    def test_nonzero_exit_cleans_up_its_owned_child_process(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            pid_file = directory/"child.pid"
            code = ("import subprocess,sys;from pathlib import Path;"
                    "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
                    f"Path({str(pid_file)!r}).write_text(str(child.pid));sys.exit(4)")
            try:
                with self.assertRaisesRegex(RuntimeError, "exited 4"):
                    acceptance.run_command([sys.executable, "-c", code], directory/"command.log", timeout=10)
                pid = int(pid_file.read_text())
                stat = Path(f"/proc/{pid}/stat")
                self.assertTrue(not stat.exists() or stat.read_text().split()[2] == "Z")
            finally:
                if pid_file.exists():
                    try:
                        os.kill(int(pid_file.read_text()), 9)
                    except ProcessLookupError:
                        pass

    def test_short_sequence_does_not_satisfy_ten_frame_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            static, sequence = root/"static", root/"sequence"
            static.mkdir()
            sequence.mkdir()
            (static/"run_manifest.json").write_text(json.dumps({"scenes": [{"state": "complete"}]}))
            (sequence/"manifest.json").write_text(json.dumps({"requested_frames": 2, "frames": [{}, {}]}))
            with self.assertRaisesRegex(ValueError, "exactly ten"):
                acceptance.verify_results(static, sequence)

    def test_native_crash_cannot_pass_on_zero_python_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, 'Native engine crashed'):
                acceptance.run_command([sys.executable, '-c', "print('Unhandled Exception: SIGSEGV')"],
                                       Path(directory)/'crash.log')

    def test_moving_excerpt_skips_idle_prefix_and_preserves_original(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, destination = root/'original.json', root/'moving.json'
            document = {'schema_version': '1.0.0', 'type': 'spear.teleop_camera_path',
                        'map': 'museum', 'map_path': '/Game/Museum/Maps/Demo', 'samples': []}
            for index in range(41):
                t = index/10.0
                document['samples'].append({'index': index, 'time_seconds': t + 5.0,
                    'camera': {'camera_location': {'X': max(0.0, t - 2.0)*100.0, 'Y': 0.0, 'Z': 100.0},
                               'camera_rotation': {'Pitch': 0.0, 'Yaw': 0.0, 'Roll': 0.0}}})
            source.write_text(json.dumps(document))
            before = source.read_bytes()
            provenance = acceptance.moving_route(source, destination)
            derived = json.loads(destination.read_text())
            self.assertEqual(len(derived['samples']), 10)
            self.assertAlmostEqual(provenance['source_start_time_seconds'], 7.0)
            self.assertGreater(provenance['motion']['translation_m'], 0.8)
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(provenance['source_sha256'], acceptance.dataset.sha256_file(source))


if __name__ == "__main__":
    unittest.main()
