import json
import dataclasses
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import contextlib

import cv2
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples" / "flashlight"))
import clid_sim_collect as collect
import clid_sim_dataset as dataset


class FakeLogger:
    def __init__(self):
        self.events = []

    def log(self, event, preview, **kwargs):
        self.events.append((dict(event), Path(preview)))
        return True

    def finish(self):
        pass


class ClidSimCollectTests(unittest.TestCase):
    def write_valid_scene(self, config):
        spec = dataset.DatasetSpec(width=2, height=2, exposures_us=(4000,),
                                   light_levels_percent=(50,))
        writer = dataset.DatasetWriter(config.run_root, spec=spec)
        pending = writer.begin_scene(
            environment_id="sewer", scene_id="sewer-scene-000001",
            pose={"location": {"x": 0, "y": 0, "z": 100},
                  "rotation": {"pitch": 0, "yaw": 0, "roll": 0}},
            map_path=dataset.ENVIRONMENTS["sewer"]["map_path"])
        for eye in dataset.SUPPORTED_EYES:
            pending.write_array(power_percent=50, exposure_us=4000, eye=eye,
                                array=np.ones((2, 2), dtype="<u2"),
                                transaction_identity="stereo")
        return writer, pending.complete()

    def test_runtime_failure_classifier_follows_wrapped_rpc_timeout(self):
        rpc = RuntimeError("rpc::timeout: Timeout of 60000ms")
        wrapped = RuntimeError("capture failed")
        wrapped.__cause__ = rpc
        self.assertTrue(collect._is_recoverable_runtime_failure(wrapped))
        self.assertTrue(collect._is_recoverable_runtime_failure(
            collect.capture.RuntimeUnhealthyError("poisoned runtime")))
        self.assertFalse(collect._is_recoverable_runtime_failure(
            RuntimeError("dataset manifest mismatch")))

    def config(self, root: Path) -> collect.CollectionConfig:
        value = {
            "schema_version": collect.FORMAT,
            "collection_id": "unit-test",
            "output_root": str(root),
            "environments": {"sewer": 1, "museum": 1, "shopping_mall_scene": 1},
            "capture": {
                "rig": "/rig", "editor": "/editor", "scene_light_intensity_scale": 0.5,
                "integration_samples": 8, "render_scale": 2, "startup_frames": 90,
                "warmup_frames": 30, "max_capture_retries": 1,
            },
            "assessment": {
                "model": "gpt-5.6-luna", "reasoning_effort": "low",
                "exposure_us": 4000, "light_percent": 50, "timeout_seconds": 180,
                "command_retries": 1, "max_consecutive_failures": 2,
                "max_attempts_per_accepted_scene": 3,
            },
            "wandb": {"project": "spear-clid-sim", "entity": None, "mode": "online"},
            "guards": {"minimum_free_bytes": 1, "maximum_run_bytes": 10**9,
                       "scene_deadline_seconds": 1800, "batch_deadline_seconds": 14400},
        }
        path = root / "config.yaml"
        path.write_text(yaml.safe_dump(value), encoding="utf-8")
        return collect.CollectionConfig.load(path)

    def write_scene(self, config, scene_id="sewer-scene-000001") -> Path:
        scene = config.run_root / "sewer" / scene_id
        scene.mkdir(parents=True)
        captures = []
        for eye, fill in (("left", 8000), ("right", 12000)):
            relative = f"P0.50/{scene_id}_P0.50_E004000_{eye}.npy"
            path = scene / relative
            path.parent.mkdir(exist_ok=True)
            value = np.full((8, 10), fill, dtype="<u2")
            np.save(path, value, allow_pickle=False)
            captures.append({"eye": eye, "power_percent": 50, "exposure_us": 4000,
                             "path": relative, "sha256": dataset.sha256_file(path),
                             "size_bytes": path.stat().st_size})
        record = {"state": "complete", "environment_id": "sewer", "scene_id": scene_id,
                  "map_path": dataset.ENVIRONMENTS["sewer"]["map_path"],
                  "pose": {"location": {"x": 0, "y": 0, "z": 100},
                           "rotation": {"pitch": 0, "yaw": 0, "roll": 0}},
                  "pose_sha256": "pose", "interior_evidence": {"accepted": True},
                  "captures": captures}
        collect._atomic_json(scene / dataset.SCENE_MANIFEST_NAME, record)
        manifest = dataset.default_manifest()
        manifest["scenes"] = [{"environment_id": "sewer", "scene_id": scene_id,
                               "path": f"sewer/{scene_id}", "state": "complete",
                               "map_path": record["map_path"]}]
        collect._atomic_json(config.run_root / dataset.MANIFEST_NAME, manifest)
        return scene

    def assessment(self, verdict="accept"):
        return {"schema_version": collect.ASSESSMENT_FORMAT, "prompt_version": "1.0.0",
                "model": "gpt-5.6-luna", "verdict": verdict, "confidence": 0.9,
                "summary": "Usable interior scene.", "issues": [],
                "checks": {"interior": "pass", "framing": "pass", "camera_collision": "pass",
                           "rendering_artifacts": "pass", "lighting_plausibility": "pass"},
                "created_at": collect._now(), "preview": "preview_050pct_004000us_stereo.png",
                "preview_sha256": "pending", "environment_id": "sewer",
                "scene_id": "sewer-scene-000001"}

    def test_first_config_names_all_three_environments_with_ten_each(self):
        config = collect.CollectionConfig.load(collect.DEFAULT_CONFIG)
        self.assertEqual(config.environments,
                         {"sewer": 10, "museum": 10, "shopping_mall_scene": 10})
        self.assertEqual(collect.plan(config)["maximum_attempts"], 90)

    def test_fast_mode_is_explicit_and_updates_plan_and_capture_args(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            collect.apply_fast_mode(config)
            self.assertEqual(config.value["capture"]["quality_profile"], "fast_smoke")
            self.assertEqual(config.value["capture"]["integration_samples"], 2)
            self.assertEqual(config.value["capture"]["render_scale"], 1)
            self.assertFalse(config.value["assessment"]["enabled"])
            self.assertEqual(collect.plan(config)["schedule"]["integration_samples"], 2)
            self.assertEqual(collect.plan(config)["schedule"]["render_scale"], 1)
            args = collect._capture_args(config)
            self.assertEqual((args.quality_profile, args.integration_samples, args.render_scale),
                             ("fast_smoke", 2, 1))

    def test_preview_is_side_by_side_at_exact_coordinate(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            scene = self.write_scene(config)
            preview = collect.create_preview(scene, light=50, exposure=4000)
            image = cv2.imread(str(preview))
            self.assertEqual(image.shape, (8, 28, 3))

    def test_rejection_compacts_raw_and_removes_dataset_index(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            scene = self.write_scene(config)
            preview = collect.create_preview(scene, light=50, exposure=4000)
            assessment = self.assessment("reject")
            assessment["preview_sha256"] = dataset.sha256_file(preview)
            collect._atomic_json(scene / "assessment.json", assessment)
            retained = collect.compact_rejected(config, scene, assessment, 1)
            self.assertTrue(retained.is_file())
            self.assertFalse(scene.exists())
            self.assertEqual(json.loads((config.run_root / dataset.MANIFEST_NAME).read_text())["scenes"], [])
            evidence = json.loads((retained.parent / "rejection.json").read_text())
            self.assertEqual(evidence["removed_array_count"], 2)
            self.assertEqual(len(list(retained.parent.rglob("*.npy"))), 0)

    def test_live_writer_reconciliation_prevents_rejected_scene_reintroduction(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            scene = self.write_scene(config)
            writer = dataset.DatasetWriter(config.run_root)
            preview = collect.create_preview(scene, light=50, exposure=4000)
            assessment = self.assessment("reject")
            assessment["preview_sha256"] = dataset.sha256_file(preview)
            collect._atomic_json(scene / "assessment.json", assessment)
            collect.compact_rejected(config, scene, assessment, 1)
            writer.reconcile_scenes()
            writer._write_manifest()
            self.assertEqual(writer.manifest["scenes"], [])
            self.assertEqual(json.loads((config.run_root / dataset.MANIFEST_NAME).read_text())["scenes"], [])

    def test_callback_failure_after_full_contract_compaction_cannot_restore_scene(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            spec = dataset.DatasetSpec(width=2, height=2)
            writer = dataset.DatasetWriter(config.run_root, spec=spec)
            pose = {"location": {"x": 0, "y": 0, "z": 100},
                    "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}
            pending = writer.begin_scene(environment_id="sewer", scene_id="sewer-scene-000001",
                                         pose=pose, map_path=dataset.ENVIRONMENTS["sewer"]["map_path"])
            pixels = np.ones((2, 2), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in dataset.SUPPORTED_EYES:
                        pending.write_array(power_percent=power, exposure_us=exposure,
                                            eye=eye, array=pixels,
                                            transaction_identity=f"{power}-{exposure}")
            scene = pending.complete()
            self.assertEqual(len(collect._scene_manifest(scene)["captures"]), 110)

            def reject_then_fail(final, _elapsed):
                assessment = self.assessment("reject")
                assessment["preview_sha256"] = "not-needed-for-compaction"
                (final / assessment["preview"]).write_bytes(b"preview")
                collect._atomic_json(final / "assessment.json", assessment)
                collect.compact_rejected(config, final, assessment, 1)
                raise OSError("event/state write failed after compaction")

            args = type("Args", (), {})()
            args.scene_completed_callback = reject_then_fail
            with self.assertRaisesRegex(OSError, "event/state"):
                collect.capture._notify_scene_completed(args, writer, scene, 1.0)
            writer._write_manifest()  # models capture cleanup's final flush
            self.assertEqual(writer.manifest["scenes"], [])
            self.assertEqual(json.loads((config.run_root / dataset.MANIFEST_NAME).read_text())["scenes"], [])

    def test_incremental_callback_compaction_preserves_index_even_when_callback_fails(self):
        for fail_callback in (False, True):
            with self.subTest(fail_callback=fail_callback), tempfile.TemporaryDirectory() as directory:
                config = self.config(Path(directory))
                writer, scene = self.write_valid_scene(config)
                writer.manifest["timing"] = {"in_memory": 9}

                def reject(final, _elapsed):
                    assessment = self.assessment("reject")
                    (final / assessment["preview"]).write_bytes(b"preview")
                    collect._atomic_json(final / "assessment.json", assessment)
                    collect.compact_rejected(config, final, assessment, 1)
                    if fail_callback:
                        raise OSError("state save failed")

                args = type("Args", (), {"incremental_audit": True,
                                          "scene_completed_callback": staticmethod(reject)})()
                with mock.patch.object(writer, "reconcile_scenes") as reconcile:
                    if fail_callback:
                        with self.assertRaisesRegex(OSError, "state save failed"):
                            collect.capture._notify_scene_completed(args, writer, scene, 1.0)
                    else:
                        collect.capture._notify_scene_completed(args, writer, scene, 1.0)
                reconcile.assert_not_called()
                writer._write_manifest()
                self.assertFalse(scene.exists())
                self.assertEqual(writer.manifest["scenes"], [])
                self.assertEqual(writer.manifest["timing"], {"in_memory": 9})
                self.assertEqual(json.loads(writer.manifest_path.read_text())["scenes"], [])

    def test_resume_validates_corrupt_pixels_before_any_runtime_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            writer, scene = self.write_valid_scene(config)
            record = collect._scene_manifest(scene)
            array = scene / record["captures"][0]["path"]
            array.write_bytes(b"corrupt")
            root_before = writer.manifest_path.read_bytes()
            with mock.patch.object(collect, "WandbLogger", return_value=FakeLogger()), \
                    mock.patch.object(collect.capture, "_make_runtime") as launch:
                with self.assertRaisesRegex(dataset.DatasetValidationError, "sewer-scene-000001"):
                    collect.run(config)
            launch.assert_not_called()
            self.assertEqual(writer.manifest_path.read_bytes(), root_before)
            self.assertEqual(array.read_bytes(), b"corrupt")

    def test_resume_recovers_valid_orphan_and_keeps_unchanged_scene_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            writer, scene = self.write_valid_scene(config)
            writer.manifest["scenes"] = []
            writer._write_manifest()
            first = collect._reconcile_root_manifest(config)
            self.assertEqual(first, {"reconciled": True, "scene_count": 1})
            with mock.patch.object(dataset, "audit_scene", wraps=dataset.audit_scene) as audit:
                second = collect._reconcile_root_manifest(config)
            self.assertEqual(second, {"reconciled": False, "scene_count": 1})
            audit.assert_called_once_with(scene, writer.spec, strict=False)

    def test_resume_reconciles_accepted_scene_after_finalization_state_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            scene = self.write_scene(config)
            record = collect._scene_manifest(scene)
            key = collect.path_collection.completion_key(
                "sewer", dataset.ENVIRONMENTS["sewer"]["map_path"], "route", record["pose"])
            record["quality_assessment"] = {"verdict": "accept"}
            record["pose_provenance"] = {
                "completion_key": key, "environment_id": "sewer",
                "map_path": dataset.ENVIRONMENTS["sewer"]["map_path"], "route_id": "route"}
            collect._atomic_json(scene / dataset.SCENE_MANIFEST_NAME, record)
            state = collect._default_state(config)
            collect._reconcile_path_completions(config, state)
            self.assertEqual(state["path_completed_keys"], [key])

    def test_full_recorded_coordinator_recovers_restart_rejection_and_orphan_index(self):
        """Exercise run -> capture_pose_batch -> capture across all recovery edges."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initial = self.config(root)
            value = initial.value
            value["environments"] = {"sewer": 3}
            value["pose_source"] = {
                "mode": "recorded_paths", "runtime_evidence_required": True,
                "paths": {"sewer": ["route.json"]},
                "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25},
                "selection": {"method": "stratified_farthest_point", "target_per_environment": 3},
                "splits": {"routes": {"route": "validation"}},
            }
            config_path = root / "recorded.yaml"
            config_path.write_text(yaml.safe_dump(value), encoding="utf-8")
            config = collect.CollectionConfig.load(config_path)
            config.run_root.mkdir(parents=True)
            run_manifest = dataset.default_manifest(environments=[
                dataclasses.replace(dataset.EnvironmentSpec.from_id("sewer"),
                                    target_scene_count=3)])
            collect._atomic_json(config.run_root / dataset.MANIFEST_NAME, run_manifest)

            poses = [{"location": {"x": float(i * 100), "y": 0., "z": 100.},
                      "rotation": {"pitch": 0., "yaw": 0., "roll": 0.}}
                     for i in range(4)]
            map_path = dataset.ENVIRONMENTS["sewer"]["map_path"]
            keys = [collect.path_collection.completion_key("sewer", map_path, "route", pose)
                    for pose in poses]

            # Authoritative final directory exists, but the root index models
            # a crash immediately after atomic rename.
            orphan = config.run_root / "sewer" / "sewer-scene-000001"
            orphan.mkdir(parents=True)
            collect._atomic_json(orphan / dataset.SCENE_MANIFEST_NAME, {
                "state": "complete", "environment_id": "sewer",
                "scene_id": orphan.name, "map_path": map_path,
                "pose": poses[0], "pose_sha256": dataset.pose_sha256(poses[0]),
                "pose_provenance": {"completion_key": keys[0], "environment_id": "sewer",
                                    "map_path": map_path, "route_id": "route"},
                "captures": []})

            selected = [{"pose": pose, "pose_sha256": dataset.pose_sha256(pose),
                         "completion_key": key, "environment_id": "sewer",
                         "map_path": map_path, "route_id": "route", "split": "validation"}
                        for pose, key in zip(poses, keys)]
            prepared = {"map_path": map_path,
                        "routes": [{"route_id": "route", "sha256": "route-sha"}],
                        "selection_identity": [
                            {name: item[name] for name in ("completion_key", "pose_sha256", "route_id", "split")}
                            for item in selected],
                        "selected": selected[:3], "replacement_candidates": selected[3:]}

            class Instance:
                def begin_frame(self): return contextlib.nullcontext()
                def end_frame(self, single_step=False): return contextlib.nullcontext()
                def close(self): pass
            class Session:
                def __init__(self, *args, **kwargs): pass
                def apply(self): pass
                def restore(self): pass
                def open(self, pose): pass
                def warmup(self, pose, frames): pass
                def set_paused(self, paused): pass
                def close(self): pass

            capture_calls = 0
            assessed = []
            def fake_capture_one(_session, writer, environment, scene_id, pose, _policy, **kwargs):
                nonlocal capture_calls
                capture_calls += 1
                if capture_calls == 2:
                    raise OSError("simulated poisoned editor after partial completion")
                final = writer.root / environment.environment_id / scene_id
                final.mkdir(parents=True)
                provenance = dict(kwargs["provenance"])
                collect._atomic_json(final / dataset.SCENE_MANIFEST_NAME, {
                    "state": "complete", "environment_id": environment.environment_id,
                    "scene_id": scene_id, "map_path": environment.map_path,
                    "pose": pose, "pose_sha256": dataset.pose_sha256(pose),
                    "pose_provenance": provenance, "captures": []})
                writer.reconcile_scenes()
                return final

            verdicts = iter(("accept", "reject", "accept", "accept"))
            def fake_assess(_config, scene):
                verdict = next(verdicts)
                assessed.append((scene.name, verdict))
                preview = scene / "preview.png"
                preview.write_bytes(b"preview")
                result = self.assessment(verdict)
                result.update({"scene_id": scene.name, "preview": preview.name,
                               "preview_sha256": dataset.sha256_file(preview)})
                collect._atomic_json(scene / "assessment.json", result)
                return result

            def fake_audit_dataset(run_root, **kwargs):
                manifest = json.loads((Path(run_root) / dataset.MANIFEST_NAME).read_text())
                counts = {"sewer": sum(item.get("environment_id") == "sewer"
                                        for item in manifest.get("scenes", []))}
                return {"state": "complete", "environment_counts": counts}

            fake_game = type("Game", (), {})()
            with mock.patch.object(collect, "WandbLogger", side_effect=lambda *a, **k: FakeLogger()), \
                    mock.patch.object(collect, "_guard_storage", return_value={}), \
                    mock.patch.object(collect, "prepare_recorded_poses",
                                      return_value={"sewer": prepared}), \
                    mock.patch.object(collect, "assess_scene", side_effect=fake_assess), \
                    mock.patch.object(dataset, "audit_scene", return_value={"state": "complete"}), \
                    mock.patch.object(dataset, "audit_dataset", side_effect=fake_audit_dataset), \
                    mock.patch.object(dataset.DatasetWriter, "audit",
                                      return_value={"state": "complete"}), \
                    mock.patch.object(collect.capture, "_ensure_writer",
                                      side_effect=lambda path, policy, rig, **kwargs: dataset.DatasetWriter(path)), \
                    mock.patch.object(collect.capture, "_make_runtime",
                                      side_effect=lambda *a: (Instance(), fake_game, object())), \
                    mock.patch.object(collect.capture, "_capture_one_scene",
                                      side_effect=fake_capture_one), \
                    mock.patch.object(collect.capture, "runtime_is_healthy", return_value=False), \
                    mock.patch("render_recorded_path.flashlight_live.get_player_controller",
                               return_value=object()), \
                    mock.patch("render_recorded_path.flashlight_live.apply_live_runtime_render_config"), \
                    mock.patch("render_recorded_path.flashlight_live.scale_scene_light_intensities",
                               return_value=(1, 0)), \
                    mock.patch("stereo_capture_session.StereoCaptureSession", Session), \
                    mock.patch("static_render_settings.StaticRenderSettings", Session), \
                    mock.patch("sewer_stereo_raw.load_calibration", return_value={}):
                state = collect.run(config)

            self.assertEqual(state["accepted"], {"sewer": 3})
            self.assertEqual(state["rejected"], {"sewer": 1})
            self.assertEqual(state["attempted"], {"sewer": 4})
            self.assertEqual(len(state["path_completed_keys"]), 3)
            self.assertEqual(len(set(state["path_completed_keys"])), 3)
            self.assertEqual(assessed[0], ("sewer-scene-000001", "accept"))
            self.assertEqual(capture_calls, 4)
            final_manifest = json.loads((config.run_root / dataset.MANIFEST_NAME).read_text())
            scene_ids = [item["scene_id"] for item in final_manifest["scenes"]]
            self.assertEqual(len(scene_ids), 3)
            self.assertEqual(len(scene_ids), len(set(scene_ids)))
            self.assertIn("sewer-scene-000001", scene_ids)
            self.assertEqual(final_manifest["state"], "complete")
            self.assertIsNotNone(final_manifest["completed_at"])
            self.assertEqual(
                [(item["environment_id"], item["target_scene_count"])
                 for item in final_manifest["environments"]],
                [("sewer", 3)])

    def test_completion_reconciliation_removes_stale_and_unqualified_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            state = collect._default_state(config)
            state["path_completed_keys"] = ["stale-key"]
            collect._reconcile_path_completions(config, state)
            self.assertEqual(state["path_completed_keys"], [])

    def test_recorded_config_requires_exact_bounded_full_quality_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.config(root)
            value = config.value
            value["pose_source"] = {
                "mode": "recorded_paths", "paths": {name: ["route.json"] for name in value["environments"]},
                "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25},
                "selection": {"method": "stratified_farthest_point", "target_per_environment": 1},
                "splits": {"routes": {"route": "validation"}}}
            path = root / "recorded.yaml"
            path.write_text(yaml.safe_dump(value), encoding="utf-8")
            collect.CollectionConfig.load(path)
            value["capture"]["integration_samples"] = 4
            path.write_text(yaml.safe_dump(value), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "full-quality"):
                collect.CollectionConfig.load(path)

    def test_recorded_config_allows_large_target_with_bounded_runtime_batches(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.config(root)
            value = config.value
            value["environments"] = {"sewer": 100}
            value["pose_source"] = {
                "mode": "recorded_paths", "paths": {"sewer": ["route.json"]},
                "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25},
                "selection": {"method": "stratified_farthest_point", "target_per_environment": 100},
                "splits": {"default": "train", "routes": {}}}
            value["capture"]["environment_batch_size"] = 10
            path = root / "recorded-large.yaml"
            path.write_text(yaml.safe_dump(value), encoding="utf-8")
            loaded = collect.CollectionConfig.load(path)
            self.assertEqual(loaded.environments, {"sewer": 100})
            self.assertEqual(collect._capture_args(loaded).batch_size, 10)

            value["capture"]["environment_batch_size"] = 11
            path.write_text(yaml.safe_dump(value), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "within 1..10"):
                collect.CollectionConfig.load(path)

    def test_coordinator_wires_live_calibration_gates_and_extractor(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            config.value["pose_source"] = {
                "mode": "recorded_paths", "runtime_evidence_required": True,
                "paths": {"sewer": [str(Path(directory) / "route.json")]},
                "location_units_per_meter": 100, "runtime_thresholds": {"near_plane_probe_cm": 25}}
            evidence, gates = object(), (("gate", object()),)
            expected = {"environment_id": "sewer", "selected": []}
            with mock.patch("sewer_stereo_raw.load_calibration", return_value={"rig": True}) as calibration, \
                    mock.patch.object(collect.capture, "RecordedPathRuntimeEvidence",
                                      return_value=evidence) as evidence_type, \
                    mock.patch.object(collect.path_collection, "runtime_clearance_gates",
                                      return_value=gates) as gate_builder, \
                    mock.patch.object(collect.path_collection, "prepare_environment",
                                      return_value=expected) as prepare:
                result = collect.prepare_recorded_poses(config, environment_id="sewer", game=object())
            self.assertIs(result["sewer"], expected)
            calibration.assert_called_once_with(config.value["capture"]["rig"])
            evidence_type.assert_called_once_with(mock.ANY, units_per_meter=100.0,
                                                  calibration={"rig": True})
            gate_builder.assert_called_once_with({}, evidence, {"near_plane_probe_cm": 25})
            self.assertIs(prepare.call_args.kwargs["extractor"], evidence)
            self.assertEqual(prepare.call_args.kwargs["extra_gates"], gates)

    def test_assessment_invokes_luna_read_only_and_persists_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            scene = self.write_scene(config)
            response = self.assessment("accept")
            for key in ("schema_version", "prompt_version", "model", "created_at", "preview",
                        "preview_sha256", "environment_id", "scene_id"):
                response.pop(key, None)

            def fake_run(command, **kwargs):
                output = Path(command[command.index("--output-last-message") + 1])
                output.write_text(json.dumps(response), encoding="utf-8")
                self.assertEqual(command[command.index("--model") + 1], "gpt-5.6-luna")
                self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
                self.assertIn("--ephemeral", command)
                self.assertIn("--skip-git-repo-check", command)
                return mock.Mock(returncode=0, stdout="", stderr="")

            with mock.patch.object(collect.subprocess, "run", side_effect=fake_run):
                result = collect.assess_scene(config, scene)
            self.assertEqual(result["verdict"], "accept")
            self.assertEqual(result["model"], "gpt-5.6-luna")
            self.assertEqual(result["representative"]["exposure_us"], 4000)
            self.assertTrue((scene / "assessment.json").is_file())

    def test_rejected_scene_number_is_not_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rejected = root / "_quarantine_luna_rejected" / "sewer" / "sewer-scene-000007.rejected-000001"
            rejected.mkdir(parents=True)
            self.assertEqual(collect.capture._max_known_scene_number(root, "sewer"), 7)

    def test_prompt_explains_clid_beacon_and_saturation_policy(self):
        prompt = collect._assessment_prompt(
            {"environment_id": "sewer", "scene_id": "scene-1", "interior_evidence": {}},
            50, 4000)
        self.assertIn("Co-Located Illumination Decomposition", prompt)
        self.assertIn("3400 lux", prompt)
        self.assertIn("60 degrees", prompt)
        self.assertIn("Do not reject solely", prompt)
        self.assertIn("useful for training CLID", prompt)
        self.assertEqual(collect.PROMPT_VERSION, "2.0.0")

    def test_lock_rejects_duplicate_runner(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            with collect.collection_lock(config):
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    with collect.collection_lock(config):
                        pass

    def test_wandb_failure_spools_event(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            config.run_root.mkdir(parents=True)
            logger = object.__new__(collect.WandbLogger)
            logger.config, logger.run, logger.wandb = config, None, None
            self.assertFalse(logger.log({"attempt_index": 1, "luna_comment": "ok"}, Path("preview.png")))
            queued = (config.run_root / collect.PENDING_WANDB_NAME).read_text()
            self.assertIn('"attempt_index":1', queued)

    def test_disabled_and_offline_wandb_do_not_import_or_authenticate(self):
        for mode in ("disabled", "offline"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                config = self.config(Path(directory))
                config.value["wandb"]["mode"] = mode
                config.value["assessment"]["enabled"] = False
                state = collect._default_state(config)
                with mock.patch.dict(sys.modules, {"wandb": None}), \
                        mock.patch.object(collect, "_guard_storage", return_value={}):
                    logger = collect.WandbLogger(config, state, required=True)
                    preflight = collect.preflight(config, runtime=False)
                    logged = logger.log({"attempt_index": 1, "luna_comment": "ok"},
                                        Path("preview.png"))
                    logger.finish()
                self.assertEqual(preflight["state"], "pass")
                self.assertEqual(preflight["wandb"]["mode"], mode)
                self.assertIsNone(logger.run)
                spool = config.run_root / collect.PENDING_WANDB_NAME
                if mode == "disabled":
                    self.assertFalse(logged)
                    self.assertFalse(spool.exists())
                else:
                    self.assertFalse(logged)
                    self.assertEqual(json.loads(spool.read_text())["attempt_index"], 1)

    def test_online_wandb_still_requires_authentication(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(Path(directory))
            fake_wandb = mock.Mock()
            fake_wandb.Api.return_value.api_key = None
            with mock.patch.dict(sys.modules, {"wandb": fake_wandb}):
                with self.assertRaisesRegex(RuntimeError, "not authenticated"):
                    collect.WandbLogger(config, collect._default_state(config), required=True)
            fake_wandb.init.assert_not_called()


if __name__ == "__main__":
    unittest.main()
