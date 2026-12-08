import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples" / "flashlight"))
import clid_sim_dataset as sim


class ClidSimDatasetTests(unittest.TestCase):
    def complete_scene(self, directory):
        spec = self.small_spec()
        writer = sim.DatasetWriter(directory, spec=spec)
        pending = writer.begin_scene(
            environment_id="sewer", scene_id="sewer-scene-000001", pose=self.pose(),
            map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
        for power in spec.light_levels_percent:
            for exposure in spec.exposures_us:
                for eye in sim.SUPPORTED_EYES:
                    pending.write_array(
                        power_percent=power, exposure_us=exposure, eye=eye,
                        array=np.zeros((spec.height, spec.width), dtype="<u2"),
                        transaction_identity=f"{power}-{exposure}")
        return writer, pending.complete()

    def small_spec(self):
        return sim.DatasetSpec(width=4, height=4, exposures_us=(1000, 2000),
                               light_levels_percent=(0, 100), integration_samples=2,
                               render_scale=1)

    def pose(self):
        return {"location": {"x": 1, "y": 2, "z": 1},
                "rotation": {"pitch": 0, "yaw": 30, "roll": 0}}

    def interior_evidence(self):
        return {
            "contract": "spear.interior_pose_acceptance.v1", "accepted": True,
            "floor": {"normal_z": 1.0},
            "ceiling": {"hit": True, "distance_cm": 250.0},
            "horizontal": {"clearance_ok": True, "enclosure_ok": True, "hit_count": 4},
        }

    def test_authoritative_environment_names_and_paths(self):
        self.assertEqual(sim.ENVIRONMENTS["sewer"]["map_path"], "/Game/ASewerage/Maps/Sewerage")
        self.assertEqual(sim.ENVIRONMENTS["museum"]["map_path"], "/Game/Museum/Maps/Demo")
        self.assertEqual(sim.ENVIRONMENTS["shopping_mall_scene"]["map_path"], "/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL")

    def test_registry_follows_ledger_without_expanding_legacy_default_targets(self):
        ledger = json.loads((ROOT / "docs" / "environment_ledger.json").read_text())
        self.assertEqual(
            {name: item["map_path"] for name, item in sim.ENVIRONMENTS.items()},
            {item["alias"]: item["unreal_map_path"] for item in ledger["environments"]})
        manifest = sim.default_manifest()
        self.assertEqual([item["environment_id"] for item in manifest["environments"]],
                         ["sewer", "museum", "shopping_mall_scene"])
        self.assertEqual(sum(item["target_scene_count"] for item in manifest["environments"]), 500)
        self.assertEqual(sim.ENVIRONMENTS["cyberpunk_market"]["target_scene_count"], 179)
        self.assertEqual(sim.ENVIRONMENTS["home_interior"]["target_scene_count"], 16)
        self.assertEqual(sim.ENVIRONMENTS["apartment_0000"]["target_scene_count"], 1)

    def test_strict_reconcile_rejects_damage_before_mutating_root_index(self):
        for damage in ("corrupt_array", "missing_array", "missing_sidecar", "missing_directory",
                       "malformed_manifest", "map_drift"):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as directory:
                writer, scene = self.complete_scene(directory)
                root_before = writer.manifest_path.read_bytes()
                record = json.loads((scene / sim.SCENE_MANIFEST_NAME).read_text())
                array = scene / record["captures"][0]["path"]
                if damage == "corrupt_array":
                    array.write_bytes(b"corrupt")
                elif damage == "missing_array":
                    array.unlink()
                elif damage == "missing_sidecar":
                    (scene / record["captures"][0]["sidecar"]).unlink()
                elif damage == "missing_directory":
                    shutil.rmtree(scene)
                elif damage == "malformed_manifest":
                    (scene / sim.SCENE_MANIFEST_NAME).write_text("[]")
                else:
                    record["map_path"] = "/Game/wrong-map"
                    (scene / sim.SCENE_MANIFEST_NAME).write_text(json.dumps(record))
                resumed = sim.DatasetWriter(directory, spec=writer.spec, reconcile=False)
                with self.assertRaisesRegex(sim.DatasetValidationError, "sewer-scene-000001"):
                    resumed.reconcile_scenes(strict=True)
                self.assertEqual(writer.manifest_path.read_bytes(), root_before)
                if damage == "corrupt_array":
                    self.assertEqual(array.read_bytes(), b"corrupt")
                if damage != "missing_directory":
                    self.assertTrue(scene.is_dir())

    def test_strict_reconcile_recovers_orphan_with_one_scene_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            writer, scene = self.complete_scene(directory)
            writer.manifest["scenes"] = []
            writer._write_manifest()
            resumed = sim.DatasetWriter(directory, spec=writer.spec, reconcile=False)
            with mock.patch.object(sim, "audit_scene", wraps=sim.audit_scene) as audit:
                result = resumed.reconcile_scenes(strict=True)
            self.assertEqual(result, {"reconciled": True, "scene_count": 1})
            self.assertEqual(audit.call_count, 1)
            self.assertEqual(resumed.manifest["scenes"][0]["scene_id"], scene.name)

    def test_deterministic_pose_plan_is_stable_and_spaced(self):
        first = sim.deterministic_pose_plan("sewer", 8, seed=7,
                                           bounds=sim.PoseBounds(-4, 4, -4, 4, 1))
        second = sim.deterministic_pose_plan("sewer", 8, seed=7,
                                            bounds=sim.PoseBounds(-4, 4, -4, 4, 1))
        self.assertEqual(first, second)
        self.assertEqual([item["pose_sha256"] for item in first],
                         [sim.pose_sha256(item["pose"]) for item in first])
        for left, right in zip(first, first[1:]):
            self.assertNotEqual(left["pose_sha256"], right["pose_sha256"])

    def test_atomic_scene_write_resume_and_audit(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            scene = writer.begin_scene(environment_id="sewer", scene_id="scene-000001",
                                       pose=self.pose(), map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
            image = np.arange(16, dtype="<u2").reshape(4, 4)
            scene.write_array(power_percent=0, exposure_us=1000, eye="left", array=image,
                              transaction_identity="0-1000")
            # A fresh writer resumes the atomically retained in-progress directory.
            resumed = sim.DatasetWriter(directory, spec=spec).begin_scene(
                environment_id="sewer", scene_id="scene-000001", pose=self.pose(),
                map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        if (power, exposure, eye) != (0, 1000, "left"):
                            resumed.write_array(power_percent=power, exposure_us=exposure,
                                                eye=eye, array=image,
                                                transaction_identity=f"{power}-{exposure}")
            final = resumed.complete()
            self.assertTrue((final / sim.SCENE_MANIFEST_NAME).is_file())
            audit = sim.audit_dataset(directory, strict=True)
            self.assertEqual(audit["state"], "complete")
            self.assertEqual(audit["scene_count"], 1)
            self.assertEqual(audit["array_count"], spec.array_count)
            self.assertEqual(audit["pair_count"], spec.pair_count)
            self.assertEqual(json.loads((Path(directory) / sim.MANIFEST_NAME).read_text())["scenes"][0]["state"], "complete")

    def test_audit_excludes_named_root_quarantine_and_reports_summary(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            scene = writer.begin_scene(environment_id="sewer", scene_id="scene-000001",
                                       pose=self.pose(), map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
            image = np.zeros((4, 4), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        scene.write_array(power_percent=power, exposure_us=exposure, eye=eye,
                                          array=image, transaction_identity=f"{power}-{exposure}")
            scene.complete()
            quarantine = Path(directory) / "_quarantine_old" / "sewer" / "sewer-scene-999999"
            quarantine.mkdir(parents=True)
            (quarantine / "failure.txt").write_text("diagnostic", encoding="utf-8")
            (Path(directory) / "qa_review" / "images").mkdir(parents=True)
            audit = sim.audit_dataset(directory, strict=True)
            self.assertEqual(audit["state"], "complete")
            self.assertEqual(audit["scene_count"], 1)
            self.assertEqual(audit["quarantine"], [{"path": "_quarantine_old", "scene_count": 1,
                                                     "file_count": 1, "bytes": 10}])

    def test_audit_excludes_pose_selection_metadata_but_rejects_real_undeclared_scene(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            selection = Path(directory) / "pose_selection" / "sewer"
            selection.mkdir(parents=True)
            for name in ("candidate_ledger.json", "coverage_report.json", "pose_selection.json"):
                (selection / name).write_text("{}", encoding="utf-8")

            audit = sim.audit_dataset(directory, strict=True)
            self.assertEqual(audit["state"], "complete")
            self.assertNotIn("undeclared scene: pose_selection/sewer", audit["errors"])

            (Path(directory) / "sewer" / "sewer-scene-999999").mkdir(parents=True)
            audit = sim.audit_dataset(directory)
            self.assertEqual(audit["state"], "failed")
            self.assertIn("undeclared scene: sewer/sewer-scene-999999", audit["errors"])
            with self.assertRaisesRegex(
                    sim.DatasetValidationError,
                    "undeclared scene: sewer/sewer-scene-999999"):
                sim.audit_dataset(directory, strict=True)

    def test_finalize_stays_in_progress_when_real_undeclared_scene_exists(self):
        spec = self.small_spec()
        environment = sim.EnvironmentSpec(
            environment_id="sewer", display_name="Sewerage",
            map_path=sim.ENVIRONMENTS["sewer"]["map_path"], target_scene_count=1,
            usability=sim.ENVIRONMENTS["sewer"]["usability"])
        manifest = sim.default_manifest(spec=spec, environments=(environment,))
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec, manifest=manifest)
            scene = writer.begin_scene(
                environment_id="sewer", scene_id="sewer-scene-000001", pose=self.pose(),
                map_path=environment.map_path)
            image = np.zeros((4, 4), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        scene.write_array(
                            power_percent=power, exposure_us=exposure, eye=eye, array=image,
                            transaction_identity=f"{power}-{exposure}")
            scene.complete()
            selection = Path(directory) / "pose_selection" / "sewer"
            selection.mkdir(parents=True)
            (selection / "pose_selection.json").write_text("{}", encoding="utf-8")
            (Path(directory) / "sewer" / "sewer-scene-999999").mkdir()

            with self.assertRaisesRegex(
                    sim.DatasetValidationError,
                    "undeclared scene: sewer/sewer-scene-999999"):
                writer.finalize_dataset()

            persisted = json.loads((Path(directory) / sim.MANIFEST_NAME).read_text())
            self.assertEqual(persisted["state"], "in_progress")
            self.assertIsNone(persisted["completed_at"])
            self.assertFalse((Path(directory) / sim.AUDIT_NAME).exists())

    def test_writer_rejects_wrong_dtype_duplicate_and_partial_finalize(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            scene = writer.begin_scene(environment_id="museum", scene_id="scene-000001", pose=self.pose())
            with self.assertRaises(sim.DatasetValidationError):
                scene.write_array(power_percent=0, exposure_us=1000, eye="left",
                                  array=np.zeros((4, 4), dtype=np.uint8))
            image = np.zeros((4, 4), dtype="<u2")
            scene.write_array(power_percent=0, exposure_us=1000, eye="left", array=image)
            with self.assertRaisesRegex(sim.DatasetValidationError, "duplicate"):
                scene.write_array(power_percent=0, exposure_us=1000, eye="left", array=image)
            with self.assertRaisesRegex(sim.DatasetValidationError, "requires"):
                scene.complete()

    def test_audit_rejects_mismatched_stereo_transactions(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            scene = writer.begin_scene(environment_id="sewer", scene_id="scene-000002", pose=self.pose(),
                                       map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
            image = np.zeros((4, 4), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        transaction = f"{power}-{exposure}" + ("-mismatch" if eye == "right" and power == 100 else "")
                        scene.write_array(power_percent=power, exposure_us=exposure, eye=eye,
                                          array=image, transaction_identity=transaction)
            with self.assertRaisesRegex(sim.DatasetValidationError, "transaction mismatch"):
                scene.complete()

    def test_audit_rejects_missing_stereo_transaction_identity(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            scene = writer.begin_scene(environment_id="sewer", scene_id="scene-000004", pose=self.pose(),
                                       map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
            image = np.zeros((4, 4), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        scene.write_array(power_percent=power, exposure_us=exposure, eye=eye,
                                          array=image, transaction_identity=None)
            with self.assertRaisesRegex(sim.DatasetValidationError, "transaction identity"):
                scene.complete()

    def test_new_scene_requires_interior_evidence_but_legacy_scene_is_unverified(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            legacy = writer.begin_scene(environment_id="sewer", scene_id="scene-legacy",
                                        pose=self.pose(), map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
            image = np.zeros((4, 4), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        legacy.write_array(power_percent=power, exposure_us=exposure, eye=eye,
                                           array=image, transaction_identity=f"legacy-{power}-{exposure}")
            legacy.complete()
            self.assertEqual(sim.audit_scene(Path(directory) / "sewer" / "scene-legacy", spec)
                             ["interior_evidence_state"], "legacy_unverified")

            accepted = writer.begin_scene(environment_id="sewer", scene_id="scene-accepted",
                                          pose=self.pose(), map_path=sim.ENVIRONMENTS["sewer"]["map_path"],
                                          interior_evidence=self.interior_evidence())
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        accepted.write_array(power_percent=power, exposure_us=exposure, eye=eye,
                                             array=image, transaction_identity=f"accepted-{power}-{exposure}")
            accepted.complete()
            result = sim.audit_scene(Path(directory) / "sewer" / "scene-accepted", spec, strict=True)
            self.assertEqual(result["interior_evidence_state"], "required")

    def test_required_interior_evidence_fails_closed(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            scene = writer.begin_scene(environment_id="sewer", scene_id="scene-accepted",
                                       pose=self.pose(), map_path=sim.ENVIRONMENTS["sewer"]["map_path"],
                                       interior_evidence=self.interior_evidence())
            image = np.zeros((4, 4), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        scene.write_array(power_percent=power, exposure_us=exposure, eye=eye,
                                          array=image, transaction_identity=f"{power}-{exposure}")
            scene.update_metadata(interior_evidence=None)
            with self.assertRaisesRegex(sim.DatasetValidationError, "missing required interior evidence"):
                scene.complete()

    def test_reconcile_restores_root_index_and_finalization_is_idempotent(self):
        spec = self.small_spec()
        with tempfile.TemporaryDirectory() as directory:
            writer = sim.DatasetWriter(directory, spec=spec)
            scene = writer.begin_scene(environment_id="sewer", scene_id="scene-000003", pose=self.pose(),
                                       map_path=sim.ENVIRONMENTS["sewer"]["map_path"])
            image = np.zeros((4, 4), dtype="<u2")
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        scene.write_array(power_percent=power, exposure_us=exposure, eye=eye,
                                          array=image, transaction_identity=f"{power}-{exposure}")
            final = scene.complete()
            manifest_path = Path(directory) / sim.MANIFEST_NAME
            manifest = json.loads(manifest_path.read_text())
            manifest["scenes"] = []
            manifest_path.write_text(json.dumps(manifest))
            resumed = sim.DatasetWriter(directory, spec=spec)
            self.assertEqual(len(resumed.manifest["scenes"]), 1)
            self.assertEqual(resumed.reconcile_scenes()["scene_count"], 1)
            self.assertEqual(scene.complete(), final)


if __name__ == "__main__":
    unittest.main()
