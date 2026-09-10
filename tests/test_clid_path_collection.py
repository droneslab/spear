import gc
import json
from pathlib import Path
import sys
import tempfile
import unittest
import weakref
from unittest import mock

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples" / "flashlight"))
import clid_path_collection as paths
import clid_sim_capture as capture


FIXTURE = ROOT / "examples/flashlight/configs/fixtures/clid_sim_pilot_sewer_route.json"
MAP = "/Game/ASewerage/Maps/Sewerage"


def candidate(index, distance, value, route="r"):
    pose = {"location": {"x": distance * 100, "y": 0, "z": 100},
            "rotation": {"pitch": 0, "yaw": index * 30, "roll": 0}}
    return {"environment_id": "sewer", "map_path": MAP, "route_id": route,
            "route_sha256": "a" * 64, "source_path": "/route.json",
            "source_index": index, "path_distance_m": distance, "pose": pose,
            "pose_sha256": paths.pose_hash(pose), "triggers": ["route_start"],
            "descriptor": {"values": {"depth_median_m": value,
                                         "enclosure_score": value / 10,
                                         "fine_texture_score": value / 10,
                                         "predicted_saturation_risk": value / 10}}}


class PathCollectionTests(unittest.TestCase):
    def test_load_hash_normalization_and_map_identity(self):
        route = paths.load_recorded_path(FIXTURE, environment_id="sewer", expected_map_path=MAP)
        self.assertEqual(route.sha256, paths.load_recorded_path(
            FIXTURE, environment_id="sewer", expected_map_path=MAP).sha256)
        self.assertEqual(route.samples[2]["pose"]["rotation"]["yaw"], -150.932263829)
        with self.assertRaisesRegex(ValueError, "map identity"):
            paths.load_recorded_path(FIXTURE, environment_id="museum", expected_map_path="wrong")

    def test_malformed_nonfinite_and_nonmonotonic_paths_fail(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            malformed = root / "bad.json"
            malformed.write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "malformed recorded path"):
                paths.load_recorded_path(malformed, environment_id="sewer", expected_map_path=MAP)
            value = json.loads(FIXTURE.read_text())
            value["samples"][1]["time_seconds"] = -1
            malformed.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not monotonic"):
                paths.load_recorded_path(malformed, environment_id="sewer", expected_map_path=MAP)

    def test_resampler_uses_arc_length_heading_and_scene_change(self):
        route = paths.load_recorded_path(FIXTURE, environment_id="sewer", expected_map_path=MAP)
        result = paths.resample_path(route, distance_m=1.5, heading_degrees=25)
        self.assertEqual([item["source_index"] for item in result], [0, 1, 2, 2, 2])
        self.assertIn("arc_length", result[1]["triggers"])
        self.assertIn("heading", result[3]["triggers"])
        self.assertEqual([item["path_distance_m"] for item in result if "arc_length" in item["triggers"]],
                         [1.5, 3.0, 4.5])
        self.assertTrue(any("source_observation" not in item for item in result))
        self.assertTrue(all(item["source_observation"]["pose_sha256"] == item["pose_sha256"]
                            for item in result if "source_observation" in item))

    def test_resampler_can_emit_fixed_arc_length_only(self):
        route = paths.load_recorded_path(FIXTURE, environment_id="sewer", expected_map_path=MAP)
        result = paths.resample_path(route, distance_m=1.5, heading_degrees=25,
                                    heading_enabled=False, scene_change_enabled=False)
        self.assertEqual([item["path_distance_m"] for item in result], [0.0, 1.5, 3.0, 4.5])
        self.assertEqual(result[0]["triggers"], ["route_start"])
        self.assertTrue(all(item["triggers"] == ["arc_length"] for item in result[1:]))

    def test_pilot_route_preserves_observed_integrity_provenance(self):
        route = paths.load_recorded_path(FIXTURE, environment_id="sewer", expected_map_path=MAP)
        provenance = route.source_provenance
        self.assertEqual(provenance["derivation"],
                         "ordered_subset_of_runtime_observed_integrity_audited_scenes")
        observations = provenance["observations"]
        self.assertEqual([item["scene_id"] for item in observations], [
            "sewer-scene-000112", "sewer-scene-000058", "sewer-scene-000081"])
        self.assertEqual([item["pose_sha256"] for item in observations],
                         [paths.pose_hash(sample["pose"]) for sample in route.samples])
        self.assertTrue(all(item["audit_state"] == "complete" and item["array_count"] == 110
                            and item["quality_verdict"] == "accept" for item in observations))
        segment_lengths = [paths._distance(route.samples[index - 1]["pose"]["location"],
                                           route.samples[index]["pose"]["location"], 100)
                           for index in range(1, len(route.samples))]
        self.assertTrue(all(1.5 < length < 2.5 for length in segment_lengths))

    def test_completion_identity_is_map_and_route_qualified(self):
        pose = candidate(0, 0, 1)["pose"]
        first = paths.completion_key("sewer", MAP, "route-a", pose)
        self.assertNotEqual(first, paths.completion_key("museum", "/Game/Museum/Maps/Demo", "route-a", pose))
        self.assertNotEqual(first, paths.completion_key("sewer", MAP, "route-b", pose))

    def test_ledger_records_collision_rejection_and_repair(self):
        items = [candidate(0, 0, 1), candidate(1, 2, 2)]
        ledger = paths.CandidateLedger("sewer")
        def collision(item):
            return paths.GateResult(item["source_index"] == 0, "rig_collision_clearance",
                                    {"clearance_m": 0.1})
        accepted = ledger.evaluate(items, [("collision", collision)])
        self.assertEqual(len(accepted), 1)
        self.assertEqual(ledger.rejected[0]["reason"], "rig_collision_clearance")
        self.assertEqual(ledger.rejected[0]["gate"], "collision")

    def test_runtime_gate_fails_closed_with_explicit_reason(self):
        class Probe:
            def check(self, name, item, thresholds):
                if name == "left_near_plane":
                    raise RuntimeError("query missing")
                return True, {"checked": True}
        gates = paths.runtime_clearance_gates(candidate(0, 0, 1), Probe(), {})
        ledger = paths.CandidateLedger("sewer")
        ledger.evaluate([candidate(0, 0, 1)], gates)
        self.assertEqual(ledger.rejected[0]["reason"], "left_near_plane_query_unavailable")

    def test_runtime_gate_subset_retains_only_requested_hard_checks(self):
        class Probe:
            def check(self, name, item, thresholds):
                return True, {"name": name}
        gates = paths.runtime_clearance_gates(
            candidate(0, 0, 1), Probe(), {},
            names=("rig_collision_clearance", "ceiling_enclosure"))
        self.assertEqual([name for name, _gate in gates],
                         ["rig_collision_clearance", "ceiling_enclosure"])

    def test_missing_descriptors_are_unavailable_not_fabricated(self):
        descriptor = paths.extract_descriptor(candidate(0, 0, 1))
        self.assertEqual(descriptor["values"], {})
        self.assertEqual(set(descriptor["unavailable"]), set(paths.DESCRIPTOR_FIELDS))

    def test_selector_is_deterministic_diverse_and_separated(self):
        items = [candidate(i, i * 0.5, value) for i, value in enumerate((0, .1, .2, 5, 9, 10))]
        first, rejected = paths.select_diverse(items, 3, seed=7, minimum_path_distance_m=1)
        second, _ = paths.select_diverse(items, 3, seed=7, minimum_path_distance_m=1)
        self.assertEqual([x["pose_sha256"] for x in first], [x["pose_sha256"] for x in second])
        self.assertGreater(max(x["descriptor"]["values"]["depth_median_m"] for x in first) -
                           min(x["descriptor"]["values"]["depth_median_m"] for x in first), 5)
        self.assertTrue(all(abs(a["path_distance_m"] - b["path_distance_m"]) >= 1
                            for i, a in enumerate(first) for b in first[i + 1:]))
        self.assertTrue(rejected)

    def test_orientation_only_augments_explicitly_diverse_sides(self):
        item = candidate(0, 0, 1)
        item["orientation_opportunities"] = {"left": .2, "right": .01}
        output, suppressed = paths.augment_orientations([item], enabled=True, diversity_threshold=.15)
        self.assertEqual(len(output), 2)
        self.assertEqual(output[1]["orientation_augmentation"]["kind"], "left")
        self.assertEqual(suppressed[0]["orientation"], "right")

    def test_orientation_augmentation_is_regated_and_reextracts_descriptor(self):
        item = candidate(0, 0, 1)
        item["orientation_opportunities"] = {"left": 1.0, "right": 0.0}
        gated, extracted = [], []
        def gate(value):
            gated.append(value["pose"]["rotation"]["yaw"])
            return paths.GateResult(True, "accepted", {"fake_clearance": True})
        class Extractor:
            def extract(self, value):
                extracted.append(value["pose"]["rotation"]["yaw"])
                return {"depth_median_m": {"value": 9.0, "provenance": "reextracted"}}
        output, _ = paths.augment_orientations([item], enabled=True, diversity_threshold=.15,
                                               gate=gate, extractor=Extractor())
        self.assertEqual(len(output), 2)
        self.assertEqual(gated, [-35.0])
        self.assertEqual(extracted, [-35.0])
        self.assertEqual(output[1]["descriptor"]["values"]["depth_median_m"], 9.0)

    def test_orientation_regating_uses_explicit_predecessor_not_probe_history(self):
        item = candidate(1, 1, 1)
        item["orientation_opportunities"] = {"left": 1.0, "right": 0.0}
        item["segment_predecessor_pose"] = candidate(0, 0, 0)["pose"]
        evidence = capture.RecordedPathRuntimeEvidence(object())
        segments = []

        def clear_trace(_game, start, end):
            segments.append((np.asarray(start).copy(), np.asarray(end).copy()))
            return {"ReturnValue": False}

        route_end = candidate(9, 9, 9)
        route_end["segment_predecessor_pose"] = candidate(8, 8, 8)["pose"]
        class Extractor:
            def extract(self, _value):
                return {"depth_median_m": {"value": 9.0, "provenance": "fake"}}
        def gate(value):
            accepted, details = evidence.check("segment_wall_intersection", value, {})
            return paths.GateResult(accepted, "accepted" if accepted else "collision", details)

        with mock.patch.object(capture, "_line_trace", side_effect=clear_trace):
            evidence.check("segment_wall_intersection", route_end, {})
            output, _ = paths.augment_orientations(
                [item], enabled=True, diversity_threshold=.15, gate=gate, extractor=Extractor())
        self.assertEqual(len(output), 2)
        np.testing.assert_allclose(segments[-1][0], [0, 0, 100])
        np.testing.assert_allclose(segments[-1][1], [100, 0, 100])

    def test_orientation_augmentations_compete_before_target_cap(self):
        class Extractor:
            def extract(self, item):
                augmented = "orientation_augmentation" in item
                depth = 9.0 if augmented else 2.0
                return {"depth_median_m": {"value": depth, "provenance": "fake"},
                        "enclosure_score": {"value": .8, "provenance": "fake"},
                        "fine_texture_score": {"value": .2, "provenance": "fake"},
                        "predicted_saturation_risk": {"value": .1, "provenance": "fake"},
                        "_orientation_opportunities": {"left": 1.0 if not augmented else 0.0,
                                                       "right": 0.0}}
        config = {"location_units_per_meter": 100,
                  "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25,
                                           "scene_change_enabled": False},
                  "selection": {"target_per_environment": 2,
                                "minimum_path_distance_m": 1.0, "seed": 0},
                  "orientation_augmentation": {"enabled": True, "diversity_threshold": .15},
                  "splits": {"routes": {"sewer-pilot-route": "validation"}}}
        with tempfile.TemporaryDirectory() as name:
            result = paths.prepare_environment("sewer", MAP, [FIXTURE], config, Path(name),
                                               extractor=Extractor())
            record = json.loads((Path(name) / "sewer/pose_selection.json").read_text())
        self.assertTrue(any("orientation_augmentation" in item for item in result["selected"]))
        self.assertFalse(any(item["reason"] == "exact_target_cap"
                             for item in record["orientation_suppressed"]))

    def test_split_guard_rejects_keyframe_leakage(self):
        item = candidate(0, 0, 1)
        item["split"] = "train"
        with self.assertRaisesRegex(ValueError, "split leakage"):
            paths.validate_route_splits({"r": "validation"}, [item])

    def test_overlap_report_tracks_source_cell_and_approximate_orientation(self):
        left = candidate(0, 0, 1, route="train-route")
        right = candidate(1, .1, 1, route="validation-route")
        left.update(split="train", source_path="/same/path.json", completion_key="left")
        right.update(split="validation", source_path="/same/path.json", completion_key="right")
        right["pose"]["rotation"]["yaw"] = 4
        right["pose_sha256"] = paths.pose_hash(right["pose"])
        report = paths.split_overlap_report([left, right])
        self.assertEqual(report["state"], "failed")
        dimensions = report["overlaps"][0]["dimensions"]
        self.assertIn("source_path", dimensions)
        self.assertIn("spatial_cell", dimensions)
        self.assertIn("approximate_orientation", dimensions)
        self.assertEqual(report["dimension_counts"]["approximate_orientation"], 1)

    def test_coverage_outputs_write_trajectory_and_real_contact_sheet(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            preview = root / "preview.png"
            cv2.imwrite(str(preview), np.full((40, 60, 3), (10, 80, 180), dtype=np.uint8))
            first, second = candidate(0, 0, 1), candidate(1, 2, 3)
            first["split"], second["split"] = "train", "train"
            first["preview_path"] = str(preview)
            first["preview_pose_sha256"] = first["pose_sha256"]
            outputs = paths.write_coverage_outputs(root, [first, second], [first, second])
            self.assertTrue(Path(outputs["trajectory_visualization"]).read_text().startswith("<svg"))
            sheet = cv2.imread(outputs["image_contact_sheet"])
            self.assertIsNotNone(sheet)
            report = json.loads(Path(outputs["contact_sheet_report"]).read_text())
            self.assertEqual(report["available_count"], 1)
            self.assertEqual(report["unavailable_count"], 1)

    def test_contact_sheet_excludes_nonmatching_pose_preview(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            preview = root / "source.png"
            cv2.imwrite(str(preview), np.full((20, 30, 3), 180, dtype=np.uint8))
            selected = candidate(0, 0, 1)
            selected["preview_path"] = str(preview)
            selected["preview_pose_sha256"] = "0" * 64
            outputs = paths.write_coverage_outputs(root, [selected], [selected])
            report = json.loads(Path(outputs["contact_sheet_report"]).read_text())
        self.assertEqual(report["available_count"], 0)
        self.assertIn("does not match selected pose_sha256", report["unavailable"][0]["reason"])

    def test_prepare_writes_ledgers_selection_and_coverage(self):
        config = {"location_units_per_meter": 100,
                  "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25,
                                           "scene_change_enabled": True},
                  "selection": {"method": "stratified_farthest_point", "target_per_environment": 3,
                                "minimum_path_distance_m": 1.0, "seed": 0},
                  "orientation_augmentation": {"enabled": False},
                  "splits": {"routes": {"sewer-pilot-route": "validation"}}}
        with tempfile.TemporaryDirectory() as name:
            result = paths.prepare_environment("sewer", MAP, [FIXTURE], config, Path(name))
            self.assertTrue((Path(name) / "sewer/candidate_ledger.json").is_file())
            self.assertTrue((Path(name) / "sewer/pose_selection.json").is_file())
            self.assertTrue(Path(result["outputs"]["coverage_report"]).is_file())
            self.assertTrue(all(item["split"] == "validation" for item in result["selected"]))
            self.assertTrue(result["replacement_candidates"])
            self.assertTrue(all(item["split"] == "validation"
                                for item in result["replacement_candidates"]))
            self.assertTrue(all(set(item) == {"completion_key", "pose_sha256", "route_id", "split"}
                                for item in result["selection_identity"]))
            selection = json.loads((Path(name) / "sewer/pose_selection.json").read_text())
            self.assertEqual(selection["routes"][0]["source_provenance"]["observations"][0]
                             ["scene_id"], "sewer-scene-000112")

    def test_prepare_fixed_path_order_ignores_descriptor_ranking(self):
        config = {"location_units_per_meter": 100,
                  "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25,
                                           "heading_enabled": False,
                                           "scene_change_enabled": False,
                                           "descriptor_scene_change_enabled": False},
                  "selection": {"method": "fixed_path_order", "target_per_environment": 3},
                  "orientation_augmentation": {"enabled": False},
                  "splits": {"default": "train", "routes": {}}}
        with tempfile.TemporaryDirectory() as name:
            result = paths.prepare_environment("sewer", MAP, [FIXTURE], config, Path(name))
        self.assertEqual([item["path_distance_m"] for item in result["selected"]], [0.0, 1.5, 3.0])
        self.assertTrue(all(item["selection"]["algorithm"] == "fixed_path_order.v1"
                            for item in result["selected"]))

    def test_zero_eligible_failure_persists_gate_and_selector_diagnostics(self):
        config = {"location_units_per_meter": 100,
                  "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25,
                                           "scene_change_enabled": False},
                  "selection": {"target_per_environment": 3,
                                "minimum_path_distance_m": 1.5, "seed": 0},
                  "orientation_augmentation": {"enabled": False},
                  "splits": {"routes": {"sewer-pilot-route": "validation"}}}
        def reject_floor(item):
            return paths.GateResult(False, "floor_support_query_unavailable",
                                    {"error": "floor support unavailable"})
        with tempfile.TemporaryDirectory() as name:
            with self.assertRaisesRegex(RuntimeError, "diagnostics:"):
                paths.prepare_environment("sewer", MAP, [FIXTURE], config, Path(name),
                                          extra_gates=[("floor_support", reject_floor)])
            ledger_path = Path(name) / "sewer/candidate_ledger.json"
            selection_path = Path(name) / "sewer/pose_selection.json"
            self.assertTrue(ledger_path.is_file())
            self.assertTrue(selection_path.is_file())
            ledger = json.loads(ledger_path.read_text())
            self.assertEqual(ledger["accepted"], [])
            self.assertTrue(ledger["rejected"])
            self.assertEqual(ledger["rejection_summary"], {
                f"floor_support:floor_support_query_unavailable": len(ledger["rejected"])})
            self.assertTrue(all(item["gate"] == "floor_support" and
                                item["reason"] == "floor_support_query_unavailable" and
                                item["evidence"]["error"] == "floor support unavailable" and
                                item["gate_evidence"]["static_validity"] == {} and
                                item["gate_evidence"]["floor_support"]["error"] ==
                                "floor support unavailable"
                                for item in ledger["rejected"]))
            selection = json.loads(selection_path.read_text())
            self.assertEqual(selection["selected"], [])

    def test_descriptor_pass_densifies_and_triggers_unannotated_scene_change(self):
        class Extractor:
            def extract(self, item):
                depth = 1.0 if item["source_index"] < 2 else 8.0
                def measured(value): return {"value": value, "provenance": "fake_geometry"}
                return {field: measured(value) for field, value in {
                    "depth_median_m": depth, "enclosure_score": depth / 10,
                    "fine_texture_score": depth / 10, "predicted_saturation_risk": depth / 10,
                    "material_categories": ["near" if depth < 2 else "far"]}.items()}
        config = {"location_units_per_meter": 100,
                  "candidate_triggers": {"distance_m": 100, "heading_degrees": 180,
                                           "scene_change_enabled": True,
                                           "descriptor_scene_change_enabled": True},
                  "selection": {"target_per_environment": 2, "minimum_path_distance_m": 0,
                                "seed": 0},
                  "orientation_augmentation": {"enabled": False},
                  "splits": {"routes": {"sewer-pilot-route": "validation"}}}
        with tempfile.TemporaryDirectory() as name:
            paths.prepare_environment("sewer", MAP, [FIXTURE], config, Path(name),
                                      extractor=Extractor())
            record = json.loads((Path(name) / "sewer/pose_selection.json").read_text())
        considered = record["selected"] + record["rejected"]
        self.assertTrue(any("descriptor_scene_change" in item["triggers"] for item in considered))

    def test_runtime_required_descriptor_contract_fails_closed(self):
        class Extractor:
            def extract(self, item): return {"depth_median_m": {"value": 1.0}}
        config = {"location_units_per_meter": 100,
                  "candidate_triggers": {"distance_m": 1.5, "heading_degrees": 25,
                                           "scene_change_enabled": False},
                  "selection": {"target_per_environment": 1},
                  "orientation_augmentation": {"enabled": False},
                  "runtime_evidence_required": True,
                  "splits": {"routes": {"sewer-pilot-route": "validation"}}}
        gates = [("fake_runtime", lambda item: paths.GateResult(True, "accepted"))]
        with tempfile.TemporaryDirectory() as name, self.assertRaisesRegex(
                RuntimeError, "required runtime descriptor evidence unavailable"):
            paths.prepare_environment("sewer", MAP, [FIXTURE], config, Path(name),
                                      extractor=Extractor(), extra_gates=gates)

    def test_stage_timings_do_not_fabricate_unmeasured_stages(self):
        ticks = iter((1.0, 2.5))
        timing = paths.StageTimings(lambda: next(ticks))
        with timing.measure("warmup"):
            pass
        self.assertEqual(timing.json(), {"warmup": 1.5})

    def test_persistent_runner_reuses_runtime_retries_and_flushes(self):
        class Runtime:
            def __init__(self): self.closed = False
            def close(self): self.closed = True
        runtimes, calls, flushed = [], [], []
        failures = {"b": 1}
        def factory():
            runtime = Runtime(); runtimes.append(runtime); return runtime
        def capture(runtime, item):
            calls.append(item["pose_sha256"])
            if failures.get(item["pose_sha256"], 0):
                failures[item["pose_sha256"]] -= 1
                raise RuntimeError("transient")
        records = [{"pose_sha256": value} for value in ("a", "b", "c")]
        runner = paths.PersistentBatchRunner(runtime_factory=factory, capture_scene=capture,
                                              flush_manifest=lambda item: flushed.append(item["pose_sha256"]),
                                              is_complete=lambda item: False, max_scene_retries=1)
        self.assertEqual(runner.run(iter(records))["completed"], 3)
        self.assertEqual(len(runtimes), 1)
        self.assertEqual(calls, ["a", "b", "b", "c"])
        self.assertEqual(flushed, ["a", "b", "c"])
        self.assertTrue(runtimes[0].closed)

    def test_unhealthy_runtime_recovery_skips_completed_on_resume(self):
        class Runtime:
            def __init__(self, number): self.number, self.healthy = number, number > 0
            def close(self): pass
        runtimes, complete = [], {"a"}
        def factory():
            runtime = Runtime(len(runtimes)); runtimes.append(runtime); return runtime
        def capture(runtime, item):
            if not runtime.healthy:
                runtime.healthy = False
                raise RuntimeError("runtime lost")
            complete.add(item["pose_sha256"])
        runner = paths.PersistentBatchRunner(runtime_factory=factory, capture_scene=capture,
                                              flush_manifest=lambda item: None,
                                              is_complete=lambda item: item["pose_sha256"] in complete,
                                              is_healthy=lambda runtime: runtime.healthy,
                                              max_scene_retries=1)
        result = runner.run({"pose_sha256": x} for x in ("a", "b"))
        self.assertEqual(result["completed"], 1)
        self.assertEqual(len(runtimes), 2)
        self.assertEqual(complete, {"a", "b"})

    def test_callback_failure_after_finalization_does_not_retry_on_resume(self):
        complete, captures = set(), []
        class Runtime:
            def close(self): pass
        def capture(runtime, item):
            captures.append(item["pose_sha256"])
        def flush(item):
            complete.add(item["pose_sha256"])
        record = {"pose_sha256": "a"}
        runner = paths.PersistentBatchRunner(
            runtime_factory=Runtime, capture_scene=capture, flush_manifest=flush,
            is_complete=lambda item: item["pose_sha256"] in complete,
            progress=lambda event: (_ for _ in ()).throw(RuntimeError("callback failed")))
        with self.assertRaisesRegex(RuntimeError, "callback failed"):
            runner.run([record])
        self.assertEqual(captures, ["a"])
        resumed = paths.PersistentBatchRunner(
            runtime_factory=Runtime, capture_scene=capture, flush_manifest=flush,
            is_complete=lambda item: item["pose_sha256"] in complete)
        self.assertEqual(resumed.run([record])["completed"], 0)
        self.assertEqual(captures, ["a"])


if __name__ == "__main__":
    unittest.main()
