import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
FLASHLIGHT = ROOT / "examples" / "flashlight"
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(FLASHLIGHT))

import camera_calibration
import clid_collection
import render_recorded_path
import sewer_beacon_workflow as workflow


def load_editor_module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "editor" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def config():
    with (FLASHLIGHT / "sewer_beacon_workflow.json").open(encoding="utf-8") as stream:
        return json.load(stream)


def write_path(path, count):
    samples = [{
        "index": index, "time_seconds": index / 10.0,
        "camera": {
            "camera_location": {"X": 0.0, "Y": 0.0, "Z": 0.0},
            "camera_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
        },
    } for index in range(count)]
    path.write_text(json.dumps({
        "schema_version": "1.0.0", "type": "spear.teleop_camera_path",
        "map_path": "/Game/ASewerage/Maps/Sewerage", "samples": samples,
    }), encoding="utf-8")
    return path


def valid_selection_reports(source=None, manifest_sha="a" * 64):
    source = config() if source is None else source
    reports = []
    for distance in source["calibration"]["distances_cm"]:
        for inner in source["beacon"]["inner_half_angle_sweep_degrees"]:
            width = 0.8 * (30.0 - inner) + (distance - 400.0) * 0.0002
            expected_sector_counts = workflow.expected_observable_sector_counts(
                width=1920, height=1280, hfov_degrees=63.0,
                inner_angle=inner)
            expected_sector_ids = np.flatnonzero(expected_sector_counts > 0).tolist()
            reports.append({
                "contract_version": workflow.PLANAR_METRICS_CONTRACT,
                "measurement_domain": workflow.PLANAR_MEASUREMENT_DOMAIN,
                "width": 1920, "height": 1280, "hfov_degrees": 63.0,
                "off_sha256": "b" * 64, "on_sha256": "c" * 64,
                "off_saturation_count": 0, "on_saturation_count": 0,
                "centroid": {"x_pixels": 959.5, "y_pixels": 639.5},
                "azimuthal_normalized_variance": 0.001,
                "local_transition": {
                    "contract_version": workflow.LOCAL_TRANSITION_CONTRACT,
                    "valid_bin_fraction": 1.0,
                    "expected_observable_sector_ids": expected_sector_ids,
                    "expected_sector_sample_counts": expected_sector_counts.tolist(),
                    "sector_sample_counts": expected_sector_counts.tolist(),
                    "minimum_radial_bin_valid_sample_fraction": 1.0,
                    "minimum_radial_bin_valid_sample_count": 10000,
                    "minimum_observable_sector_valid_sample_fraction": 1.0,
                    "minimum_observable_sector_valid_sample_count": int(
                        expected_sector_counts[expected_sector_counts > 0].min()),
                    "monotonic": True, "maximum_monotonic_upstep": 0.0,
                    "width_10_90_degrees": width,
                },
                "pair_evidence": {
                    "pair_id": f"d{int(distance)}_inner{int(inner)}",
                    "manifest_sha256": manifest_sha,
                    "calibration_profile": source["calibration"]["profile"],
                    "calibrated_reference_intensity": source["calibration"]["reference_intensity"],
                    "distance_cm": distance, "inner_half_angle_degrees": inner,
                    "outer_half_angle_degrees": 30.0,
                    "attenuation_radius_cm": source["calibration"]["attenuation_radius_cm"],
                },
            })
    return reports


def target_quality_evidence(distance=300.0, camera_pose=None):
    camera_pose = camera_pose or {
        "camera_location": {"X": 0.0, "Y": 0.0, "Z": 0.0},
        "camera_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
    }
    location = camera_pose["camera_location"]
    rotation = camera_pose["camera_rotation"]
    pitch = math.radians(rotation["Pitch"])
    yaw = math.radians(rotation["Yaw"])
    start = np.array([location[axis] for axis in ("X", "Y", "Z")], dtype=float)
    forward = np.array([
        math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw),
        math.sin(pitch)])
    reference_up = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(forward, reference_up))) > 0.99:
        reference_up = np.array([0.0, 1.0, 0.0])
    right = np.cross(reference_up, forward)
    right /= np.linalg.norm(right)
    up = np.cross(forward, right)
    center = start + forward * distance
    radius = distance * math.tan(math.radians(30.0))
    endpoints = [center]
    endpoints.extend(
        center + radius * (
            math.cos(2.0 * math.pi * index / 36) * right
            + math.sin(2.0 * math.pi * index / 36) * up)
        for index in range(36))
    traces = [{
        "trace_index": index,
        "role": "center" if index == 0 else "perimeter",
        "sector_index": None if index == 0 else index - 1,
        "start": dict(zip(("X", "Y", "Z"), start.tolist())),
        "end": dict(zip(("X", "Y", "Z"), endpoint.tolist())),
        "clear": True,
        "hit_result": None,
    } for index, endpoint in enumerate(endpoints)]
    return {
        "surface_uniformity_evidence": {"verified": True},
        "footprint_visibility_evidence": {
            "contract_version": workflow.FOOTPRINT_VISIBILITY_CONTRACT,
            "verified": True, "trace_count": 37, "clear_trace_count": 37,
            "center_and_perimeter_sectors": 36,
            "outer_half_angle_degrees": 30.0, "distance_cm": distance,
            "traces": traces},
    }


