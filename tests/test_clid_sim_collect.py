import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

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


class ClidSimCollectTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
