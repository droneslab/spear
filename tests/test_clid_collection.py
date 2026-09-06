import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_FILE = ROOT / "examples" / "flashlight" / "clid_collection.py"
SPEC = importlib.util.spec_from_file_location("clid_collection", MODULE_FILE)
clid = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(clid)


def load_inspector_module():
    module_file = ROOT / "examples" / "flashlight" / "inspect_clid_capture.py"
    spec = importlib.util.spec_from_file_location("inspect_clid_capture", module_file)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"clid_collection": clid}):
        spec.loader.exec_module(module)
    return module


def plan_document(environment_count=2):
    return {
        "schema_version": "1.0.0",
        "document_type": "sequence_runs",
        "sequence_run_id": "test-run",
        "non_official_format_compatibility_statement": (
            "SPEAR preview contract; not an official CLID file or preprocessing format."),
        "camera": {
            "requested_hfov_degrees": 63,
            "requested_vfov_degrees": 46,
            "effective_aspect_contract": "derive_effective_aspect_from_requested_hfov_vfov",
        },
        "capture": {
            "cadence_hz": 10,
            "cadence_tolerance_hz": 0.1,
            "fixed_exposure": True,
            "auxiliary_channels": ["depth_meters", "world_normal"],
            "same_frame_auxiliary_synchronization": True,
        },
        "lighting": {
            "moving_source_k": 0.5,
            "calibrated_reference_intensity": 1000,
            "unreal_outer_half_angle_degrees": 30,
            "ambient_on_scene_light_intensity_scale": 0.0005,
        },
        "environments": [
            {
                "environment_id": f"env_{index}",
                "map_identity": f"/Game/Test/Env{index}",
                "path_file": f"paths/env_{index}.json",
                "output_path": f"environments/env_{index}",
            }
            for index in range(environment_count)
        ],
    }


def synthetic_bayer_policy():
    return {
        "policy_version": "spear.synthetic_bayer.v1",
        "provenance": "renderer_scene_color_hdr_then_rggb_sample",
        "source": "SCS_SceneColorHDR/PF_FloatRGBA/Float16x4",
        "fixed_global_gain": 4096.0, "black_level": 0, "white_level": 65535,
        "rounding": "round_half_up_nonnegative", "cfa_pattern": "RGGB",
        "cfa_origin": "top_left_R", "byte_order": "little_endian",
        "row_order": "top_to_bottom",
        "even_dimension_policy": "require_even_width_and_height",
        "normalization": "none", "white_balance": "none", "gamma": "none",
        "tone_mapping": "none", "optional_preview": False,
    }


def recorded_path():
    return {
        "schema_version": "1.0.0",
        "type": "continuous_camera_path",
        "samples": [
            {"camera": {"camera_location": {"X": index, "Y": 0, "Z": 1},
                        "camera_rotation": {"Pitch": 0, "Yaw": index, "Roll": 0}}}
            for index in range(3)
        ],
    }


def runtime_transform(index=0):
    return {
        "state": "verified",
        "location": {
            "state": "verified", "method": "K2_GetActorLocation",
            "actual": {"x": float(index), "y": 0.0, "z": 1.0}},
        "rotation": {
            "state": "verified", "method": "K2_GetActorRotation",
            "actual": {"pitch": 0.0, "yaw": float(index), "roll": 0.0}},
    }


def runtime_identity(name, value):
    return {
        "state": "verified", "method": clid.CLID_RAW_RUNTIME_METHODS[name],
        "actual": value}


class Workspace:
    def __init__(self, root, environment_count=2):
        self.root = Path(root)
        self.plan = plan_document(environment_count)
        (self.root / "paths").mkdir()
        for environment in self.plan["environments"]:
            with (self.root / environment["path_file"]).open("w", encoding="utf-8") as stream:
                json.dump(recorded_path(), stream)
        self.plan_file = self.root / "plan.json"
        self.write_plan()
        self.output = self.root / "output"

    def write_plan(self):
        with self.plan_file.open("w", encoding="utf-8") as stream:
            json.dump(self.plan, stream)