class SewerBeaconWorkflowTests(unittest.TestCase):

    def test_local_transition_uses_local_plateau_not_global_peak(self):
        radius = np.arange(0.0, 30.1, 0.1)
        profile = np.full(radius.shape, 8.0)
        profile[(radius >= 25.0) & (radius < 26.0)] = 1.0
        transition = radius >= 26.0
        profile[transition] = np.maximum((30.0 - radius[transition]) / 4.0, 0.0)
        result = workflow.analyze_local_transition(
            radius, profile, np.ones(radius.shape, dtype=int), inner_angle=26.0)
        self.assertTrue(result["monotonic"])
        self.assertAlmostEqual(result["width_10_90_degrees"], 3.2, places=6)
        self.assertGreater(result["normalized_crossings_degrees"]["90"], 26.0)

    def test_local_transition_brackets_inner29_crossing_with_adjacent_sample(self):
        radius = np.arange(28.05, 30.0, 0.1)
        profile = np.ones(radius.shape)
        profile[9:] = [0.994330, 0.898142, 0.75, 0.60, 0.45, 0.30,
                       0.18, 0.09, 0.04, 0.01, 0.0]
        result = workflow.analyze_local_transition(
            radius, profile, np.ones(radius.shape, dtype=int), inner_angle=29.0)
        self.assertEqual(result["contract_version"], "spear.local_cone_transition.v2")
        self.assertAlmostEqual(
            result["normalized_crossings_degrees"]["90"], 29.048068, places=6)
        self.assertIsNotNone(result["width_10_90_degrees"])
        self.assertTrue(result["monotonic"])
        self.assertEqual(result["valid_bin_count"], 10)

    def test_selection_chooses_widest_valid_local_transition(self):
        result = workflow.select_calibration_profile(valid_selection_reports(), config())
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["contract_version"], "spear.sewer_planar_matrix.v3")
        self.assertEqual(result["selected_inner_half_angle_degrees"], 26.0)
        self.assertEqual(result["outer_half_angle_degrees"], 30.0)

    def test_selection_rejects_unsupported_metric_contract_and_domain(self):
        for field, invalid in (
                ("contract_version", "spear.planar_beacon_metrics.v1"),
                ("measurement_domain", "unquantized_float_delta")):
            reports = valid_selection_reports()
            reports[0][field] = invalid
            with self.subTest(field=field), self.assertRaisesRegex(
                    workflow.WorkflowValidationError,
                    "calibration sweep integrity rejected"):
                workflow.select_calibration_profile(reports, config())

    def test_selection_rejects_non_finite_selector_numbers_sweep_wide(self):
        mutations = (
            ("azimuthal variance NaN",
             lambda report: report.__setitem__("azimuthal_normalized_variance", float("nan"))),
            ("monotonic upstep infinity",
             lambda report: report["local_transition"].__setitem__(
                 "maximum_monotonic_upstep", float("inf"))),
            ("local width NaN",
             lambda report: report["local_transition"].__setitem__(
                 "width_10_90_degrees", float("nan"))),
            ("attenuation infinity",
             lambda report: report["pair_evidence"].__setitem__(
                 "attenuation_radius_cm", float("inf"))),
            ("centroid NaN",
             lambda report: report["centroid"].__setitem__("x_pixels", float("nan"))),
        )
        for label, mutate in mutations:
            reports = valid_selection_reports()
            mutate(reports[0])
            with self.subTest(label=label), self.assertRaisesRegex(
                    workflow.WorkflowValidationError, "non-finite or out of range"):
                workflow.select_calibration_profile(reports, config())

    def test_selection_rejects_malformed_artifact_hashes(self):
        for invalid in (None, "0" * 63, "G" * 64, "A" * 64):
            reports = valid_selection_reports()
            reports[0]["off_sha256"] = invalid
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                    workflow.WorkflowValidationError, "off_sha256"):
                workflow.select_calibration_profile(reports, config())

    def test_selection_joins_report_hashes_to_manifest_bound_raw(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            reports = valid_selection_reports()
            pairs = {}
            for report in reports:
                pair_id = report["pair_evidence"]["pair_id"]
                captures = {}
                for state, payload in (("off", b"off"), ("on", b"on")):
                    capture_root = root / f"{pair_id}_{state}"
                    raw = capture_root / "frames" / "raw_bayer" / "frame.raw"
                    raw.parent.mkdir(parents=True)
                    raw.write_bytes(payload + pair_id.encode("ascii"))
                    report[f"{state}_sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
                    captures[state] = {
                        "output_dir": str(capture_root),
                        "raw_relative_path": "frames/raw_bayer/frame.raw"}
                pairs[pair_id] = {"captures": captures}
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({
                "contract_version": "spear.sewer_planar_pair_manifest.v1",
                "pairs": pairs}), encoding="utf-8")
            manifest_sha = hashlib.sha256(manifest.read_bytes()).hexdigest()
            for report in reports:
                report["pair_evidence"]["manifest_sha256"] = manifest_sha
            result = workflow.select_calibration_profile(
                reports, config(), manifest_path=manifest)
            self.assertEqual(result["selected_inner_half_angle_degrees"], 26.0)
            reports[0]["off_sha256"] = "0" * 64
            with self.assertRaisesRegex(
                    workflow.WorkflowValidationError, "manifest-bound RAW artifact"):
                workflow.select_calibration_profile(
                    reports, config(), manifest_path=manifest)

    def test_selection_quarantines_only_saturated_candidate(self):
        reports = valid_selection_reports()
        report = next(report for report in reports
                      if report["pair_evidence"]["pair_id"] == "d300_inner26")
        report["on_saturation_count"] = 10000
        result = workflow.select_calibration_profile(reports, config())
        self.assertEqual(result["selected_inner_half_angle_degrees"], 27.0)
        self.assertFalse(result["per_inner_angle"]["26"]["eligible"])
        self.assertIn("saturation", result["per_inner_angle"]["26"]["failures"][0])
        self.assertTrue(all(
            row["candidate_eligible"] is False for row in result["per_pair"]
            if row["inner_half_angle_degrees"] == 26.0))

    def test_selection_rejects_when_all_candidates_are_invalid(self):
        reports = valid_selection_reports()
        for report in reports:
            if report["pair_evidence"]["distance_cm"] == 300.0:
                report["local_transition"]["width_10_90_degrees"] = None
        with self.assertRaisesRegex(
                workflow.WorkflowValidationError, "no eligible candidate"):
            workflow.select_calibration_profile(reports, config())

    def test_selection_rejects_inadequately_sampled_observable_sector(self):
        reports = valid_selection_reports()
        report = next(report for report in reports
                      if report["pair_evidence"]["pair_id"] == "d300_inner26")
        local = report["local_transition"]
        sector = min(local["expected_observable_sector_ids"],
                     key=lambda item: local["expected_sector_sample_counts"][item])
        expected = local["expected_sector_sample_counts"][sector]
        local["sector_sample_counts"][sector] = int(expected * 0.89)
        local["minimum_observable_sector_valid_sample_fraction"] = int(expected * 0.89) / expected
        local["minimum_observable_sector_valid_sample_count"] = int(expected * 0.89)
        result = workflow.select_calibration_profile(reports, config())
        self.assertEqual(result["selected_inner_half_angle_degrees"], 27.0)
        self.assertFalse(result["per_inner_angle"]["26"]["eligible"])

    def test_projection_derives_cropped_observable_sector_set(self):
        counts_29 = workflow.expected_observable_sector_counts(
            width=1920, height=1280, hfov_degrees=63.0, inner_angle=29.0)
        counts_28 = workflow.expected_observable_sector_counts(
            width=1920, height=1280, hfov_degrees=63.0, inner_angle=28.0)
        self.assertEqual(int((counts_29 > 0).sum()), 20)
        self.assertEqual(int((counts_28 > 0).sum()), 24)
        self.assertGreater(int(counts_29[counts_29 > 0].min()), 3000)

    def test_selection_rejects_fabricated_observable_sector_geometry(self):
        reports = valid_selection_reports()
        reports[0]["local_transition"]["expected_observable_sector_ids"] = list(range(36))
        with self.assertRaisesRegex(workflow.WorkflowValidationError, "geometry mismatched"):
            workflow.select_calibration_profile(reports, config())

    def test_selection_rejects_sparse_radial_bin_after_zero_on_masking(self):
        reports = valid_selection_reports()
        report = next(report for report in reports
                      if report["pair_evidence"]["pair_id"] == "d300_inner26")
        report["local_transition"]["minimum_radial_bin_valid_sample_count"] = 999
        result = workflow.select_calibration_profile(reports, config())
        self.assertEqual(result["selected_inner_half_angle_degrees"], 27.0)

    def test_selection_rejects_nonmonotonic_profile(self):
        reports = valid_selection_reports()
        report = next(report for report in reports
                      if report["pair_evidence"]["pair_id"] == "d300_inner26")
        report["local_transition"]["monotonic"] = False
        report["local_transition"]["maximum_monotonic_upstep"] = 0.2
        result = workflow.select_calibration_profile(reports, config())
        self.assertEqual(result["selected_inner_half_angle_degrees"], 27.0)

    def test_selection_rejects_attenuation_contamination(self):
        reports = valid_selection_reports()
        report = next(report for report in reports
                      if report["pair_evidence"]["pair_id"] == "d300_inner26")
        report["pair_evidence"]["attenuation_radius_cm"] = 825.0
        result = workflow.select_calibration_profile(reports, config())
        self.assertEqual(result["selected_inner_half_angle_degrees"], 27.0)

    def test_selection_rejects_incompatible_seed_manifest(self):
        reports = valid_selection_reports()
        reports[0]["pair_evidence"]["manifest_sha256"] = "b" * 64
        with self.assertRaisesRegex(workflow.WorkflowValidationError, "seed provenance"):
            workflow.select_calibration_profile(reports, config())

    def test_preset_resolves_exact_mono_geometry_and_truthful_fov(self):
        model = workflow.validate_config(config())["camera"]["resolved_model"]
        self.assertEqual((model["width"], model["height"]), (1920, 1280))
        self.assertEqual(model["effective_hfov_degrees"], 63.0)
        self.assertAlmostEqual(model["effective_vfov_degrees"], 44.4433546936895)
        self.assertNotEqual(model["effective_vfov_degrees"], 46.0)
        self.assertEqual(model["requested_aspect_ratio"], 1.5)
        self.assertEqual(model["effective_aspect_ratio"], 1.5)
        self.assertIsNone(model["requested_vfov_degrees"])
        self.assertEqual(model["conversion_method"], "square-pixel-preserve-horizontal-fov-derive-vertical")

    def test_config_validation_does_not_mutate_source(self):
        source = config()
        before = copy.deepcopy(source)
        workflow.validate_config(source)
        self.assertEqual(source, before)

    def test_approved_production_selection_preserves_calibration_sweep(self):
        resolved = workflow.validate_config(config())
        self.assertEqual(resolved["beacon"]["selected_inner_half_angle_degrees"], 26.0)
        self.assertEqual(
            resolved["beacon"]["inner_half_angle_sweep_degrees"],
            [29.0, 28.0, 27.0, 26.0])
        self.assertEqual(resolved["beacon"]["outer_half_angle_degrees"], 30.0)

    def test_unapproved_production_inner_angle_fails_closed(self):
        source = config()
        source["beacon"]["selected_inner_half_angle_degrees"] = 29.0
        with self.assertRaisesRegex(workflow.WorkflowValidationError, "approved 26"):
            workflow.validate_config(source)

    def test_approved_v3_result_values_are_exact(self):
        source = config()
        approved = source["beacon"]["approved_selection"]
        self.assertEqual(approved["contract_version"], "spear.sewer_planar_matrix.v3")
        self.assertEqual(approved["mean_local_transition_width_10_90_degrees"],
                         2.561945533956589)
        self.assertEqual(approved["distance_width_spread_degrees"],
                         0.0064294508902946745)
        approved["distance_width_spread_degrees"] += 1e-12
        with self.assertRaisesRegex(workflow.WorkflowValidationError,
                                    "distance_width_spread_degrees"):
            workflow.validate_config(source)

    def test_outer_angle_widening_fails_closed(self):
        source = config()
        source["beacon"]["outer_half_angle_degrees"] = 60.0
        with self.assertRaisesRegex(workflow.WorkflowValidationError, "exactly 30"):
            workflow.validate_config(source)

    def test_commands_resolve_k1_and_optional_k0_without_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = write_path(Path(temporary) / "immutable.json", 595)
            commands = workflow.build_capture_commands(config(), path, temporary, True)
            path_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(set(commands), {"k1_production", "k0_diagnostic"})
        production = commands["k1_production"]
        for value in ("1920", "1280", "63.0", "30.0", "595", "bayer_rggb16le"):
            self.assertIn(value, production)
        self.assertEqual(production[production.index("--source-k") + 1], "1.0")
        self.assertEqual(production[production.index("--inner-cone-angle") + 1], "26.0")
        self.assertEqual(production[production.index("--outer-cone-angle") + 1], "30.0")
        diagnostic = commands["k0_diagnostic"]
        self.assertEqual(diagnostic[diagnostic.index("--source-k") + 1], "0.0")
        self.assertIn("--square-pixel-preserve-hfov", production)
        self.assertEqual(
            production[production.index("--input-digest") + 1],
            path_digest)
        for command in commands.values():
            parsed = render_recorded_path.parse_args(command[4:])
            self.assertEqual((parsed.width, parsed.height), (1920, 1280))

    def test_calibration_matrix_pairs_all_distances_and_inner_angles(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = write_path(Path(temporary) / "calibration_pose.json", 1)
            commands = workflow.build_calibration_commands(
                config(), path, temporary)
            self.assertEqual(len(commands), 3 * 4 * 2)
            for name, command in commands.items():
                self.assertEqual(command[command.index("--outer-cone-angle") + 1], "30.0")
                self.assertIn(command[command.index("--inner-cone-angle") + 1], {"29.0", "28.0", "27.0", "26.0"})
                self.assertIn(command[command.index("--source-k") + 1], {"0.0", "1.0"})
                self.assertIn("--disable-scene-lights", command)
                self.assertEqual(command[command.index("--indirect-lighting-intensity") + 1], "0.0")
                self.assertIn("--planar-calibration-target", command)
                self.assertEqual(command[command.index("--attenuation-radius") + 1], "2000.0")
                self.assertEqual(command[command.index("--flashlight-profile") + 1],
                                 "clid_planar_calibration_60_full")
                self.assertEqual(command[command.index("--calibrated-reference-intensity") + 1], "250.0")
            manifest = json.loads((Path(temporary) / "calibration_pair_manifest.json").read_text())
            self.assertEqual(len(manifest["pairs"]), 12)
            self.assertEqual(manifest["path"]["sample_count"], 1)
            for command in commands.values():
                parsed = render_recorded_path.parse_args(command[4:])
                self.assertEqual(parsed.attenuation_radius, 2000.0)

    def test_calibration_attenuation_covers_700cm_outer_footprint(self):
        resolved = workflow.validate_config(config())
        required = 500.0 / np.cos(np.radians(30.0))
        self.assertGreaterEqual(resolved["calibration"]["attenuation_radius_cm"], required)
        invalid = config()
        invalid["calibration"]["attenuation_radius_cm"] = 1000.0
        with self.assertRaisesRegex(workflow.WorkflowValidationError, "effectively flat"):
            workflow.validate_config(invalid)

    def test_planar_metrics_are_quantized_bayer_domain_clipping_masked_and_hashed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            off = np.full((6, 8), 100, dtype="<u2")
            on = off.copy()
            on[:, 2:6] += 1000
            on[0, 0] = 50
            off[0, 1] = 0
            on[0, 2] = 65535
            off_path, on_path = root / "off.raw", root / "on.raw"
            off.tofile(off_path)
            on.tofile(on_path)
            with mock.patch.object(workflow, "validate_calibration_pair", return_value={
                    "pair_id": "p", "width": 8, "height": 6,
                    "fixed_global_gain": 4096.0,
                    "inner_half_angle_degrees": 29.0}):
                report = workflow.measure_planar_pair(
                    off_path, on_path, bins=18, width=8, height=6,
                    manifest_path=root / "manifest.json", pair_id="p")
        self.assertEqual(report["delta_dtype"], "float32")
        self.assertIn("quantized_synthetic_rggb16le", report["measurement_domain"])
        self.assertGreater(report["masked_clipped_sample_count"], 0)
        self.assertEqual(report["negative_delta_count"], 1)
        self.assertEqual(len(report["off_sha256"]), 64)
        self.assertEqual(set(report["bayer_channel_radial_profiles"]), {"R", "G_on_R_row", "G_on_B_row", "B"})
        self.assertIn("transition_width_10_90_degrees", report)
        json.dumps(report, allow_nan=False)

    def test_planar_metrics_accept_realistic_dark_off_with_positive_on(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            off = np.zeros((6, 8), dtype="<u2")
            on = np.full((6, 8), 800, dtype="<u2")
            off_path, on_path = root / "off.raw", root / "on.raw"
            off.tofile(off_path)
            on.tofile(on_path)
            with mock.patch.object(workflow, "validate_calibration_pair", return_value={
                    "pair_id": "p", "width": 8, "height": 6,
                    "fixed_global_gain": 4096.0,
                    "inner_half_angle_degrees": 29.0}):
                report = workflow.measure_planar_pair(
                    off_path, on_path, bins=18, width=8, height=6,
                    manifest_path=root / "manifest.json", pair_id="p")
        self.assertEqual(report["zero_off_positive_on_sample_count"], 48)
        self.assertEqual(report["masked_clipped_sample_count"], 0)
        self.assertTrue(any(value is not None for value in report["radial_mean_delta"]))

    def test_target_realization_requires_exact_assets_and_runtime_transform(self):
        pair = {
            "distance_cm": 300.0,
            "target_thickness_cm": 1.0, "target_width_cm": 1400.0,
            "target_height_cm": 1000.0,
            "target_mesh": workflow.CALIBRATION_TARGET_MESH,
            "target_material": workflow.CALIBRATION_TARGET_MATERIAL,
        }
        target = {
            **target_quality_evidence(),
            "target_actor_center_location": {"X": 300.5, "Y": 0.0, "Z": 0.0},
            "target_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
            "runtime_realization": {
                "verified": True,
                "mesh": {"state": "verified", "actual": workflow.CALIBRATION_TARGET_MESH},
                "material": {"state": "verified", "actual": workflow.CALIBRATION_TARGET_MATERIAL},
                "actor_world_transform": {
                    "state": "verified",
                    "location": {"state": "verified", "actual": {"X": 300.5, "Y": 0, "Z": 0}},
                    "rotation": {"state": "verified", "actual": {"Pitch": 0, "Yaw": 0, "Roll": 0}}},
                "actor_scale": {"state": "verified", "actual": {"X": .01, "Y": 14, "Z": 10}},
            }}
        canonical_pose = {
            "camera_location": {"X": 0.0, "Y": 0.0, "Z": 0.0},
            "camera_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
        }
        self.assertTrue(workflow._target_realization_matches(
            target, pair, canonical_pose))
        target["runtime_realization"]["material"]["actual"] = "/Game/Wrong"
        self.assertFalse(workflow._target_realization_matches(
            target, pair, canonical_pose))
        target["runtime_realization"]["material"]["actual"] = workflow.CALIBRATION_TARGET_MATERIAL
        target["footprint_visibility_evidence"]["clear_trace_count"] = 36
        self.assertFalse(workflow._target_realization_matches(
            target, pair, canonical_pose))
        target["footprint_visibility_evidence"]["clear_trace_count"] = 37
        target["footprint_visibility_evidence"]["traces"][5]["clear"] = False
        target["footprint_visibility_evidence"]["traces"][5]["hit_result"] = {
            "ImpactPoint": {"X": 100.0, "Y": 0.0, "Z": 0.0}}
        self.assertFalse(workflow._target_realization_matches(
            target, pair, canonical_pose))

    def test_target_realization_rejects_self_consistent_wrong_location_and_rotation(self):
        pair = {
            "distance_cm": 300.0,
            "target_thickness_cm": 1.0, "target_width_cm": 1400.0,
            "target_height_cm": 1000.0,
            "target_mesh": workflow.CALIBRATION_TARGET_MESH,
            "target_material": workflow.CALIBRATION_TARGET_MATERIAL,
        }
        pose = {
            "camera_location": {"X": 10.0, "Y": 20.0, "Z": 30.0},
            "camera_rotation": {"Pitch": 0.0, "Yaw": 90.0, "Roll": 0.0},
        }
        expected = workflow._expected_target_transform(pose, pair)
        target = {
            **target_quality_evidence(camera_pose=pose),
            "target_actor_center_location": copy.deepcopy(expected["location"]),
            "target_rotation": copy.deepcopy(expected["rotation"]),
            "runtime_realization": {
                "verified": True,
                "mesh": {"state": "verified", "actual": workflow.CALIBRATION_TARGET_MESH},
                "material": {"state": "verified", "actual": workflow.CALIBRATION_TARGET_MATERIAL},
                "actor_world_transform": {
                    "state": "verified",
                    "location": {"state": "verified", "actual": copy.deepcopy(expected["location"])},
                    "rotation": {"state": "verified", "actual": copy.deepcopy(expected["rotation"])}},
                "actor_scale": {"state": "verified", "actual": {"X": .01, "Y": 14, "Z": 10}},
            }}
        self.assertTrue(workflow._target_realization_matches(target, pair, pose))
        for field, wrong in (
                ("location", {"X": 9999.0, "Y": -8888.0, "Z": 7777.0}),
                ("rotation", {"Pitch": 12.0, "Yaw": 34.0, "Roll": 56.0})):
            mutated = copy.deepcopy(target)
            metadata_key = "target_actor_center_location" if field == "location" else "target_rotation"
            mutated[metadata_key] = copy.deepcopy(wrong)
            mutated["runtime_realization"]["actor_world_transform"][field]["actual"] = copy.deepcopy(wrong)
            with self.subTest(field=field):
                self.assertFalse(workflow._target_realization_matches(
                    mutated, pair, pose))

    def test_scene_light_isolation_fails_when_any_component_readback_fails(self):
        evidence = {
            "isolation_requested": True, "discovered_components": 2,
            "verified_isolated_components": 2,
            "all_discovered_components_verified_isolated": True,
            "components": [{"verified_isolated": True}, {"verified_isolated": True}],
        }
        self.assertTrue(workflow._scene_light_isolation_verified(evidence))
        evidence["components"][1]["verified_isolated"] = False
        self.assertFalse(workflow._scene_light_isolation_verified(evidence))

    def test_calibration_pair_rejects_sidecar_mismatch_before_metrics(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pair_id = "d300_inner29"
            captures = {}
            for state, source_k in (("off", 0.0), ("on", 1.0)):
                capture_root = root / state
                raw = capture_root / "frames/raw_bayer/frame_0000.bayer16le"
                raw.parent.mkdir(parents=True)
                raw.write_bytes(b"\x01\x00" * 4)
                captures[state] = {
                    "capture_identity": f"{pair_id}_{state}",
                    "output_dir": str(capture_root), "source_k": source_k,
                    "raw_relative_path": "frames/raw_bayer/frame_0000.bayer16le"}
            manifest = {
                "contract_version": "spear.sewer_planar_pair_manifest.v1",
                "path": {"sha256": "a" * 64},
                "calibrated_reference_intensity": 1500.0,
                "pairs": {pair_id: {"captures": captures}}}
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            frame = {"raw_artifact": {"sha256": hashlib.sha256(
                (root / "off/frames/raw_bayer/frame_0000.bayer16le").read_bytes()).hexdigest()}}
            metadata = {"production_raw": {"frame_evidence": [frame]}}
            for state in ("off", "on"):
                sidecar = root / state / "frames/raw_bayer/frame_0000.bayer16le.json"
                sidecar.write_text("{}", encoding="utf-8")
            with mock.patch(
                    "inspect_clid_capture.validate_standalone_capture",
                    return_value=metadata), self.assertRaisesRegex(
                        workflow.WorkflowValidationError, "sidecar differs"):
                workflow.validate_calibration_pair(
                    manifest_path, pair_id,
                    off_path=root / "off/frames/raw_bayer/frame_0000.bayer16le",
                    on_path=root / "on/frames/raw_bayer/frame_0000.bayer16le")

    def test_calibration_pair_passes_real_standalone_validator(self):
        from tests.test_clid_collection import CLIDInspectorTests

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = write_path(root / "pose.json", 1)
            path_document = json.loads(path.read_text())
            path_document["samples"][0]["camera"]["camera_location"]["Z"] = 1.0
            path.write_text(json.dumps(path_document), encoding="utf-8")
            path_digest = hashlib.sha256(path.read_bytes()).hexdigest()
            pair_id = "d300_inner29"
            captures = {}
            for state, source_k in (("off", 0.0), ("on", 1.0)):
                fixture_root = root / f"fixture_{state}"
                fixture_root.mkdir()
                _, capture = CLIDInspectorTests()._standalone_capture(str(fixture_root))
                output = root / state
                capture.rename(output)
                owner_path = output / ".spear-recorded-path-output.json"
                owner = json.loads(owner_path.read_text())
                owner["output_realpath"] = str(output.resolve())
                owner_path.write_text(json.dumps(owner), encoding="utf-8")
                raw_dir = output / "frames/raw_bayer"
                for index in (1, 2):
                    (raw_dir / f"frame_{index:04d}.bayer16le").unlink()
                    (raw_dir / f"frame_{index:04d}.bayer16le.json").unlink()
                metadata_path = output / "metadata.json"
                metadata = json.loads(metadata_path.read_text())
                metadata["path_file"] = str(path.resolve())
                metadata["map_path"] = "/Game/ASewerage/Maps/Sewerage"
                metadata["render"].update({
                    "frame_count": 1, "fps": 10.0, "disable_auto_exposure": True,
                    "disable_scene_lights": True,
                    "flashlight_profile": {"attenuation_radius": 825.0,
                                           "inner_cone_angle": 29.0,
                                           "outer_cone_angle": 30.0},
                })
                provenance = metadata["collection_provenance"]
                provenance.update({
                    "sequence_run_id": pair_id, "condition_id": f"{pair_id}_{state}",
                    "source_state": state, "source_k": source_k,
                    "calibrated_reference_intensity": 1500.0,
                    "exposure_contract_intent": "fixed_manual",
                    "input_digest": path_digest, "attempt_nonce": f"{pair_id}_{state}",
                })
                metadata["observed_pose_evidence"]["poses"] = metadata[
                    "observed_pose_evidence"]["poses"][:1]
                metadata["observed_pose_evidence"]["pose_hashes"] = metadata[
                    "observed_pose_evidence"]["pose_hashes"][:1]
                frame = metadata["production_raw"]["frame_evidence"][0]
                frame["light_command"] = {
                    "enabled": source_k > 0, "intensity": source_k * 1500.0}
                frame["pose_light_runtime_readback"]["light"]["intensity"] = {
                    "state": "verified", "actual": source_k * 1500.0}
                frame["pose_light_runtime_readback"]["spotlight_cone"] = {
                    "verdict": "pass", "inner_verdict": "pass",
                    "outer_verdict": "pass",
                    "actual_inner_half_angle_degrees": 29.0,
                    "actual_outer_half_angle_degrees": 30.0}
                metadata["production_raw"]["frame_evidence"] = [frame]
                metadata["scene_light_state"] = {
                    "isolation_requested": True, "discovered_components": 1,
                    "verified_isolated_components": 1,
                    "all_discovered_components_verified_isolated": True,
                    "components": [{"verified_isolated": True}],
                }
                metadata["planar_calibration_target"] = {
                    **target_quality_evidence(camera_pose={
                        "camera_location": {"X": 0.0, "Y": 0.0, "Z": 1.0},
                        "camera_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
                    }),
                    "mesh": workflow.CALIBRATION_TARGET_MESH,
                    "material": workflow.CALIBRATION_TARGET_MATERIAL,
                    "camera_to_plane_distance_cm": 300.0,
                    "width_cm": 1400.0, "height_cm": 1000.0, "thickness_cm": 1.0,
                    "target_actor_center_location": {"X": 300.5, "Y": 0, "Z": 1},
                    "target_rotation": {"Pitch": 0, "Yaw": 0, "Roll": 0},
                    "runtime_realization": {
                        "verified": True,
                        "mesh": {"state": "verified", "actual": workflow.CALIBRATION_TARGET_MESH},
                        "material": {"state": "verified", "actual": workflow.CALIBRATION_TARGET_MATERIAL},
                        "actor_world_transform": {
                            "state": "verified",
                            "location": {"state": "verified", "actual": {"X": 300.5, "Y": 0, "Z": 1}},
                            "rotation": {"state": "verified", "actual": {"Pitch": 0, "Yaw": 0, "Roll": 0}}},
                        "actor_scale": {"state": "verified", "actual": {"X": .01, "Y": 14, "Z": 10}}},
                }
                metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
                sidecar = raw_dir / "frame_0000.bayer16le.json"
                sidecar.write_text(json.dumps(frame), encoding="utf-8")
                captures[state] = {
                    "capture_identity": f"{pair_id}_{state}", "output_dir": str(output),
                    "source_k": source_k,
                    "raw_relative_path": "frames/raw_bayer/frame_0000.bayer16le"}
            manifest = {
                "contract_version": "spear.sewer_planar_pair_manifest.v1",
                "path": {"sha256": path_digest}, "map_path": "/Game/ASewerage/Maps/Sewerage",
                "width": 2, "height": 2, "fps": 10.0, "fixed_global_gain": 4096.0,
                "calibrated_reference_intensity": 1500.0,
                "format_truth": clid_collection.PRODUCTION_FORMAT_TRUTH,
                "pairs": {pair_id: {
                    "distance_cm": 300.0, "inner_half_angle_degrees": 29.0,
                    "outer_half_angle_degrees": 30.0, "attenuation_radius_cm": 825.0,
                    "target_width_cm": 1400.0, "target_height_cm": 1000.0,
                    "target_thickness_cm": 1.0,
                    "target_mesh": workflow.CALIBRATION_TARGET_MESH,
                    "target_material": workflow.CALIBRATION_TARGET_MATERIAL,
                    "captures": captures}}}
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            result = workflow.validate_calibration_pair(
                manifest_path, pair_id,
                off_path=root / "off/frames/raw_bayer/frame_0000.bayer16le",
                on_path=root / "on/frames/raw_bayer/frame_0000.bayer16le")
            self.assertEqual(result["pair_id"], pair_id)
            off_metadata_path = root / "off/metadata.json"
            off_metadata = json.loads(off_metadata_path.read_text())
            off_sidecar_path = root / "off/frames/raw_bayer/frame_0000.bayer16le.json"
            original_off_metadata = copy.deepcopy(off_metadata)
            on_metadata_path = root / "on/metadata.json"
            on_sidecar_path = root / "on/frames/raw_bayer/frame_0000.bayer16le.json"
            on_metadata = json.loads(on_metadata_path.read_text())
            original_on_metadata = copy.deepcopy(on_metadata)
            wrong_intensity_frame = on_metadata["production_raw"]["frame_evidence"][0]
            wrong_intensity_frame["light_command"]["intensity"] = 42.0
            wrong_intensity_frame["pose_light_runtime_readback"]["light"]["intensity"]["actual"] = 42.0
            on_metadata_path.write_text(json.dumps(on_metadata), encoding="utf-8")
            on_sidecar_path.write_text(json.dumps(wrong_intensity_frame), encoding="utf-8")
            with self.assertRaisesRegex(
                    workflow.WorkflowValidationError, "source_k times manifest"):
                workflow.validate_calibration_pair(
                    manifest_path, pair_id,
                    off_path=root / "off/frames/raw_bayer/frame_0000.bayer16le",
                    on_path=root / "on/frames/raw_bayer/frame_0000.bayer16le")
            on_metadata_path.write_text(json.dumps(original_on_metadata), encoding="utf-8")
            on_sidecar_path.write_text(json.dumps(
                original_on_metadata["production_raw"]["frame_evidence"][0]), encoding="utf-8")

            off_metadata = copy.deepcopy(original_off_metadata)
            wrong_cone_frame = off_metadata["production_raw"]["frame_evidence"][0]
            wrong_cone_frame["pose_light_runtime_readback"]["spotlight_cone"][
                "actual_inner_half_angle_degrees"] = 28.0
            off_metadata_path.write_text(json.dumps(off_metadata), encoding="utf-8")
            off_sidecar_path.write_text(json.dumps(wrong_cone_frame), encoding="utf-8")
            with self.assertRaisesRegex(workflow.WorkflowValidationError, "actual inner cone"):
                workflow.validate_calibration_pair(
                    manifest_path, pair_id,
                    off_path=root / "off/frames/raw_bayer/frame_0000.bayer16le",
                    on_path=root / "on/frames/raw_bayer/frame_0000.bayer16le")

            off_metadata = copy.deepcopy(original_off_metadata)
            off_metadata_path.write_text(json.dumps(off_metadata), encoding="utf-8")
            off_sidecar_path.write_text(json.dumps(
                off_metadata["production_raw"]["frame_evidence"][0]), encoding="utf-8")
            off_metadata["scene_light_state"][
                "all_discovered_components_verified_isolated"] = False
            off_metadata_path.write_text(json.dumps(off_metadata), encoding="utf-8")
            with self.assertRaisesRegex(workflow.WorkflowValidationError, "contract mismatched"):
                workflow.validate_calibration_pair(
                    manifest_path, pair_id,
                    off_path=root / "off/frames/raw_bayer/frame_0000.bayer16le",
                    on_path=root / "on/frames/raw_bayer/frame_0000.bayer16le")
            off_metadata["scene_light_state"][
                "all_discovered_components_verified_isolated"] = True
            off_metadata["planar_calibration_target"]["runtime_realization"][
                "material"]["actual"] = "/Game/Wrong"
            off_metadata_path.write_text(json.dumps(off_metadata), encoding="utf-8")
            with self.assertRaisesRegex(workflow.WorkflowValidationError, "contract mismatched"):
                workflow.validate_calibration_pair(
                    manifest_path, pair_id,
                    off_path=root / "off/frames/raw_bayer/frame_0000.bayer16le",
                    on_path=root / "on/frames/raw_bayer/frame_0000.bayer16le")

    def test_validate_capture_reaches_k1_and_rejects_k_not_equal_one(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = write_path(root / "path.json", 595)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            frames = [{
                "pose_light_runtime_readback": {"spotlight_cone": {
                    "actual_inner_half_angle_degrees": 26.0,
                    "actual_outer_half_angle_degrees": 30.0}},
                "synchronized_component_capture_identities": [{"verified": True}],
            }] * 595
            metadata = {
                "path_file": str(path), "map_path": "/Game/ASewerage/Maps/Sewerage",
                "render": {"width": 1920, "height": 1280, "frame_count": 595,
                           "fps": 10.0, "rgb_capture_source": "scene-capture",
                           "disable_auto_exposure": True,
                           "flashlight_profile": {"inner_cone_angle": 26.0,
                                                  "outer_cone_angle": 30.0,
                                                  "attenuation_radius": 650.0},
                           "camera": {"conversion_method": "square-pixel-preserve-horizontal-fov-derive-vertical",
                                      "effective_hfov_degrees": 63.0,
                                      "effective_vfov_degrees": 44.4433546936895}},
                "collection_provenance": {"source_k": 1.0,
                                          "calibrated_reference_intensity": 1500.0,
                                          "input_digest": digest,
                                          "format_truth": workflow.RAW_FORMAT_TRUTH},
                "production_raw": {"policy": {"fixed_global_gain": 4096.0},
                                   "frame_evidence": frames},
            }
            (root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            with mock.patch("inspect_clid_capture.validate_standalone_capture") as shared:
                self.assertEqual(workflow.validate_capture(root, config())["verdict"], "pass")
                shared.assert_called_once_with(root.resolve(), expected_provenance={
                    "source_k": 1.0, "calibrated_reference_intensity": 1500.0,
                    "input_digest": digest})
            frames[0]["pose_light_runtime_readback"]["spotlight_cone"][
                "actual_inner_half_angle_degrees"] = 29.0
            (root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            with mock.patch("inspect_clid_capture.validate_standalone_capture"):
                with self.assertRaisesRegex(workflow.WorkflowValidationError,
                                            "approved 26-degree inner"):
                    workflow.validate_capture(root, config())
            frames[0]["pose_light_runtime_readback"]["spotlight_cone"][
                "actual_inner_half_angle_degrees"] = 26.0
            metadata["collection_provenance"]["source_k"] = 0.5
            (root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            with mock.patch("inspect_clid_capture.validate_standalone_capture"):
                with self.assertRaisesRegex(workflow.WorkflowValidationError, "source_k=1.0"):
                    workflow.validate_capture(root, config())

    def test_path_count_and_digest_fail_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            short = write_path(root / "short.json", 594)
            with self.assertRaisesRegex(workflow.WorkflowValidationError, "exactly 595"):
                workflow.build_capture_commands(config(), short, root / "output")

    def test_renderer_rejects_path_mutation_before_unreal_configuration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = write_path(root / "path.json", 595)
            command = workflow.build_capture_commands(config(), path, root / "out")["k1_production"]
            args = render_recorded_path.parse_args(command[4:])
            path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "digest mismatched"):
                render_recorded_path._run_render_locked(args)

    def test_capture_wrapper_enforces_every_workflow_invariant(self):
        runner = load_editor_module("run_sewer_beacon_capture")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = write_path(root / "path.json", 595)
            command = workflow.build_capture_commands(config(), path, root / "out")["k1_production"]
            argv = command[2:]
            with mock.patch.object(runner.render_recorded_path, "run_render", return_value=7):
                self.assertEqual(runner.main(argv), 7)
            replacements = {
                "--map-path": "/Game/Wrong", "--camera-hfov": "62.0", "--fps": "9.0",
                "--inner-cone-angle": "29.0", "--rgb-format": "preview_only_final_tone_png",
                "--rgb-capture-source": "viewport", "--format-truth": "preview_only_final_tone_png",
            }
            for flag, replacement in replacements.items():
                altered = list(argv)
                altered[altered.index(flag) + 1] = replacement
                with self.subTest(flag=flag), self.assertRaises((RuntimeError, SystemExit)):
                    runner.main(altered)
            for old, new in (("--disable-auto-exposure", "--enable-auto-exposure"),
                             ("--disable-render-history", "--enable-render-history")):
                altered = [new if item == old else item for item in argv]
                with self.subTest(flag=new), self.assertRaises((RuntimeError, SystemExit)):
                    runner.main(altered)

    def test_calibration_wrapper_rejects_inadequate_attenuation(self):
        runner = load_editor_module("run_sewer_beacon_calibration")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = write_path(root / "pose.json", 1)
            command = workflow.build_calibration_commands(
                config(), path, root / "out")["d500_inner29_on"]
            argv = command[2:]
            altered = list(argv)
            altered[altered.index("--attenuation-radius") + 1] = "500.0"
            with self.assertRaises(SystemExit):
                runner.main(altered)

    def test_dashboard_labels_display_track_and_cannot_approve_raw(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report_path = root / "metrics.json"
            report_path.write_text(json.dumps({
                "radial_angle_degrees": [0, 10, 20, 30],
                "radial_mean_delta": [1, .8, .4, 0],
                "angular_crossings_degrees": {"90": 5, "10": 29},
            }), encoding="utf-8")
            output = root / "dashboard"
            result = workflow.write_dashboard(output, metrics_reports=[report_path])
            text = (output / "index.html").read_text(encoding="utf-8")
        self.assertFalse(result["display_preview_can_approve_raw"])
        self.assertIn("DISPLAY ONLY", text)
        self.assertIn("Radial plots", text)
        self.assertIn("polyline", text)

    def test_existing_1282x888_camera_contract_is_unchanged(self):
        model = camera_calibration.resolve_camera_model(
            width=1282, height=888, camera_hfov=63, camera_vfov=46,
            width_constrained=True, height_constrained=True)
        self.assertEqual((model["width"], model["height"]), (1282, 888))
        self.assertAlmostEqual(model["effective_vfov_degrees"], 45.999272, places=6)

    def test_reference_domains_and_stereo_seam_are_explicit(self):
        resolved = workflow.validate_config(config())
        policy = resolved["static_bayer_reference_policy"]
        self.assertEqual(policy["forbidden_claims"], ["spatial_registration", "pixelwise_equivalence"])
        self.assertIn("fixed_exposure_monotonicity", policy["allowed_diagnostics"])
        stereo = resolved["future_stereo_extension"]
        self.assertFalse(stereo["implemented"])
        self.assertIn("per-eye", stereo["extension_seam"])


if __name__ == "__main__":
    unittest.main()