class FakeExecutor:
    def __init__(self, *, fail=False, wrong_count=False, wrong_poses=False,
                 missing_pose_evidence=False):
        self.argvs = []
        self.fail = fail
        self.wrong_count = wrong_count
        self.wrong_poses = wrong_poses
        self.missing_pose_evidence = missing_pose_evidence

    def __call__(self, argv):
        self.argvs.append(argv)
        if self.fail:
            return 9
        output = Path(argv[argv.index("--output-dir") + 1])
        frames = output / "frames" / "rgb"
        frames.mkdir(parents=True, exist_ok=True)
        for index in range(3):
            (frames / f"frame_{index:04d}.png").write_bytes(f"frame-{index}".encode())
        path_file = Path(argv[argv.index("--path-file") + 1])
        path_document = json.loads(path_file.read_text())
        poses = [clid.canonical_pose(sample["camera"]) for sample in path_document["samples"]]
        expected_hashes = [clid.sha256_bytes(clid.canonical_json(pose)) for pose in poses]
        metadata = {
            "schema_version": "1.0.0",
            "render": {"frame_count": 2 if self.wrong_count else 3},
            "collection_provenance": {
                "sequence_run_id": argv[argv.index("--sequence-run-id") + 1],
                "condition_id": argv[argv.index("--condition-id") + 1],
                "ambient_state": argv[argv.index("--ambient-state") + 1],
                "source_state": argv[argv.index("--source-state") + 1],
                "source_k": float(argv[argv.index("--source-k") + 1]),
                "calibrated_reference_intensity": float(
                    argv[argv.index("--calibrated-reference-intensity") + 1]),
                "exposure_contract_intent": argv[
                    argv.index("--exposure-contract-intent") + 1],
                "camera_intent": {
                    "requested_hfov_degrees": 63,
                    "requested_vfov_degrees": 46,
                    "effective_aspect_contract":
                        "derive_effective_aspect_from_requested_hfov_vfov",
                },
                "cone_intent": {"unreal_outer_half_angle_degrees": 30.0},
                "format_truth": argv[argv.index("--format-truth") + 1],
                "plan_digest": argv[argv.index("--plan-digest") + 1],
                "input_digest": argv[argv.index("--input-digest") + 1],
                "attempt_nonce": argv[argv.index("--attempt-nonce") + 1],
            },
        }
        if not self.missing_pose_evidence:
            metadata["observed_pose_evidence"] = {
                "state": "verified",
                "source": "runtime_world_transform_readback",
                "pose_hashes": ["0" * 64] * 3 if self.wrong_poses else expected_hashes,
                "poses": poses,
            }
        (output / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        return 0


class FakeProductionExecutor(FakeExecutor):
    def __call__(self, argv):
        result = super().__call__(argv)
        output = Path(argv[argv.index("--output-dir") + 1])
        shutil.rmtree(output / "frames" / "rgb")
        raw_dir = output / "frames" / "raw_bayer"
        raw_dir.mkdir(parents=True, exist_ok=True)
        metadata_path = output / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        metadata["render"].update({
            "rgb_capture_source": "scene-capture", "output_channels": ["raw_bayer"],
            "fps": 10.0})
        metadata["post_process_volume_inheritance"] = {
            "requested": False, "volume_count": 0}
        policy = synthetic_bayer_policy()
        source_k = float(argv[argv.index("--source-k") + 1])
        reference = float(argv[argv.index("--calibrated-reference-intensity") + 1])
        intensity = source_k * reference
        frames = []
        for index in range(3):
            payload = bytes((index + 1, 0, 0xff, 0xff, 2, 0, 3, 0))
            raw_file = raw_dir / f"frame_{index:04d}.bayer16le"
            raw_file.write_bytes(payload)
            frame_id = 100 + index
            values = {
                "configuration_valid": True, "read_pixel_data": True,
                "capture_source": "SCS_SceneColorHDR",
                "render_target_format": "RTF_RGBA16f", "pixel_format": "PF_FloatRGBA",
                "channel_data_type": "Float16", "num_channels_per_pixel": 4,
                "width": 2, "height": 2, "fov_angle": 63.0, "srgb": False,
                "force_linear_gamma": True, "target_gamma": 1.0,
                "override_render_target_format": True,
                "override_render_target_srgb": True,
                "override_render_target_force_linear_gamma": True,
                "override_render_target_gamma": True,
                "use_scene_view_extension": True,
                "capture_every_frame": False, "capture_on_movement": False,
                "always_persist_rendering_state": False,
                "post_process_blend_weight": 0.0, "buffering_mode": "SingleBuffered",
                "pre_exposure_disabled": True, "manual_exposure_configured": True,
                "post_process_configuration_intent_valid": True, "temporal_state_disabled": True,
                "row_pitch_bytes": 16, "mapped_buffer_height": 2,
                "orientation": "unverified_requires_packaged_asymmetric_chart",
                "engine_frame_identity": frame_id,
                "capture_serial": index + 1,
                "capture_transaction_identity": frame_id,
                "camera_cut_applied": True,
                "capture_pre_exposure": 1.0,
                "capture_exposure_scale": 1.0,
            }
            frame = {
                "contract_version": "spear.synthetic_bayer_frame.v1", "frame_index": index,
                "provenance": clid.PRODUCTION_FORMAT_TRUTH, "policy": policy,
                "raw_artifact": {
                    "path": f"frames/raw_bayer/frame_{index:04d}.bayer16le",
                    "sha256": clid.sha256_bytes(payload), "size_bytes": 8,
                    "width": 2, "height": 2, "sample_count": 4,
                    "negative_input_count": 0, "saturation_count": 1,
                },
                "capture_runtime_evidence": {
                    "contract_version": "spear.clid_raw_runtime_evidence.v1",
                    "provenance": clid.PRODUCTION_FORMAT_TRUTH,
                    "readbacks": {
                        key: {"state": "verified", "method": clid.CLID_RAW_RUNTIME_METHODS[key], "actual": value}
                        for key, value in values.items()},
                },
                "synchronized_component_capture_identities": [
                    {
                        "engine_frame_identity": runtime_identity("engine_frame_identity", frame_id),
                        "capture_serial": runtime_identity("capture_serial", index + 1),
                        "capture_transaction_identity": runtime_identity(
                            "capture_transaction_identity", frame_id),
                    },
                    {
                        "engine_frame_identity": runtime_identity("engine_frame_identity", frame_id),
                        "capture_serial": runtime_identity("capture_serial", index + 11),
                        "capture_transaction_identity": runtime_identity(
                            "capture_transaction_identity", frame_id),
                    }],
                "pose_light_runtime_readback": {
                    "capture_path": "scene-capture",
                    "capture_transaction_identity": frame_id,
                    "camera": {
                        "actual_world_transform": runtime_transform(index),
                        "dimensions": {
                            "width": {"verdict": "pass", "actual_readback": 2},
                            "height": {"verdict": "pass", "actual_readback": 2}},
                        "horizontal_fov_degrees": {"verdict": "pass", "actual_readback": 63.0},
                        "effective_vertical_fov_degrees": {"verdict": "pass", "actual_readback": 63.0},
                        "aspect_ratio": {"verdict": "pass", "actual_readback": 1.0},
                    },
                    "spotlight_cone": {"verdict": "pass"},
                    "light": {
                        "actual_world_transform": {"state": "verified"},
                        "intensity": {"state": "verified", "actual": intensity},
                    },
                    "requested_to_actual_camera_transform_delta": {
                        "translation_verdict": "pass", "rotation_verdict": "pass"},
                    "requested_to_actual_light_transform_delta": {
                        "translation_verdict": "pass", "rotation_verdict": "pass"},
                    "camera_to_light_transform_delta": {
                        "translation_verdict": "pass", "rotation_verdict": "pass"},
                },
                "light_command": {"enabled": source_k > 0.0, "intensity": intensity},
            }
            frames.append(frame)
            (raw_file.with_suffix(raw_file.suffix + ".json")).write_text(
                json.dumps(frame), encoding="utf-8")
        metadata["production_raw"] = {
            "backend_requested": True, "backend_runtime_verified": True,
            "policy": policy, "frame_evidence": frames,
            "provenance_limitation": (
                "Renderer-derived synthetic Bayer; not native camera RAW and not an official CLID format."),
        }
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        return result


class MutatingExecutor(FakeExecutor):
    def __init__(self, mutation):
        super().__init__()
        self.mutation = mutation

    def __call__(self, argv):
        result = super().__call__(argv)
        output = Path(argv[argv.index("--output-dir") + 1])
        metadata_path = output / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        self.mutation(metadata)
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        return result


class PlanValidationTests(unittest.TestCase):
    def test_unknown_and_mixed_document_fields_are_rejected(self):
        plan = plan_document(1)
        plan["unknown"] = True
        with self.assertRaises(clid.ValidationError):
            clid.validate_plan(plan)
        mixed = plan_document(1)
        mixed["pose_sha256"] = "0" * 64
        with self.assertRaises(clid.ValidationError):
            clid.validate_plan(mixed)

    def test_sequence_contract_violations_are_rejected(self):
        mutations = [
            ("camera", "requested_hfov_degrees", 62),
            ("camera", "requested_vfov_degrees", 45),
            ("camera", "effective_aspect_contract", "stretch"),
            ("capture", "cadence_hz", 30),
            ("capture", "cadence_tolerance_hz", 1),
            ("capture", "fixed_exposure", False),
            ("lighting", "moving_source_k", 0.25),
            ("lighting", "unreal_outer_half_angle_degrees", 60),
        ]
        for section, field, value in mutations:
            with self.subTest(field=field):
                plan = plan_document(1)
                plan[section][field] = value
                with self.assertRaises(clid.ValidationError):
                    clid.validate_plan(plan)

    def test_empty_environment_list_and_path_escape_are_rejected(self):
        plan = plan_document(1)
        plan["environments"] = []
        with self.assertRaises(clid.ValidationError):
            clid.validate_plan(plan)

    def test_dot_segments_repeated_separators_and_trailing_separator_are_rejected(self):
        for value in ("paths/./env.json", "paths//env.json", "paths/env.json/"):
            with self.subTest(value=value):
                plan = plan_document(1)
                plan["environments"][0]["path_file"] = value
                with self.assertRaises(clid.ValidationError):
                    clid.validate_plan(plan)
        for schema_name in (
                "clid_collection_plan.schema.json", "sequence_runs.schema.json",
                "static_clid_groups.schema.json"):
            schema = json.loads((ROOT / "docs" / "schemas" / schema_name).read_text())
            pattern = schema["$defs"]["portableRelativePath"]["pattern"]
            self.assertIsNotNone(re.search(pattern, "paths/env.json"))
            for value in ("paths/./env.json", "paths//env.json", "paths/env.json/"):
                self.assertIsNone(re.search(pattern, value), (schema_name, value))

    def test_portable_path_runtime_schema_parity(self):
        valid_values = (
            "paths/env.json", "paths/env one.json", "paths/env  two.json",
            "\ufeff", "\ufeff\ufeff", "paths/\ufeff name.json",
        )
        python_whitespace = tuple(
            chr(codepoint) for codepoint in range(sys.maxunicode + 1)
            if chr(codepoint).isspace())
        self.assertEqual(frozenset(python_whitespace), clid.PORTABLE_PATH_WHITESPACE)
        ascii_control_values = tuple(
            f"paths/env{chr(codepoint)}.json" for codepoint in range(0x20)
        ) + ("paths/env\x7f.json",)
        whitespace_only_values = python_whitespace + (
            "\u0085\u0085\u0085", "\u0085 \u00a0", "\u2003\u205f\u3000",
        )
        invalid_values = ascii_control_values + whitespace_only_values + (
            "paths/env\u2028.json", "paths/env\u2029.json", "paths/./env.json",
            "paths/../env.json", "paths//env.json", "paths/env.json/",
            "/paths/env.json", "paths\\env.json", "", ".", "..", " ", "   ",
            "C:/paths/env.json", "c:/paths/env.json", "C:paths/env.json",
            "c:paths/env.json",
        )
        for value in valid_values:
            with self.subTest(runtime_value=value):
                plan = plan_document(1)
                plan["environments"][0]["path_file"] = value
                self.assertEqual(clid.validate_plan(plan)["environments"][0]["path_file"], value)
        for value in invalid_values:
            with self.subTest(runtime_value=repr(value)):
                plan = plan_document(1)
                plan["environments"][0]["path_file"] = value
                with self.assertRaises(clid.ValidationError):
                    clid.validate_plan(plan)

        schema_names = (
                "clid_collection_plan.schema.json", "sequence_runs.schema.json",
                "static_clid_groups.schema.json")
        patterns = []
        for schema_name in schema_names:
            schema = json.loads((ROOT / "docs" / "schemas" / schema_name).read_text())
            pattern = schema["$defs"]["portableRelativePath"]["pattern"]
            patterns.append(pattern)
            for value in valid_values:
                self.assertIsNotNone(re.search(pattern, value), (schema_name, value))
            for value in invalid_values:
                self.assertIsNone(re.search(pattern, value), (schema_name, repr(value)))
        self.assertEqual(len(set(patterns)), 1)

    def test_portable_path_pattern_has_ecmascript_semantic_parity_when_node_available(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable; ECMAScript parity probe is optional")
        schema_names = (
            "clid_collection_plan.schema.json", "sequence_runs.schema.json",
            "static_clid_groups.schema.json",
        )
        patterns = [
            json.loads((ROOT / "docs" / "schemas" / name).read_text())[
                "$defs"]["portableRelativePath"]["pattern"]
            for name in schema_names
        ]
        self.assertEqual(len(set(patterns)), 1)
        cases = {
            "paths/env.json": True,
            "paths/env one.json": True,
            "\ufeff": True,
            "\ufeff\ufeff": True,
            "\u0085\u0085\u0085": False,
            "\u0085 \u00a0": False,
            "\u2003\u205f\u3000": False,
            "paths/../env.json": False,
            "paths//env.json": False,
            "C:plan.json": False,
            "paths\\env.json": False,
        }
        cases.update({character: False for character in clid.PORTABLE_PATH_WHITESPACE})
        probe = subprocess.run(
            [node, "-e", (
                "const fs=require('fs');"
                "const x=JSON.parse(fs.readFileSync(0,'utf8'));"
                "const r=new RegExp(x.pattern,'u');"
                "process.stdout.write(JSON.stringify(x.values.map(v=>r.test(v))));"
            )],
            input=json.dumps({"pattern": patterns[0], "values": list(cases)}),
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(json.loads(probe.stdout), list(cases.values()))

    def test_plan_selected_identity_duplicates_and_output_overlap_are_rejected(self):
        duplicate_id = plan_document(2)
        duplicate_id["environments"][1]["environment_id"] = "env_0"
        duplicate_output = plan_document(2)
        duplicate_output["environments"][1]["output_path"] = "environments/env_0"
        overlapping_output = plan_document(2)
        overlapping_output["environments"][1]["output_path"] = "environments/env_0/child"
        for plan in (duplicate_id, duplicate_output, overlapping_output):
            with self.assertRaises(clid.ValidationError):
                clid.validate_plan(plan)
        plan = plan_document(1)
        plan["environments"][0]["path_file"] = "../escape.json"
        with self.assertRaises(clid.ValidationError):
            clid.validate_plan(plan)

    def test_static_schema_requires_all_five_25_percent_levels(self):
        schema = json.loads((ROOT / "docs/schemas/static_clid_groups.schema.json").read_text())
        all_of = schema["$defs"]["group"]["allOf"]
        required_levels = {
            item["properties"]["members"]["contains"]["properties"]["k"]["const"]
            for item in all_of
        }
        self.assertEqual(required_levels, {0, 0.25, 0.5, 0.75, 1})
        for item in all_of:
            members = item["properties"]["members"]
            self.assertEqual((members["minContains"], members["maxContains"]), (1, 1))
            self.assertNotIn("minContains", members["contains"])
            self.assertNotIn("maxContains", members["contains"])
        self.assertEqual(schema["$defs"]["group"]["properties"]["ambient_member_k"], {"const": 0})

    def test_static_validator_rejects_missing_zero_and_wrong_25_percent_set(self):
        document = {
            "schema_version": "1.0.0",
            "document_type": "static_clid_groups",
            "raw_contract": {
                "policy_version": "spear.synthetic_bayer.v1",
                "encoding": "synthetic_rggb16le",
                "provenance": "renderer_scene_color_hdr_then_rggb_sample",
                "source": "SCS_SceneColorHDR/PF_FloatRGBA/Float16x4",
                "scene_linear": True, "cfa_pattern": "RGGB", "cfa_origin": "top_left_R",
                "byte_order": "little_endian", "demosaiced": False,
                "fixed_exposure": True, "fixed_global_gain": 4096,
                "black_level": 0, "white_level": 65535,
                "rounding": "round_half_up_nonnegative", "normalization": "none",
                "white_balance": "none", "gamma": "none", "tone_mapping": "none",
            },
            "groups": [{
                "group_id": "group-1", "environment_id": "env", "map_identity": "/Game/Test",
                "pose_sha256": "1" * 64, "fixed_exposure": True, "ambient_member_k": 0,
                "members": [
                    {"k": level, "role": "ambient_target" if level == 0 else "source_input",
                     "path": f"frames/{index}.raw", "sha256": str(index + 1) * 64}
                    for index, level in enumerate([0, 0.25, 0.5, 0.75, 1.0])
                ],
            }],
        }
        clid.validate_static_clid_groups(document)
        missing_zero = copy.deepcopy(document)
        missing_zero["groups"][0]["members"][0].update({"k": 0.25, "role": "source_input"})
        with self.assertRaises(clid.ValidationError):
            clid.validate_static_clid_groups(missing_zero)
        wrong_set = copy.deepcopy(document)
        wrong_set["groups"][0]["members"][3]["k"] = 0.8
        with self.assertRaises(clid.ValidationError):
            clid.validate_static_clid_groups(wrong_set)

        duplicate_group_id = copy.deepcopy(document)
        duplicate_group_id["groups"].append(copy.deepcopy(document["groups"][0]))
        duplicate_group_id["groups"][1]["environment_id"] = "different"
        with self.assertRaises(clid.ValidationError):
            clid.validate_static_clid_groups(duplicate_group_id)
        duplicate_identity = copy.deepcopy(document)
        duplicate_identity["groups"].append(copy.deepcopy(document["groups"][0]))
        duplicate_identity["groups"][1]["group_id"] = "group-2"
        duplicate_identity["groups"][1]["members"] = [
            member | {"path": f"other/{index}.raw"}
            for index, member in enumerate(duplicate_identity["groups"][1]["members"])]
        with self.assertRaises(clid.ValidationError):
            clid.validate_static_clid_groups(duplicate_identity)
        duplicate_member_path = copy.deepcopy(document)
        duplicate_member_path["groups"].append(copy.deepcopy(document["groups"][0]))
        duplicate_member_path["groups"][1].update({
            "group_id": "group-2", "pose_sha256": "9" * 64})
        with self.assertRaises(clid.ValidationError):
            clid.validate_static_clid_groups(duplicate_member_path)

    def test_production_raw_evidence_rejects_capture_hash_and_saturation_mismatch(self):
        policy = synthetic_bayer_policy()
        payload = b"\x01\x00\xff\xff\x02\x00\x03\x00"
        readback_values = {
            "configuration_valid": True, "read_pixel_data": True,
            "capture_source": "SCS_SceneColorHDR",
            "render_target_format": "RTF_RGBA16f", "pixel_format": "PF_FloatRGBA",
            "channel_data_type": "Float16", "num_channels_per_pixel": 4,
            "width": 2, "height": 2, "fov_angle": 63.0, "srgb": False,
            "force_linear_gamma": True,
            "target_gamma": 1.0,
            "override_render_target_format": True,
            "override_render_target_srgb": True,
            "override_render_target_force_linear_gamma": True,
            "override_render_target_gamma": True,
            "use_scene_view_extension": True,
            "capture_every_frame": False, "capture_on_movement": False,
            "always_persist_rendering_state": False,
            "post_process_blend_weight": 0.0, "buffering_mode": "SingleBuffered",
            "pre_exposure_disabled": True,
            "manual_exposure_configured": True,
            "post_process_configuration_intent_valid": True,
            "temporal_state_disabled": True, "row_pitch_bytes": 16,
            "mapped_buffer_height": 2,
            "orientation": "unverified_requires_packaged_asymmetric_chart",
            "engine_frame_identity": 42,
            "capture_serial": 1, "capture_transaction_identity": 42,
            "camera_cut_applied": True, "capture_pre_exposure": 1.0,
            "capture_exposure_scale": 1.0,
        }
        capture = {
            "contract_version": "spear.clid_raw_runtime_evidence.v1",
            "provenance": clid.PRODUCTION_FORMAT_TRUTH,
            "readbacks": {
                name: {"state": "verified", "method": clid.CLID_RAW_RUNTIME_METHODS[name], "actual": value}
                for name, value in readback_values.items()},
        }
        optics = {
            "capture_path": "scene-capture",
            "capture_transaction_identity": 42,
            "camera": {
                "actual_world_transform": runtime_transform(),
                "dimensions": {"width": {"verdict": "pass"}, "height": {"verdict": "pass"}},
                "horizontal_fov_degrees": {"verdict": "pass"},
                "effective_vertical_fov_degrees": {"verdict": "pass"},
                "aspect_ratio": {"verdict": "pass"},
            },
            "spotlight_cone": {"verdict": "pass"},
            "light": {
                "actual_world_transform": {"state": "verified"},
                "intensity": {"state": "verified", "actual": 500.0},
            },
            "requested_to_actual_camera_transform_delta": {
                "translation_verdict": "pass", "rotation_verdict": "pass"},
            "requested_to_actual_light_transform_delta": {
                "translation_verdict": "pass", "rotation_verdict": "pass"},
            "camera_to_light_transform_delta": {
                "translation_verdict": "pass", "rotation_verdict": "pass"},
        }
        with tempfile.TemporaryDirectory() as temporary:
            raw_dir = Path(temporary) / "frames" / "raw_bayer"
            raw_dir.mkdir(parents=True)
            raw_file = raw_dir / "frame_0000.bayer16le"
            raw_file.write_bytes(payload)
            frame = {
                "contract_version": "spear.synthetic_bayer_frame.v1", "frame_index": 0,
                "provenance": clid.PRODUCTION_FORMAT_TRUTH, "policy": policy,
                "raw_artifact": {
                    "path": "frames/raw_bayer/frame_0000.bayer16le",
                    "sha256": clid.sha256_bytes(payload), "size_bytes": 8,
                    "width": 2, "height": 2, "sample_count": 4,
                    "negative_input_count": 0, "saturation_count": 1,
                },
                "capture_runtime_evidence": capture,
                "synchronized_component_capture_identities": [{
                    "engine_frame_identity": runtime_identity("engine_frame_identity", 42),
                    "capture_serial": runtime_identity("capture_serial", 1),
                    "capture_transaction_identity": runtime_identity(
                        "capture_transaction_identity", 42)}],
                "pose_light_runtime_readback": optics,
                "light_command": {"enabled": True, "intensity": 500.0},
            }
            metadata = {
                "render": {"rgb_capture_source": "scene-capture", "output_channels": ["raw_bayer"]},
                "post_process_volume_inheritance": {"requested": False, "volume_count": 0},
                "production_raw": {
                "backend_requested": True, "backend_runtime_verified": True,
                "policy": policy, "frame_evidence": [frame],
                "provenance_limitation": (
                    "Renderer-derived synthetic Bayer; not native camera RAW and not an official CLID format."),
            }}
            (raw_dir / "frame_0000.bayer16le.json").write_text(
                json.dumps(frame), encoding="utf-8")
            condition = {"source_k": 0.5, "calibrated_reference_intensity": 1000.0}
            self.assertTrue(clid.validate_production_raw_outputs(
                metadata, temporary, policy, 1, condition))
            for name, padded_value in (
                    ("row_pitch_bytes", 24), ("mapped_buffer_height", 3)):
                with self.subTest(valid_padded_extent=name):
                    padded = copy.deepcopy(metadata)
                    padded_frame = padded["production_raw"]["frame_evidence"][0]
                    padded_frame["capture_runtime_evidence"]["readbacks"][name][
                        "actual"] = padded_value
                    (raw_dir / "frame_0000.bayer16le.json").write_text(
                        json.dumps(padded_frame), encoding="utf-8")
                    self.assertTrue(clid.validate_production_raw_outputs(
                        padded, temporary, policy, 1, condition))
            (raw_dir / "frame_0000.bayer16le.json").write_text(
                json.dumps(frame), encoding="utf-8")
            for path, value in (
                    (("capture_runtime_evidence", "readbacks", "capture_source", "actual"), "SCS_FinalColorHDR"),
                    (("raw_artifact", "sha256"), "0" * 64),
                    (("raw_artifact", "saturation_count"), 0)):
                mutated = copy.deepcopy(metadata)
                target = mutated["production_raw"]["frame_evidence"][0]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(clid.ValidationError):
                    clid.validate_production_raw_outputs(
                        mutated, temporary, policy, 1, condition)

            adversarial = (
                (("capture_runtime_evidence", "readbacks", "capture_source", "method"),
                 "forged"),
                (("capture_runtime_evidence", "readbacks", "orientation", "actual"),
                 "row_0_top_left_rows_top_to_bottom"),
                (("capture_runtime_evidence", "readbacks", "capture_pre_exposure", "actual"), -1.0),
                (("capture_runtime_evidence", "readbacks", "capture_exposure_scale", "actual"), -1.0),
                (("capture_runtime_evidence", "readbacks", "capture_exposure_scale", "actual"), 0.5),
                (("capture_runtime_evidence", "readbacks", "read_pixel_data", "actual"), False),
                (("capture_runtime_evidence", "readbacks", "row_pitch_bytes", "actual"), 15),
                (("capture_runtime_evidence", "readbacks", "row_pitch_bytes", "actual"), 16.0),
                (("capture_runtime_evidence", "readbacks", "mapped_buffer_height", "actual"), 1),
                (("capture_runtime_evidence", "readbacks", "mapped_buffer_height", "actual"), 2.0),
                (("pose_light_runtime_readback", "camera", "horizontal_fov_degrees", "verdict"), "fail"),
                (("pose_light_runtime_readback", "camera", "effective_vertical_fov_degrees", "verdict"), "fail"),
                (("pose_light_runtime_readback", "spotlight_cone", "verdict"), "fail"),
                (("pose_light_runtime_readback", "requested_to_actual_camera_transform_delta", "translation_verdict"), "fail"),
                (("pose_light_runtime_readback", "camera_to_light_transform_delta", "rotation_verdict"), "fail"),
                (("pose_light_runtime_readback", "capture_transaction_identity"), 99),
                (("synchronized_component_capture_identities", 0,
                  "capture_transaction_identity", "actual"), 99),
            )
            for path, value in adversarial:
                with self.subTest(path=path):
                    mutated = copy.deepcopy(metadata)
                    target = mutated["production_raw"]["frame_evidence"][0]
                    for key in path[:-1]:
                        target = target[key]
                    target[path[-1]] = value
                    (raw_dir / "frame_0000.bayer16le.json").write_text(
                        json.dumps(mutated["production_raw"]["frame_evidence"][0]),
                        encoding="utf-8")
                    with self.assertRaises(clid.ValidationError):
                        clid.validate_production_raw_outputs(
                            mutated, temporary, policy, 1, condition)

            for mutation in (
                    lambda item: item["capture_runtime_evidence"].update({"claimed": True}),
                    lambda item: item["capture_runtime_evidence"]["readbacks"].update({
                        "claimed_exposure": {
                            "state": "verified", "method": "forged", "actual": 1.0}}),
                    lambda item: item["capture_runtime_evidence"]["readbacks"][
                        "capture_pre_exposure"].update({"claimed": True}),
                    lambda item: item["capture_runtime_evidence"]["readbacks"][
                        "capture_pre_exposure"].pop("method"),
                    lambda item: item["capture_runtime_evidence"]["readbacks"].pop(
                        "capture_pre_exposure")):
                mutated = copy.deepcopy(metadata)
                mutated_frame = mutated["production_raw"]["frame_evidence"][0]
                mutation(mutated_frame)
                (raw_dir / "frame_0000.bayer16le.json").write_text(
                    json.dumps(mutated_frame), encoding="utf-8")
                with self.assertRaises(clid.ValidationError):
                    clid.validate_production_raw_outputs(
                        mutated, temporary, policy, 1, condition)
            (raw_dir / "frame_0000.bayer16le.json").write_text(
                json.dumps(frame), encoding="utf-8")


class CollectionTests(unittest.TestCase):
    def test_plan_basename_prevalidation_rejects_before_collection_mutation(self):
        invalid_basenames = (
            " ", "\u0085\u00a0", "plan\\name.json", "plan\x01.json",
        ) + tuple(
            f"{letter}:plan.json"
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
        for basename in invalid_basenames:
            with self.subTest(basename=repr(basename)), tempfile.TemporaryDirectory() as temporary:
                workspace = Workspace(temporary, 1)
                invalid_plan = workspace.plan_file.with_name(basename)
                workspace.plan_file.replace(invalid_plan)
                with self.assertRaises(clid.ValidationError):
                    clid.CollectionExecutor(
                        invalid_plan, workspace.output, dry_run=True).run()
                self.assertFalse(workspace.output.exists())

    def test_generated_plan_path_uses_validated_canonical_basename(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            canonical_plan = workspace.plan_file.with_name("\ufeff plan.json")
            workspace.plan_file.replace(canonical_plan)
            manifest = clid.CollectionExecutor(
                canonical_plan, workspace.output, dry_run=True).run()
            self.assertEqual(manifest["plan_path"], "\ufeff plan.json")
            self.assertEqual(
                clid._portable_relative_path(manifest["plan_path"], "manifest.plan_path"),
                manifest["plan_path"])

    def test_resume_rejects_nonportable_manifest_plan_path_before_product_mutation(self):
        invalid_plan_paths = (
            "", " ", "\u0085\u0085", "plan\\name.json", "plan\x01.json",
            ".", "..", "a//b", "a/",
        ) + tuple(
            f"{letter}:plan.json"
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
        for plan_path in invalid_plan_paths:
            with self.subTest(plan_path=repr(plan_path)), tempfile.TemporaryDirectory() as temporary:
                workspace = Workspace(temporary, 1)
                manifest = clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, dry_run=True).run()
                config = workspace.output / "inputs" / "auxiliary_dataset_config.json"
                sentinel = b"UNCHANGED-BEFORE-RESUME-VALIDATION\n"
                config.write_bytes(sentinel)
                manifest["plan_path"] = plan_path
                clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, manifest)
                with self.assertRaisesRegex(clid.ValidationError, "manifest.plan_path"):
                    clid.CollectionExecutor(
                        workspace.plan_file, workspace.output, dry_run=True).run()
                self.assertEqual(config.read_bytes(), sentinel)

    def test_two_environment_dry_run_has_exact_four_condition_matrix(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary)
            executor = FakeExecutor()
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True, executor=executor).run()
            self.assertEqual(executor.argvs, [])
            conditions = [
                condition for environment in manifest["environments"]
                for condition in environment["conditions"]
            ]
            self.assertEqual(len(conditions), 8)
            self.assertEqual(
                [item["condition_id"] for item in manifest["environments"][0]["conditions"]],
                list(clid.CONDITION_IDS))
            for condition in conditions:
                argv = condition["argv"]
                self.assertEqual(argv[argv.index("--fps") + 1], "10.0")
                self.assertIn("--disable-auto-exposure", argv)
                self.assertEqual(argv[argv.index("--camera-hfov") + 1], "63.0")
                self.assertEqual(argv[argv.index("--camera-vfov") + 1], "46.0")
                self.assertEqual(argv[argv.index("--outer-cone-angle") + 1], "30.0")
                self.assertEqual(argv[argv.index("--rgb-capture-source") + 1], "scene-capture")

    def test_ambient_and_source_command_semantics(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            by_id = {item["condition_id"]: item["argv"] for item in manifest["environments"][0]["conditions"]}
            for condition_id, argv in by_id.items():
                source_on = condition_id.endswith("source_on")
                ambient_on = condition_id.startswith("ambient_on")
                self.assertIn("--enable-flashlight" if source_on else "--disable-flashlight", argv)
                self.assertEqual(float(argv[argv.index("--source-k") + 1]), 0.5 if source_on else 0.0)
                self.assertEqual(float(argv[argv.index("--intensity") + 1]), 500.0 if source_on else 0.0)
                self.assertIn("--scene-light-intensity-scale" if ambient_on else "--disable-scene-lights", argv)

    def test_preview_truth_and_production_raw_fails_before_executor(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            fake = FakeExecutor()
            with self.assertRaises(clid.ValidationError):
                clid.CollectionExecutor(
                    workspace.plan_file, workspace.output,
                    production_raw=True, executor=fake).run()
            self.assertEqual(fake.argvs, [])
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            self.assertEqual(manifest["format_truth"], clid.FORMAT_TRUTH)
            self.assertFalse(manifest["production_raw_backend_verified"])

    def test_production_raw_is_real_requested_mode_with_versioned_policy(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            workspace.plan["capture_mode"] = "production_raw"
            workspace.plan["synthetic_bayer_policy"] = synthetic_bayer_policy()
            workspace.write_plan()
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True,
                production_raw=True).run()
            self.assertEqual(manifest["format_truth"], clid.PRODUCTION_FORMAT_TRUTH)
            self.assertFalse(manifest["production_raw_backend_verified"])
            for condition in manifest["environments"][0]["conditions"]:
                argv = condition["argv"]
                self.assertEqual(argv[argv.index("--rgb-format") + 1], "bayer_rggb16le")
                self.assertEqual(
                    float(argv[argv.index("--synthetic-bayer-fixed-global-gain") + 1]),
                    4096.0)
                self.assertEqual(
                    argv[argv.index("--format-truth") + 1],
                    clid.PRODUCTION_FORMAT_TRUTH)

    def test_production_raw_verified_resume_and_tamper_recovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            workspace.plan["capture_mode"] = "production_raw"
            workspace.plan["synthetic_bayer_policy"] = synthetic_bayer_policy()
            workspace.write_plan()
            first = FakeProductionExecutor()
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True,
                executor=first).run()
            self.assertEqual(manifest["state"], "complete")
            self.assertFalse(manifest["production_raw_backend_verified"])
            self.assertEqual(manifest["camera"]["runtime_readback"]["state"], "observed")
            self.assertEqual(len(first.argvs), 4)
            resumed = FakeProductionExecutor()
            clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True,
                executor=resumed).run()
            self.assertEqual(resumed.argvs, [])
            condition = manifest["environments"][0]["conditions"][1]
            tampered = workspace.output / condition["output_path"] / (
                "frames/raw_bayer/frame_0001.bayer16le")
            tampered.write_bytes(b"tampered")
            recovery = FakeProductionExecutor()
            recovered = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True,
                executor=recovery).run()
            self.assertEqual(len(recovery.argvs), 1)
            self.assertFalse(recovered["production_raw_backend_verified"])

    def test_caller_authored_acceptance_and_sha_cannot_mint_backend_verification(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            workspace.plan["capture_mode"] = "production_raw"
            workspace.plan["synthetic_bayer_policy"] = synthetic_bayer_policy()
            workspace.write_plan()
            record_path = workspace.root / "acceptance.json"
            record_path.write_text("{}", encoding="utf-8")
            digest = clid.sha256_file(record_path)
            for supplied_digest in (digest, "0" * 64):
                with self.assertRaisesRegex(
                        clid.ValidationError, "not an acceptance authority"):
                    clid.CollectionExecutor(
                        workspace.plan_file, workspace.output, production_raw=True,
                        executor=FakeProductionExecutor(),
                        packaged_acceptance_record=record_path,
                        packaged_acceptance_sha256=supplied_digest).run()
            self.assertFalse(workspace.output.exists())

    def test_authority_binds_outputs_evidence_and_keeps_unrepaired_camera_gate_false(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            workspace.plan["capture_mode"] = "production_raw"
            workspace.plan["synthetic_bayer_policy"] = synthetic_bayer_policy()
            workspace.write_plan()
            baseline = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True,
                executor=FakeProductionExecutor()).run()
            audit = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True)
            audit.preflight()
            audit.manifest = baseline
            evidence = workspace.root / "inspector-evidence.json"
            evidence.write_text('{"asymmetric_chart":"observed"}', encoding="utf-8")
            artifact = {
                "path": evidence.name,
                "sha256": clid.sha256_file(evidence),
                "size_bytes": evidence.stat().st_size,
            }
            root_digest = clid.sha256_bytes(
                os.path.realpath(workspace.output).encode("utf-8"))
            output_digest = audit._collection_output_identity()
            identity = {"identity": "test", "sha256": "1" * 64}
            verifier = {
                "identity": "inspector-test", "authority": "test-fixture",
                "tool_sha256": "2" * 64,
            }
            record = {
                "schema_version": "1.0.0",
                "record_type": clid.PACKAGED_ACCEPTANCE_RECORD_TYPE,
                "sequence_run_id": "test-run",
                "accepted_at": "2026-08-09T00:00:00Z",
                "canonical_plan_sha256": audit.plan_digest,
                "canonical_input_digest": audit.canonical_input_digest,
                "source_identity": identity,
                "plugin_identity": identity,
                "build_identity": identity,
                "package_identity": identity,
                "packaged_run_identity": {
                    "run_id": "packaged-test-run", "executable_sha256": "3" * 64,
                    "argv_sha256": "4" * 64,
                },
                "verifier_identity": verifier,
                "acceptance_evidence_manifest": artifact,
                "collection_identity": {
                    "collection_root_sha256": root_digest,
                    "output_manifest_sha256": output_digest,
                },
                "gates": {
                    name: {"accepted": name != "camera_sensor_asset_generated",
                           "artifacts": [artifact]}
                    for name in clid.PACKAGED_ACCEPTANCE_GATES
                },
            }
            record_path = workspace.root / "acceptance.json"
            record_bytes = ("\n  " + json.dumps(
                record, indent=7, separators=(", ", " : ")) + "\n\n").encode("utf-8")
            record_path.write_bytes(record_bytes)
            authority_path = Path(audit._acceptance_authority_path())
            authority = {
                "schema_version": "1.0.0",
                "authority_type": clid.PACKAGED_ACCEPTANCE_AUTHORITY_TYPE,
                "issued_at": "2026-08-09T00:01:00Z",
                "collection_root_sha256": root_digest,
                "acceptance_record_sha256": clid.sha256_file(record_path),
                "canonical_plan_sha256": audit.plan_digest,
                "canonical_input_digest": audit.canonical_input_digest,
                "collection_output_identity": output_digest,
                "verifier_identity": verifier,
            }
            authority_path.write_text(json.dumps(authority), encoding="utf-8")
            authority_path.chmod(0o600)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True,
                executor=FakeProductionExecutor(),
                packaged_acceptance_record=record_path,
                packaged_acceptance_authority=authority_path).run()
            self.assertFalse(manifest["production_raw_backend_verified"])
            self.assertEqual(manifest["external_packaged_acceptance"]["state"], "pending")
            self.assertEqual(
                (workspace.output / "inputs" / "packaged_raw_acceptance.json").read_bytes(),
                record_bytes)

            record["gates"]["camera_sensor_asset_generated"]["accepted"] = True
            with self.assertRaisesRegex(clid.ValidationError, "must remain false"):
                clid.validate_packaged_acceptance_record(
                    record, "test-run", audit.plan_digest)

    def test_verified_acceptance_resume_revalidates_exact_bytes_authority_evidence_and_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            workspace.plan["capture_mode"] = "production_raw"
            workspace.plan["synthetic_bayer_policy"] = synthetic_bayer_policy()
            workspace.write_plan()
            baseline = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True,
                executor=FakeProductionExecutor()).run()
            audit = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True).preflight()
            audit.manifest = baseline
            evidence = workspace.root / "resume-evidence.json"
            evidence.write_text('{  "verified" : true }\n', encoding="utf-8")
            artifact = {
                "path": evidence.name,
                "sha256": clid.sha256_file(evidence),
                "size_bytes": evidence.stat().st_size,
            }
            root_digest = clid.sha256_bytes(
                os.path.realpath(workspace.output).encode("utf-8"))
            output_digest = audit._collection_output_identity()
            identity = {"identity": "resume-test", "sha256": "1" * 64}
            verifier = {
                "identity": "inspector-resume-test", "authority": "test-fixture",
                "tool_sha256": "2" * 64,
            }
            record = {
                "schema_version": "1.0.0",
                "record_type": clid.PACKAGED_ACCEPTANCE_RECORD_TYPE,
                "sequence_run_id": "test-run",
                "accepted_at": "2026-08-09T00:00:00Z",
                "canonical_plan_sha256": audit.plan_digest,
                "canonical_input_digest": audit.canonical_input_digest,
                "source_identity": identity,
                "plugin_identity": identity,
                "build_identity": identity,
                "package_identity": identity,
                "packaged_run_identity": {
                    "run_id": "packaged-resume-test", "executable_sha256": "3" * 64,
                    "argv_sha256": "4" * 64,
                },
                "verifier_identity": verifier,
                "acceptance_evidence_manifest": artifact,
                "collection_identity": {
                    "collection_root_sha256": root_digest,
                    "output_manifest_sha256": output_digest,
                },
                "gates": {
                    name: {"accepted": True, "artifacts": [artifact]}
                    for name in clid.PACKAGED_ACCEPTANCE_GATES
                },
            }
            record_path = workspace.root / "acceptance-resume.json"
            record_bytes = ("\n" + json.dumps(
                record, indent=5, separators=(", ", " : ")) + "\n\n").encode("utf-8")
            record_path.write_bytes(record_bytes)
            authority_path = Path(audit._acceptance_authority_path())
            authority = {
                "schema_version": "1.0.0",
                "authority_type": clid.PACKAGED_ACCEPTANCE_AUTHORITY_TYPE,
                "issued_at": "2026-08-09T00:01:00Z",
                "collection_root_sha256": root_digest,
                "acceptance_record_sha256": clid.sha256_bytes(record_bytes),
                "canonical_plan_sha256": audit.plan_digest,
                "canonical_input_digest": audit.canonical_input_digest,
                "collection_output_identity": output_digest,
                "verifier_identity": verifier,
            }
            authority_path.write_text(json.dumps(authority), encoding="utf-8")
            authority_path.chmod(0o600)

            strict_validator = clid.validate_packaged_acceptance_record

            def validate_fixture(value, sequence_run_id, plan_sha256=None):
                closed_gate = copy.deepcopy(value)
                closed_gate["gates"]["camera_sensor_asset_generated"]["accepted"] = False
                strict_validator(closed_gate, sequence_run_id, plan_sha256)
                return value

            with mock.patch.object(
                    clid, "validate_packaged_acceptance_record", side_effect=validate_fixture):
                accepted = clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, production_raw=True,
                    executor=FakeProductionExecutor(),
                    packaged_acceptance_record=record_path,
                    packaged_acceptance_authority=authority_path).run()
                self.assertTrue(accepted["production_raw_backend_verified"])
                stored_record = workspace.output / accepted[
                    "external_packaged_acceptance"]["path"]
                self.assertEqual(stored_record.read_bytes(), record_bytes)
                self.assertEqual(
                    accepted["external_packaged_acceptance"]["sha256"],
                    clid.sha256_bytes(record_bytes))

                resumed_executor = FakeProductionExecutor()
                resumed = clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, production_raw=True,
                    executor=resumed_executor).run()
                self.assertTrue(resumed["production_raw_backend_verified"])
                self.assertEqual(resumed_executor.argvs, [])

                original_evidence = evidence.read_bytes()
                evidence.write_bytes(b"tampered evidence")
                with self.assertRaisesRegex(clid.ValidationError, "evidence artifact"):
                    clid.CollectionExecutor(
                        workspace.plan_file, workspace.output, production_raw=True).run()
                evidence.write_bytes(original_evidence)

                condition = accepted["environments"][0]["conditions"][0]
                output_artifact = workspace.output / condition["output_path"] / (
                    "frames/raw_bayer/frame_0000.bayer16le")
                original_output = output_artifact.read_bytes()
                output_artifact.write_bytes(b"tampered output")
                with self.assertRaisesRegex(clid.ValidationError, "output/evidence identity"):
                    clid.CollectionExecutor(
                        workspace.plan_file, workspace.output, production_raw=True).run()
                output_artifact.write_bytes(original_output)

                original_authority = authority_path.read_bytes()
                authority_path.write_bytes(b"{}")
                with self.assertRaisesRegex(clid.ValidationError, "authority"):
                    clid.CollectionExecutor(
                        workspace.plan_file, workspace.output, production_raw=True).run()
                authority_path.write_bytes(original_authority)
                authority_path.chmod(0o600)

    def test_complete_checksum_valid_resume_skips_and_tamper_reruns_one(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            first = FakeExecutor()
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, executor=first).run()
            self.assertEqual(manifest["state"], "complete")
            self.assertEqual(len(first.argvs), 4)
            second = FakeExecutor()
            clid.CollectionExecutor(workspace.plan_file, workspace.output, executor=second).run()
            self.assertEqual(second.argvs, [])
            condition = manifest["environments"][0]["conditions"][2]
            tampered = workspace.output / condition["output_path"] / "frames/rgb/frame_0000.png"
            tampered.write_bytes(b"tampered")
            third = FakeExecutor()
            clid.CollectionExecutor(workspace.plan_file, workspace.output, executor=third).run()
            self.assertEqual(len(third.argvs), 1)
            self.assertEqual(third.argvs[0][third.argvs[0].index("--condition-id") + 1], condition["condition_id"])

    def test_missing_artifact_reruns_only_condition(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, executor=FakeExecutor()).run()
            condition = manifest["environments"][0]["conditions"][0]
            missing = workspace.output / condition["output_path"] / condition["artifacts"][0]["path"]
            missing.unlink()
            fake = FakeExecutor()
            clid.CollectionExecutor(workspace.plan_file, workspace.output, executor=fake).run()
            self.assertEqual(len(fake.argvs), 1)

    def test_stale_running_is_interrupted_then_resumed(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            manifest["environments"][0]["conditions"][0]["state"] = "running"
            clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, manifest)
            resumed = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, executor=FakeExecutor()).run()
            diagnostic = resumed["environments"][0]["conditions"][0]["diagnostics"]
            self.assertTrue(any("stale running" in item for item in diagnostic))
            self.assertEqual(resumed["state"], "complete")

    def test_attempt_exhaustion_does_not_relaunch(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            failing = FakeExecutor(fail=True)
            first = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, max_attempts=1, executor=failing).run()
            self.assertEqual(first["state"], "failed")
            self.assertEqual(len(failing.argvs), 4)
            again = FakeExecutor()
            clid.CollectionExecutor(
                workspace.plan_file, workspace.output, max_attempts=1, executor=again).run()
            self.assertEqual(again.argvs, [])

    def test_transient_failure_retries_only_failed_condition(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            delegate = FakeExecutor()
            calls = []
            def transient(argv):
                calls.append(argv)
                if len(calls) == 1:
                    return 7
                return delegate(argv)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, max_attempts=2, executor=transient).run()
            self.assertEqual(manifest["state"], "complete")
            self.assertEqual(len(calls), 5)
            self.assertEqual(
                calls[0][calls[0].index("--condition-id") + 1],
                calls[1][calls[1].index("--condition-id") + 1])

    def test_equal_count_and_pose_hashes_are_enforced(self):
        for fake in (FakeExecutor(wrong_count=True), FakeExecutor(wrong_poses=True)):
            with self.subTest(fake=fake.__dict__), tempfile.TemporaryDirectory() as temporary:
                workspace = Workspace(temporary, 1)
                manifest = clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, max_attempts=1, executor=fake).run()
                self.assertEqual(manifest["state"], "failed")
                self.assertTrue(any(
                    condition["verification_state"] == "failed"
                    for condition in manifest["environments"][0]["conditions"]))

    def test_missing_observed_pose_evidence_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, max_attempts=1,
                executor=FakeExecutor(missing_pose_evidence=True)).run()
            self.assertEqual(manifest["state"], "failed")
            self.assertEqual(
                manifest["environments"][0]["conditions"][0]["runtime_readback"]["state"],
                "pending")

    def test_replay_metadata_strict_version_evidence_nonce_and_pose_validation(self):
        mutations = {
            "unsupported_version": lambda value: value.update({"schema_version": "999.0.0"}),
            "missing_evidence_field": lambda value: value["observed_pose_evidence"].pop("poses"),
            "extra_evidence_field": lambda value: value["observed_pose_evidence"].update(
                {"claimed": True}),
            "wrong_nonce": lambda value: value["collection_provenance"].update(
                {"attempt_nonce": "f" * 64}),
            "forged_requested_hashes": lambda value: value["observed_pose_evidence"]["poses"][0][
                "camera_location"].update({"X": 999.0}),
        }
        for name, mutation in mutations.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                workspace = Workspace(temporary, 1)
                fake = MutatingExecutor(mutation)
                manifest = clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, max_attempts=1,
                    executor=fake).run()
                self.assertEqual(manifest["state"], "failed")
                self.assertEqual(
                    manifest["environments"][0]["conditions"][0]["verification_state"],
                    "failed")

    def test_forged_complete_manifest_with_arbitrary_pngs_cannot_skip_executor(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            poses = [clid.canonical_pose(sample["camera"]) for sample in recorded_path()["samples"]]
            for condition in manifest["environments"][0]["conditions"]:
                condition_dir = workspace.output / condition["output_path"]
                frames = condition_dir / "frames" / "rgb"
                frames.mkdir(parents=True)
                for index in range(3):
                    (frames / f"frame_{index:04d}.png").write_bytes(b"forged-png")
                nonce = "1" * 64
                metadata = {
                    "schema_version": "1.0.0", "render": {"frame_count": 3},
                    "collection_provenance": {
                        "sequence_run_id": workspace.plan["sequence_run_id"],
                        "condition_id": condition["condition_id"],
                        "ambient_state": condition["ambient_state"],
                        "source_state": condition["source_state"],
                        "source_k": condition["source_k"],
                        "calibrated_reference_intensity": condition[
                            "calibrated_reference_intensity"],
                        "exposure_contract_intent": condition["exposure_contract_intent"],
                        "camera_intent": condition["camera_intent"],
                        "cone_intent": condition["cone_intent"],
                        "format_truth": condition["format_truth"],
                        "plan_digest": manifest["plan_sha256"],
                        "input_digest": condition["input_digest"],
                        "attempt_nonce": nonce,
                    },
                    "observed_pose_evidence": {
                        "state": "verified", "source": "runtime_world_transform_readback",
                        "pose_hashes": condition["pose_hashes"], "poses": poses,
                    },
                }
                (condition_dir / "metadata.json").write_text(json.dumps(metadata))
                artifacts = clid.artifact_records(condition_dir)
                condition.update({
                    "state": "complete", "verification_state": "verified",
                    "frame_count": 3, "observed_pose_hashes": condition["pose_hashes"],
                    "attempt_nonce": nonce,
                    "runtime_readback": {"state": "observed", "evidence": {
                        "path": "metadata.json",
                        "sha256": clid.sha256_file(condition_dir / "metadata.json"),
                        "source": "runtime_world_transform_readback",
                        "attempt_nonce": nonce,
                    }},
                    "artifacts": artifacts,
                })
            manifest["environments"][0]["state"] = "complete"
            manifest["state"] = "complete"
            clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, manifest)
            fake = FakeExecutor()
            resumed = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, executor=fake).run()
            self.assertEqual(resumed["state"], "complete")
            self.assertEqual(len(fake.argvs), 4)

    def test_invalid_manifest_rejection_preserves_generated_config_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            config = workspace.output / "inputs" / "auxiliary_dataset_config.json"
            sentinel = b"SENTINEL-DATASET-CONFIG\n"
            config.write_bytes(sentinel)
            manifest["unexpected"] = True
            clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, manifest)
            with self.assertRaises(clid.ValidationError):
                clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, executor=FakeExecutor()).run()
            self.assertEqual(config.read_bytes(), sentinel)

    def test_injected_fifth_condition_is_rejected_and_never_executed(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            injected = copy.deepcopy(manifest["environments"][0]["conditions"][0])
            injected["condition_id"] = "not_canonical"
            injected["argv"] = ["/usr/bin/printf", "UNTRUSTED_MANIFEST_ARGV"]
            manifest["environments"][0]["conditions"].append(injected)
            clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, manifest)
            fake = FakeExecutor()
            with self.assertRaises(clid.ValidationError):
                clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, executor=fake).run()
            self.assertEqual(fake.argvs, [])

    def test_stored_argv_is_provenance_and_is_canonically_rebuilt(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            manifest["environments"][0]["conditions"][0]["argv"] = [
                "/usr/bin/printf", "UNTRUSTED_MANIFEST_ARGV"]
            clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, manifest)
            fake = FakeExecutor()
            clid.CollectionExecutor(
                workspace.plan_file, workspace.output, executor=fake).run()
            self.assertNotEqual(fake.argvs[0][0], "/usr/bin/printf")
            self.assertNotIn("UNTRUSTED_MANIFEST_ARGV", fake.argvs[0])

    def test_duplicate_missing_unknown_and_malformed_manifest_fields_are_rejected(self):
        mutations = []
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            base = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            duplicate = copy.deepcopy(base)
            duplicate["environments"][0]["conditions"][1]["condition_id"] = (
                duplicate["environments"][0]["conditions"][0]["condition_id"])
            mutations.append(duplicate)
            missing = copy.deepcopy(base)
            missing["environments"][0]["conditions"].pop()
            mutations.append(missing)
            unknown = copy.deepcopy(base)
            unknown["unexpected"] = True
            mutations.append(unknown)
            malformed = copy.deepcopy(base)
            malformed["environments"] = "not-an-array"
            mutations.append(malformed)
            complete_without_verified = copy.deepcopy(base)
            complete_without_verified["environments"][0]["conditions"][0]["state"] = "complete"
            mutations.append(complete_without_verified)
            verified_without_complete = copy.deepcopy(base)
            mixed_condition = verified_without_complete["environments"][0]["conditions"][0]
            mixed_condition.update({
                "verification_state": "verified",
                "observed_pose_hashes": mixed_condition["pose_hashes"],
                "runtime_readback": {"state": "observed", "evidence": {}},
            })
            mutations.append(verified_without_complete)
            for index, manifest in enumerate(mutations):
                with self.subTest(index=index):
                    clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, manifest)
                    with self.assertRaises(clid.ValidationError):
                        clid.CollectionExecutor(
                            workspace.plan_file, workspace.output, dry_run=True).run()

    def test_manifest_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            clid.CollectionExecutor(workspace.plan_file, workspace.output, dry_run=True).run()
            manifest_path = workspace.output / clid.MANIFEST_FILE
            saved = workspace.root / "saved-manifest.json"
            saved.write_bytes(manifest_path.read_bytes())
            manifest_path.unlink()
            manifest_path.symlink_to(saved)
            with self.assertRaises(clid.ValidationError):
                clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, dry_run=True).run()

    def test_tamper_recovery_has_fresh_bounded_budget_after_max_attempt_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            successful = FakeExecutor()
            calls = []
            def exhaust_then_succeed(argv):
                calls.append(argv)
                if len(calls) < 3:
                    return 7
                return successful(argv)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, max_attempts=3,
                executor=exhaust_then_succeed).run()
            condition = manifest["environments"][0]["conditions"][0]
            self.assertEqual(condition["attempt_count"], 3)
            frame = workspace.output / condition["output_path"] / "frames/rgb/frame_0000.png"
            frame.write_bytes(b"tampered")
            repair = FakeExecutor()
            repaired = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, max_attempts=3, executor=repair).run()
            repaired_condition = repaired["environments"][0]["conditions"][0]
            self.assertEqual(len(repair.argvs), 1)
            self.assertEqual(repaired_condition["attempt_count"], 4)
            self.assertEqual(repaired_condition["retry_attempt_count"], 1)
            self.assertEqual(repaired_condition["tamper_recovery_count"], 1)

    def test_manifest_records_effective_integer_optics_and_pending_readback(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            camera = manifest["camera"]
            self.assertEqual((camera["intended_width"], camera["intended_height"]), (1282, 888))
            self.assertAlmostEqual(camera["expected_effective_vfov_degrees"], 45.99927179005878)
            self.assertEqual(camera["runtime_readback"], {"state": "pending", "evidence": None})

    def test_default_production_argv_uses_canonical_even_geometry_at_executor_boundary(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            workspace.plan["capture_mode"] = "production_raw"
            workspace.plan["synthetic_bayer_policy"] = synthetic_bayer_policy()
            workspace.write_plan()
            fake = FakeProductionExecutor()
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, production_raw=True,
                executor=fake).run()
            self.assertEqual(manifest["state"], "complete")
            self.assertEqual(len(fake.argvs), 4)
            for argv in fake.argvs:
                self.assertEqual(argv[argv.index("--width") + 1], "1282")
                self.assertEqual(argv[argv.index("--height") + 1], "888")

    def test_resume_rejects_backend_verified_before_complete_or_external_acceptance(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            manifest["production_raw_backend_verified"] = True
            manifest["format_truth"] = clid.PRODUCTION_FORMAT_TRUTH
            manifest["state"] = "running"
            with self.assertRaises(clid.ValidationError):
                clid.validate_sequence_manifest(
                    manifest, workspace.plan, clid.sha256_file(workspace.plan_file),
                    {"plan_path": "plan.json"} | {
                        env["environment_id"]: {
                            "hashes": {"path_sha256": clid.sha256_file(
                                workspace.root / env["path_file"]), "config_sha256": None}}
                        for env in workspace.plan["environments"]})

    def test_sequence_schema_and_runtime_exact_condition_parity(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is not installed; runtime validation remains dependency-free")
        schema = json.loads((ROOT / "docs/schemas/sequence_runs.schema.json").read_text())
        jsonschema.Draft202012Validator.check_schema(schema)
        validator = jsonschema.Draft202012Validator(schema)
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            manifest = clid.CollectionExecutor(
                workspace.plan_file, workspace.output, dry_run=True).run()
            self.assertEqual(list(validator.iter_errors(manifest)), [])
            duplicate = copy.deepcopy(manifest)
            duplicate["environments"][0]["conditions"][1] = copy.deepcopy(
                duplicate["environments"][0]["conditions"][0])
            self.assertTrue(list(validator.iter_errors(duplicate)))
            clid.atomic_write_json(workspace.output / clid.MANIFEST_FILE, duplicate)
            with self.assertRaises(clid.ValidationError):
                clid.CollectionExecutor(
                    workspace.plan_file, workspace.output, dry_run=True).run()

    def test_atomic_manifest_fault_leaves_previous_document(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "manifest.json"
            clid.atomic_write_json(path, {"state": "old"})
            def fail_replace(source, destination):
                raise OSError("injected replace fault")
            with self.assertRaises(OSError):
                clid.atomic_write_json(path, {"state": "new"}, replace=fail_replace)
            self.assertEqual(json.loads(path.read_text()), {"state": "old"})
            self.assertEqual(list(Path(temporary).glob("*.tmp")), [])

    def test_wrong_owner_symlink_and_broad_root_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            workspace.output.mkdir()
            (workspace.output / clid.OWNER_MARKER).write_text(json.dumps({"owner": "other"}))
            with self.assertRaises(clid.ValidationError):
                clid.CollectionExecutor(workspace.plan_file, workspace.output, dry_run=True).run()
            symlink = Path(temporary) / "linked-output"
            target = Path(temporary) / "target-output"
            target.mkdir()
            symlink.symlink_to(target, target_is_directory=True)
            with self.assertRaises(clid.ValidationError):
                clid.CollectionExecutor(workspace.plan_file, symlink, dry_run=True).run()
        with self.assertRaises(clid.ValidationError):
            clid.validate_collection_root("/")

    def test_cli_construction_and_metadata_provenance_surface(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Workspace(temporary, 1)
            result = subprocess.run(
                [sys.executable, ROOT / "tools/spear-run", "collect", workspace.plan_file,
                 "--output-dir", workspace.output, "--dry-run"],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            commands = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("[")]
            self.assertEqual(len(commands), 4)
            for argv in commands:
                for flag in ("--sequence-run-id", "--condition-id", "--ambient-state",
                             "--source-state", "--source-k", "--calibrated-reference-intensity",
                             "--exposure-contract-intent", "--format-truth", "--plan-digest",
                             "--input-digest"):
                    self.assertIn(flag, argv)

    def test_production_raw_cli_returns_nonzero_when_packaged_acceptance_is_false(self):
        manifest = {"state": "complete", "production_raw_backend_verified": False}
        with mock.patch.object(clid.CollectionExecutor, "run", return_value=manifest), \
                mock.patch("sys.stderr", new_callable=lambda: __import__("io").StringIO()) as stderr:
            code = clid.main([
                "plan.json", "--output-dir", "output", "--production-raw"])

        self.assertEqual(code, 1)
        self.assertIn("production raw output is not accepted", stderr.getvalue())

    def test_production_raw_cli_returns_zero_only_when_packaged_acceptance_is_verified(self):
        manifest = {"state": "complete", "production_raw_backend_verified": True}
        with mock.patch.object(clid.CollectionExecutor, "run", return_value=manifest):
            code = clid.main([
                "plan.json", "--output-dir", "output", "--production-raw"])

        self.assertEqual(code, 0)


class CLIDInspectorTests(unittest.TestCase):
    def _production_workspace(self, temporary):
        workspace = Workspace(temporary, 1)
        workspace.plan["capture_mode"] = "production_raw"
        workspace.plan["synthetic_bayer_policy"] = synthetic_bayer_policy()
        workspace.write_plan()
        manifest = clid.CollectionExecutor(
            workspace.plan_file, workspace.output, production_raw=True,
            executor=FakeProductionExecutor()).run()
        self.assertEqual(manifest["state"], "complete")
        return workspace

    def _standalone_capture(self, temporary):
        workspace = self._production_workspace(temporary)
        manifest = json.loads((workspace.output / clid.MANIFEST_FILE).read_text())
        condition = manifest["environments"][0]["conditions"][0]
        capture = (workspace.output / condition["output_path"]).resolve()
        metadata_path = capture / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        first_artifact = metadata["production_raw"]["frame_evidence"][0]["raw_artifact"]
        metadata["render"]["width"] = first_artifact["width"]
        metadata["render"]["height"] = first_artifact["height"]
        for field in (
                "sequence_run_id", "condition_id", "ambient_state", "source_state",
                "source_k", "calibrated_reference_intensity", "exposure_contract_intent",
                "plan_digest", "input_digest", "attempt_nonce"):
            metadata["collection_provenance"][field] = None
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        (capture / ".spear-recorded-path-output.json").write_text(json.dumps({
            "owner": "spear.render-recorded-path.v1",
            "output_realpath": str(capture),
            "threat_model": "Cooperating SPEAR render-process ownership marker.",
        }), encoding="utf-8")
        return workspace, capture

    def test_inspector_generates_json_safe_report_and_contained_previews(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace = self._production_workspace(temporary)
            output = workspace.root / "inspection"
            report = inspector.run(workspace.output, output, plan=workspace.plan_file)
            self.assertEqual(report["verdict"], "fail")
            self.assertTrue(report["canonical_evidence_verified"])
            self.assertFalse(report["external_acceptance_verified"])
            self.assertFalse(report["orientation_observed"])
            json.loads((output / "report.json").read_text())
            previews = list(output.glob("*.pgm")) + list(output.glob("*.ppm"))
            self.assertEqual(len(previews), 12)
            self.assertTrue(all(path.parent == output for path in previews))

    def test_standalone_inspector_generates_all_previews_without_manifest(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            _, capture = self._standalone_capture(temporary)
            output = Path(temporary) / "standalone-inspection"
            before = {
                path.relative_to(capture).as_posix(): clid.sha256_file(path)
                for path in capture.rglob("*") if path.is_file()
            }
            report = inspector.run(capture, output, standalone=True)
            after = {
                path.relative_to(capture).as_posix(): clid.sha256_file(path)
                for path in capture.rglob("*") if path.is_file()
            }

            self.assertEqual(report["verdict"], "pass")
            self.assertEqual(report["mode"], "standalone")
            self.assertIsNone(report["manifest"])
            self.assertTrue(report["render_owner_verified"])
            self.assertEqual(before, after)
            self.assertFalse((capture / clid.MANIFEST_FILE).exists())
            self.assertEqual(len(list(output.glob("*.pgm"))), 3)
            self.assertEqual(len(list(output.glob("*.ppm"))), 6)
            self.assertEqual(report["frames"][0]["runtime_readback_count"], 36)
            self.assertTrue((output / "index.html").is_file())
            self.assertEqual(json.loads((output / "report.json").read_text()), report)

    def test_standalone_inspector_supports_optional_fp16_preview(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            _, capture = self._standalone_capture(temporary)
            scene = Path(temporary) / "scene.npy"
            np = __import__("numpy")
            np.save(scene, np.ones((2, 2, 4), dtype=np.float16))
            output = Path(temporary) / "inspection"
            report = inspector.run(
                capture, output, scene_color_fp16=scene, standalone=True)
            self.assertEqual(report["scene_color_fp16"]["shape"], [2, 2, 4])
            self.assertTrue(any(path.name.endswith("fp16.ppm") for path in output.iterdir()))

    def test_standalone_provenance_is_null_by_default_but_can_be_exactly_scoped(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            _, capture = self._standalone_capture(temporary)
            metadata_path = capture / "metadata.json"
            metadata = json.loads(metadata_path.read_text())
            metadata["collection_provenance"]["source_k"] = 1.0
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaises(clid.ValidationError):
                inspector.validate_standalone_capture(capture)
            accepted = inspector.validate_standalone_capture(
                capture, expected_provenance={"source_k": 1.0})
            self.assertEqual(accepted["collection_provenance"]["source_k"], 1.0)

    def test_standalone_digest_bound_path_pose_hashes_must_match(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace, capture = self._standalone_capture(temporary)
            path_file = workspace.root / workspace.plan["environments"][0]["path_file"]
            digest = clid.sha256_file(path_file)
            metadata_path = capture / "metadata.json"
            metadata = json.loads(metadata_path.read_text())
            metadata["path_file"] = str(path_file.resolve())
            metadata["collection_provenance"]["input_digest"] = digest
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            accepted = inspector.validate_standalone_capture(
                capture, expected_provenance={"input_digest": digest})
            self.assertEqual(accepted["observed_pose_evidence"]["pose_hashes"],
                             clid.pose_hashes_for_path(clid.read_recorded_path(path_file)))

            wrong_pose = copy.deepcopy(metadata["observed_pose_evidence"]["poses"][0])
            wrong_pose["camera_location"]["X"] += 10.0
            metadata["observed_pose_evidence"]["poses"][0] = wrong_pose
            metadata["observed_pose_evidence"]["pose_hashes"][0] = clid.pose_hash(wrong_pose)
            frame = metadata["production_raw"]["frame_evidence"][0]
            frame["pose_light_runtime_readback"]["camera"]["actual_world_transform"] = runtime_transform()
            frame["pose_light_runtime_readback"]["camera"]["actual_world_transform"][
                "location"]["actual"]["x"] = wrong_pose["camera_location"]["X"]
            sidecar = capture / (frame["raw_artifact"]["path"] + ".json")
            sidecar.write_text(json.dumps(frame), encoding="utf-8")
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaisesRegex(clid.ValidationError, "digest-bound recorded path"):
                inspector.validate_standalone_capture(
                    capture, expected_provenance={"input_digest": digest})

    def test_standalone_inspector_accepts_padded_gpu_staging_extents(self):
        inspector = load_inspector_module()
        for name, padded_value in (
                ("row_pitch_bytes", 24), ("mapped_buffer_height", 3)):
            with self.subTest(padded_extent=name), tempfile.TemporaryDirectory() as temporary:
                _, capture = self._standalone_capture(temporary)
                metadata_path = capture / "metadata.json"
                metadata = json.loads(metadata_path.read_text())
                frame = metadata["production_raw"]["frame_evidence"][0]
                frame["capture_runtime_evidence"]["readbacks"][name]["actual"] = padded_value
                metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
                sidecar = capture / (frame["raw_artifact"]["path"] + ".json")
                sidecar.write_text(json.dumps(frame), encoding="utf-8")

                output = Path(temporary) / "padded-inspection"
                report = inspector.run(capture, output, standalone=True)

                self.assertEqual(report["verdict"], "pass")
                self.assertTrue((output / "report.json").is_file())

    def test_standalone_tampering_fails_closed_before_output(self):
        inspector = load_inspector_module()

        def forge_observed_pose(capture, metadata):
            pose = {
                "camera_location": {"X": 999.0, "Y": 999.0, "Z": 999.0},
                "camera_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0}}
            evidence = metadata["observed_pose_evidence"]
            evidence["poses"][0] = pose
            evidence["pose_hashes"][0] = clid.pose_hash(pose)

        mutations = {
            "owner": lambda capture, metadata: (
                capture / ".spear-recorded-path-output.json").write_text(
                    json.dumps({"owner": "other", "output_realpath": str(capture),
                                "threat_model": "test"}), encoding="utf-8"),
            "raw bytes": lambda capture, metadata: (
                capture / "frames/raw_bayer/frame_0000.bayer16le").write_bytes(b"tamper"),
            "sidecar": lambda capture, metadata: (
                capture / "frames/raw_bayer/frame_0000.bayer16le.json").write_text(
                    "{}", encoding="utf-8"),
            "endianness": lambda capture, metadata: metadata["production_raw"][
                "policy"].__setitem__("byte_order", "big_endian"),
            "provenance": lambda capture, metadata: metadata[
                "collection_provenance"].__setitem__("format_truth", "unknown"),
            "getter method": lambda capture, metadata: metadata["production_raw"][
                "frame_evidence"][0]["capture_runtime_evidence"]["readbacks"][
                    "width"].__setitem__("method", "GetUntrustedWidth"),
            "getter actual": lambda capture, metadata: metadata["production_raw"][
                "frame_evidence"][0]["capture_runtime_evidence"]["readbacks"][
                    "buffering_mode"].__setitem__("actual", "ForgedMode"),
            "getter type": lambda capture, metadata: metadata["production_raw"][
                "frame_evidence"][0]["capture_runtime_evidence"]["readbacks"][
                    "width"].__setitem__("actual", 2.0),
            "synchronized identity": lambda capture, metadata: metadata[
                "production_raw"]["frame_evidence"][0][
                    "synchronized_component_capture_identities"][0][
                        "capture_transaction_identity"].__setitem__("actual", 999),
            "synchronized identity method": lambda capture, metadata: metadata[
                "production_raw"]["frame_evidence"][0][
                    "synchronized_component_capture_identities"][0][
                        "capture_transaction_identity"].__setitem__("method", "ForgedGetter"),
            "runtime transform method": lambda capture, metadata: metadata[
                "production_raw"]["frame_evidence"][0]["pose_light_runtime_readback"][
                    "camera"]["actual_world_transform"]["location"].__setitem__(
                        "method", "ForgedGetter"),
            "pose runtime join": forge_observed_pose,
            "collection claim": lambda capture, metadata: metadata[
                "collection_provenance"].__setitem__("sequence_run_id", "forged-collection"),
            "package claim": lambda capture, metadata: metadata.__setitem__(
                "external_packaged_acceptance", {"state": "verified"}),
            "render geometry": lambda capture, metadata: metadata[
                "render"].__setitem__("width", 4),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temporary:
                _, capture = self._standalone_capture(temporary)
                metadata_path = capture / "metadata.json"
                metadata = json.loads(metadata_path.read_text())
                mutate(capture, metadata)
                if label not in {"owner", "raw bytes", "sidecar"}:
                    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
                    for frame in metadata["production_raw"]["frame_evidence"]:
                        sidecar = capture / (frame["raw_artifact"]["path"] + ".json")
                        sidecar.write_text(json.dumps(frame), encoding="utf-8")
                output = Path(temporary) / "must-not-exist"
                with self.assertRaises((ValueError, clid.ValidationError)):
                    inspector.run(capture, output, standalone=True)
                self.assertFalse(output.exists())

    def test_standalone_rejects_output_inside_capture_and_plan(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace, capture = self._standalone_capture(temporary)
            with self.assertRaisesRegex(ValueError, "outside the capture root"):
                inspector.run(capture, capture / "inspection", standalone=True)
            with self.assertRaisesRegex(ValueError, "collection mode"):
                inspector.run(
                    capture, Path(temporary) / "inspection", plan=workspace.plan_file,
                    standalone=True)

    def test_inspector_help_documents_exact_attempt4_standalone_command(self):
        script = ROOT / "examples/flashlight/inspect_clid_capture.py"
        result = subprocess.run(
            [sys.executable, script, "--help"], text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            env={**os.environ, "PYTHONPATH": f"python:examples/flashlight"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--standalone", result.stdout)
        self.assertIn("20260904T165815Z-shared-transaction-attempt4", result.stdout)

    def test_inspector_rejects_hash_tamper_before_creating_output(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace = self._production_workspace(temporary)
            manifest = json.loads((workspace.output / clid.MANIFEST_FILE).read_text())
            condition = manifest["environments"][0]["conditions"][0]
            raw = workspace.output / condition["output_path"] / "frames/raw_bayer/frame_0000.bayer16le"
            raw.write_bytes(b"tampered")
            output = workspace.root / "must-not-exist"
            with self.assertRaises(clid.ValidationError):
                inspector.run(workspace.output, output, plan=workspace.plan_file)
            self.assertFalse(output.exists())

    def test_inspector_malformed_manifest_fails_closed_without_preview_writes(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace = self._production_workspace(temporary)
            manifest_path = workspace.output / clid.MANIFEST_FILE
            manifest = json.loads(manifest_path.read_text())
            manifest["environments"] = {"environment_id": "../escaped"}
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            output = workspace.root / "inspection"
            self.assertEqual(inspector.main([
                str(workspace.output), "--output", str(output),
                "--plan", str(workspace.plan_file)]), 2)
            self.assertFalse(output.exists())
            self.assertFalse((workspace.root / "escaped_env").exists())

    def test_inspector_rejects_traversing_preview_identifiers(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary).resolve()
            with self.assertRaisesRegex(ValueError, "path-safe"):
                inspector.preview_path(output, "../escaped", "ambient_on_source_on", "bayer.pgm")
            self.assertEqual(list(output.iterdir()), [])

    def test_inspector_rejects_default_output_symlink_without_external_writes(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace = self._production_workspace(temporary)
            external = workspace.root / "external-default-output"
            external.mkdir()
            (workspace.output / "clid_inspection").symlink_to(
                external, target_is_directory=True)
            self.assertEqual(inspector.main([
                str(workspace.output), "--plan", str(workspace.plan_file)]), 2)
            self.assertEqual(list(external.iterdir()), [])

    def test_inspector_rejects_explicit_output_symlink_without_external_writes(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace = self._production_workspace(temporary)
            external = workspace.root / "external-explicit-output"
            external.mkdir()
            output = workspace.root / "inspection-link"
            output.symlink_to(external, target_is_directory=True)
            self.assertEqual(inspector.main([
                str(workspace.output), "--output", str(output),
                "--plan", str(workspace.plan_file)]), 2)
            self.assertEqual(list(external.iterdir()), [])

    def test_inspector_rejects_symlinked_output_parent_without_external_writes(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace = self._production_workspace(temporary)
            external = workspace.root / "external-output-parent"
            external.mkdir()
            parent = workspace.root / "inspection-parent-link"
            parent.symlink_to(external, target_is_directory=True)
            output = parent / "dashboard"
            self.assertEqual(inspector.main([
                str(workspace.output), "--output", str(output),
                "--plan", str(workspace.plan_file)]), 2)
            self.assertEqual(list(external.iterdir()), [])

    def test_inspector_rejects_symlinked_collection_root_without_external_writes(self):
        inspector = load_inspector_module()
        with tempfile.TemporaryDirectory() as temporary:
            workspace = self._production_workspace(temporary)
            collection_alias = workspace.root / "collection-link"
            collection_alias.symlink_to(workspace.output, target_is_directory=True)
            output = workspace.root / "must-not-exist"
            self.assertEqual(inspector.main([
                str(collection_alias), "--output", str(output),
                "--plan", str(workspace.plan_file)]), 2)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
