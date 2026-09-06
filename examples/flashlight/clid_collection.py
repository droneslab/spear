#!/usr/bin/env python3
"""Strict, resumable orchestration for preview and production synthetic Bayer replays."""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import secrets
import stat
import subprocess
import sys
import tempfile


SCHEMA_VERSION = "1.0.0"
DOCUMENT_TYPE = "sequence_runs"
OWNER_ID = "spear.clid-collection.v1"
OWNER_MARKER = ".spear-clid-collection-root.json"
LOCK_FILE = ".spear-clid-collection.lock"
MANIFEST_FILE = "sequence_runs.json"
ATTEMPT_AUTHORITY_PREFIX = ".spear-clid-attempt-authority-"
PACKAGED_ACCEPTANCE_RECORD_TYPE = "spear.packaged_raw_acceptance.v2"
PACKAGED_ACCEPTANCE_AUTHORITY_TYPE = "spear.packaged_raw_acceptance_authority.v1"
PACKAGED_ACCEPTANCE_AUTHORITY_PREFIX = ".spear-clid-packaged-acceptance-authority-"
FORMAT_TRUTH = "preview_only_final_tone_png"
PRODUCTION_FORMAT_TRUTH = "renderer_scene_color_hdr_then_rggb_sample"
SYNTHETIC_BAYER_POLICY_VERSION = "spear.synthetic_bayer.v1"
NON_OFFICIAL_STATEMENT = (
    "SPEAR preview contract; not an official CLID file or preprocessing format."
)
CONDITION_SPECS = (
    ("ambient_on_source_off", True, False),
    ("ambient_on_source_on", True, True),
    ("ambient_off_source_off", False, False),
    ("ambient_off_source_on", False, True),
)
TOP_FIELDS = {
    "schema_version", "document_type", "sequence_run_id",
    "non_official_format_compatibility_statement", "camera", "capture",
    "lighting", "environments", "capture_mode", "synthetic_bayer_policy",
}
TOP_REQUIRED_FIELDS = TOP_FIELDS - {"capture_mode", "synthetic_bayer_policy"}
CAMERA_FIELDS = {
    "requested_hfov_degrees", "requested_vfov_degrees",
    "effective_aspect_contract",
}
CAPTURE_FIELDS = {
    "cadence_hz", "cadence_tolerance_hz", "fixed_exposure",
    "auxiliary_channels", "same_frame_auxiliary_synchronization",
}
LIGHTING_FIELDS = {
    "moving_source_k", "calibrated_reference_intensity",
    "unreal_outer_half_angle_degrees", "ambient_on_scene_light_intensity_scale",
}
ENVIRONMENT_FIELDS = {
    "environment_id", "map_identity", "path_file", "output_path", "config_file",
}
CONDITION_IDS = tuple(item[0] for item in CONDITION_SPECS)
DEFAULT_RENDER_WIDTH = 1282
DEFAULT_RENDER_HEIGHT = 888
CAMERA_FOV_TOLERANCE_DEGREES = 0.05
CAMERA_ASPECT_TOLERANCE = 1.0e-6

MANIFEST_TOP_FIELDS = {
    "schema_version", "document_type", "sequence_run_id", "state", "created_at",
    "updated_at", "completed_at", "plan_path", "plan_sha256", "format_truth",
    "non_official_format_compatibility_statement", "production_raw_backend_verified",
    "external_packaged_acceptance", "camera", "capture", "lighting", "environments",
}
EXTERNAL_ACCEPTANCE_FIELDS = {
    "state", "path", "sha256", "authority_path", "authority_sha256", "verifier_identity"}
PACKAGED_ACCEPTANCE_GATES = {
    "asymmetric_chart_orientation", "radiometry", "raw_aux_synchronization",
    "runtime_packaged", "camera_sensor_asset_generated",
}
ACCEPTANCE_IDENTITY_FIELDS = {"identity", "sha256"}
ACCEPTANCE_ARTIFACT_FIELDS = {"path", "sha256", "size_bytes"}
ACCEPTANCE_GATE_FIELDS = {"accepted", "artifacts"}
MANIFEST_CAMERA_FIELDS = CAMERA_FIELDS | {
    "intended_width", "intended_height", "expected_effective_hfov_degrees",
    "expected_effective_vfov_degrees", "fov_tolerance_degrees",
    "aspect_tolerance_relative", "runtime_readback",
}
RUNTIME_READBACK_FIELDS = {"state", "evidence"}
CLID_RAW_RUNTIME_EVIDENCE_FIELDS = {"contract_version", "provenance", "readbacks"}
CLID_RAW_VERIFIED_READBACK_FIELDS = {"state", "method", "actual"}
CLID_RAW_RUNTIME_METHODS = {
    "configuration_valid": "GetRuntimeCLIDRawConfigurationValid",
    "read_pixel_data": "GetRuntimeReadPixelData",
    "capture_source": "GetRuntimeCaptureSourceDeclaration",
    "render_target_format": "GetRuntimeRenderTargetFormatDeclaration",
    "pixel_format": "GetRuntimePixelFormatDeclaration",
    "channel_data_type": "GetRuntimeChannelDataTypeDeclaration",
    "num_channels_per_pixel": "GetRuntimeNumChannelsPerPixel",
    "width": "GetRuntimeWidth", "height": "GetRuntimeHeight",
    "fov_angle": "GetRuntimeFOVAngle", "srgb": "GetRuntimeRenderTargetSRGB",
    "force_linear_gamma": "GetRuntimeRenderTargetForceLinearGamma",
    "target_gamma": "GetRuntimeRenderTargetGamma",
    "override_render_target_format": "GetRuntimeOverrideTextureRenderTargetFormat",
    "override_render_target_srgb": "GetRuntimeOverrideTextureRenderTargetSRGB",
    "override_render_target_force_linear_gamma":
        "GetRuntimeOverrideTextureRenderTargetForceLinearGamma",
    "override_render_target_gamma": "GetRuntimeOverrideTextureRenderTargetGamma",
    "use_scene_view_extension": "GetRuntimeUseSceneViewExtension",
    "capture_every_frame": "GetRuntimeCaptureEveryFrame",
    "capture_on_movement": "GetRuntimeCaptureOnMovement",
    "always_persist_rendering_state": "GetRuntimeAlwaysPersistRenderingState",
    "post_process_blend_weight": "GetRuntimePostProcessBlendWeight",
    "buffering_mode": "GetRuntimeBufferingModeDeclaration",
    "pre_exposure_disabled": "GetRuntimePreExposureDisabled",
    "manual_exposure_configured": "GetRuntimeManualExposureConfigured",
    "post_process_configuration_intent_valid":
        "GetRuntimePostProcessConfigurationIntentValid",
    "temporal_state_disabled": "GetRuntimeTemporalStateDisabled",
    "row_pitch_bytes": "GetRuntimeReadbackRowPitchBytes",
    "mapped_buffer_height": "GetRuntimeReadbackBufferHeight",
    "orientation": "GetRuntimeReadbackOrientationDeclaration",
    "engine_frame_identity": "GetRuntimeEngineFrameIdentity",
    "capture_serial": "GetRuntimeCaptureSerial",
    "capture_transaction_identity": "GetRuntimeCaptureTransactionIdentity",
    "camera_cut_applied": "GetRuntimeCameraCutAppliedToCompletedCapture",
    "capture_pre_exposure": "GetRuntimeCapturePreExposure",
    "capture_exposure_scale": "GetRuntimeCaptureExposureScale",
}
CLID_RAW_READBACK_NAMES = set(CLID_RAW_RUNTIME_METHODS)
CLID_RAW_STATIC_EXPECTED_READBACKS = {
    "configuration_valid": True, "read_pixel_data": True,
    "capture_source": "SCS_SceneColorHDR",
    "render_target_format": "RTF_RGBA16f", "pixel_format": "PF_FloatRGBA",
    "channel_data_type": "Float16", "num_channels_per_pixel": 4,
    "fov_angle": 63.0, "srgb": False, "force_linear_gamma": True,
    "target_gamma": 1.0, "override_render_target_format": True,
    "override_render_target_srgb": True,
    "override_render_target_force_linear_gamma": True,
    "override_render_target_gamma": True, "use_scene_view_extension": True,
    "capture_every_frame": False, "capture_on_movement": False,
    "always_persist_rendering_state": False, "post_process_blend_weight": 0.0,
    "buffering_mode": "SingleBuffered", "pre_exposure_disabled": True,
    "manual_exposure_configured": True,
    "post_process_configuration_intent_valid": True,
    "temporal_state_disabled": True, "camera_cut_applied": True,
    "capture_pre_exposure": 1.0, "capture_exposure_scale": 1.0,
}
CLID_RAW_INTEGER_READBACKS = {
    "num_channels_per_pixel", "width", "height", "row_pitch_bytes",
    "mapped_buffer_height", "engine_frame_identity", "capture_serial",
    "capture_transaction_identity",
}
CLID_RAW_NUMBER_READBACKS = {
    "fov_angle", "target_gamma", "post_process_blend_weight",
    "capture_pre_exposure", "capture_exposure_scale",
}
RUNTIME_TRANSFORM_FIELDS = {"state", "location", "rotation"}
RUNTIME_TRANSFORM_READBACK_FIELDS = {"state", "method", "actual"}
RUNTIME_TRANSFORM_METHODS = {
    "location": "K2_GetActorLocation", "rotation": "K2_GetActorRotation"}
MANIFEST_ENVIRONMENT_FIELDS = {
    "environment_id", "map_identity", "path_file", "path_sha256", "config_file",
    "config_sha256", "output_path", "state", "conditions",
}
MANIFEST_CONDITION_FIELDS = {
    "condition_id", "state", "attempt_count", "retry_attempt_count",
    "tamper_recovery_count", "created_at", "started_at", "finished_at",
    "diagnostics", "argv", "input_digest", "pose_hashes", "observed_pose_hashes",
    "frame_count", "artifacts", "verification_state", "output_path", "ambient_state",
    "source_state", "source_k", "calibrated_reference_intensity",
    "exposure_contract_intent", "camera_intent", "cone_intent", "format_truth",
    "runtime_readback", "attempt_nonce",
}
ARTIFACT_FIELDS = {"path", "sha256", "size_bytes"}
SYNTHETIC_BAYER_POLICY_FIELDS = {
    "policy_version", "provenance", "source", "fixed_global_gain",
    "black_level", "white_level", "rounding", "cfa_pattern", "cfa_origin",
    "byte_order", "row_order", "even_dimension_policy", "normalization",
    "white_balance", "gamma", "tone_mapping", "optional_preview",
}

# This is the explicit whitespace policy for portable paths.  It is the set of
# code points Python 3 classifies as whitespace, intentionally excluding U+FEFF
# (ZERO WIDTH NO-BREAK SPACE).  Keep the three JSON Schema patterns in sync.
PORTABLE_PATH_WHITESPACE = frozenset(
    chr(codepoint)
    for first, last in (
        (0x0009, 0x000D), (0x001C, 0x0020), (0x0085, 0x0085),
        (0x00A0, 0x00A0), (0x1680, 0x1680), (0x2000, 0x200A),
        (0x2028, 0x2029), (0x202F, 0x202F), (0x205F, 0x205F),
        (0x3000, 0x3000),
    )
    for codepoint in range(first, last + 1)
)


class ValidationError(ValueError):
    pass


class CollectionError(RuntimeError):
    pass


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


def _is_sha256(value):
    return (isinstance(value, str) and len(value) == 64
            and all(character in "0123456789abcdef" for character in value))


def _require_object(value, label, allowed, required):
    if not isinstance(value, dict):
        raise ValidationError(f"{label} must be an object")
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        raise ValidationError(f"{label} contains unknown fields: {', '.join(unknown)}")
    missing = sorted(set(required) - set(value))
    if missing:
        raise ValidationError(f"{label} is missing required fields: {', '.join(missing)}")


def _require_number(value, label, *, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{label} must be a number")
    value = float(value)
    if not (value == value and abs(value) != float("inf")):
        raise ValidationError(f"{label} must be finite")
    if minimum is not None and value < minimum:
        raise ValidationError(f"{label} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{label} must be at most {maximum}")
    return value


def _require_string(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label} must be a non-empty string")
    return value


def _portable_relative_path(value, label):
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{label} must be a non-empty string")
    if all(character in PORTABLE_PATH_WHITESPACE for character in value):
        raise ValidationError(f"{label} must not be whitespace-only")
    if any(ord(character) <= 0x1f or ord(character) in (0x7f, 0x2028, 0x2029)
           for character in value):
        raise ValidationError(
            f"{label} must not contain control characters or Unicode line separators")
    if "\\" in value:
        raise ValidationError(f"{label} must use portable '/' separators")
    if (len(value) >= 2
            and ("A" <= value[0] <= "Z" or "a" <= value[0] <= "z")
            and value[1] == ":"):
        raise ValidationError(f"{label} must not use a Windows drive prefix")
    # PurePosixPath silently removes empty and dot components.  Inspect the
    # lexical spelling first so schema and runtime accept exactly the same
    # normalized portable paths.
    components = value.split("/")
    if any(component in ("", ".", "..") for component in components):
        raise ValidationError(f"{label} must not contain empty, dot, or parent segments")
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValidationError(f"{label} must be a normalized relative path without escapes")
    return value


def _require_integer(value, label, *, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{label} must be an integer")
    if minimum is not None and value < minimum:
        raise ValidationError(f"{label} must be at least {minimum}")
    return value


def _require_nullable_string(value, label):
    if value is not None:
        _require_string(value, label)


def _validate_runtime_readback(value, label):
    _require_object(value, label, RUNTIME_READBACK_FIELDS, RUNTIME_READBACK_FIELDS)
    if value["state"] not in ("pending", "observed"):
        raise ValidationError(f"{label}.state must be pending or observed")
    if value["state"] == "pending" and value["evidence"] is not None:
        raise ValidationError(f"{label}.evidence must be null while pending")
    if value["state"] == "observed" and not isinstance(value["evidence"], dict):
        raise ValidationError(f"{label}.evidence must be an object when observed")


def _validate_external_acceptance(value, label="manifest.external_packaged_acceptance"):
    _require_object(value, label, EXTERNAL_ACCEPTANCE_FIELDS, EXTERNAL_ACCEPTANCE_FIELDS)
    if value["state"] not in ("pending", "verified"):
        raise ValidationError(f"{label}.state must be pending or verified")
    if value["state"] == "pending":
        if any(value[field] is not None for field in EXTERNAL_ACCEPTANCE_FIELDS - {"state"}):
            raise ValidationError(f"{label} pending acceptance must not claim an artifact")
    else:
        _portable_relative_path(value["path"], f"{label}.path")
        _portable_relative_path(value["authority_path"], f"{label}.authority_path")
        for field in ("sha256", "authority_sha256"):
            if not _is_sha256(value[field]):
                raise ValidationError(f"{label}.{field} must be a SHA-256 digest")
        _require_string(value["verifier_identity"], f"{label}.verifier_identity")


def _validate_acceptance_artifact(value, label):
    _require_object(value, label, ACCEPTANCE_ARTIFACT_FIELDS, ACCEPTANCE_ARTIFACT_FIELDS)
    _portable_relative_path(value["path"], f"{label}.path")
    if not _is_sha256(value["sha256"]):
        raise ValidationError(f"{label}.sha256 must be a SHA-256 digest")
    _require_integer(value["size_bytes"], f"{label}.size_bytes", minimum=0)


def _validate_acceptance_identity(value, label):
    _require_object(value, label, ACCEPTANCE_IDENTITY_FIELDS, ACCEPTANCE_IDENTITY_FIELDS)
    _require_string(value["identity"], f"{label}.identity")
    if not _is_sha256(value["sha256"]):
        raise ValidationError(f"{label}.sha256 must be a SHA-256 digest")


def validate_packaged_acceptance_record(record, sequence_run_id, plan_sha256=None):
    required = {
        "schema_version", "record_type", "sequence_run_id", "accepted_at",
        "canonical_plan_sha256", "canonical_input_digest", "source_identity",
        "plugin_identity", "build_identity", "package_identity",
        "packaged_run_identity", "verifier_identity",
        "acceptance_evidence_manifest", "collection_identity", "gates",
    }
    _require_object(record, "packaged acceptance record", required, required)
    if record["schema_version"] != SCHEMA_VERSION or record["record_type"] != PACKAGED_ACCEPTANCE_RECORD_TYPE:
        raise ValidationError("packaged acceptance record identity is unsupported")
    if record["sequence_run_id"] != sequence_run_id:
        raise ValidationError("packaged acceptance record belongs to another sequence")
    _require_string(record["accepted_at"], "packaged acceptance accepted_at")
    for field in ("canonical_plan_sha256", "canonical_input_digest"):
        if not _is_sha256(record[field]):
            raise ValidationError(f"packaged acceptance {field} must be a SHA-256 digest")
    if plan_sha256 is not None and record["canonical_plan_sha256"] != plan_sha256:
        raise ValidationError("packaged acceptance canonical plan digest does not match")
    for field in ("source_identity", "plugin_identity", "build_identity", "package_identity"):
        _validate_acceptance_identity(record[field], f"packaged acceptance {field}")
    _require_object(
        record["packaged_run_identity"], "packaged acceptance packaged_run_identity",
        {"run_id", "executable_sha256", "argv_sha256"},
        {"run_id", "executable_sha256", "argv_sha256"})
    _require_string(record["packaged_run_identity"]["run_id"], "packaged run id")
    for field in ("executable_sha256", "argv_sha256"):
        if not _is_sha256(record["packaged_run_identity"][field]):
            raise ValidationError(f"packaged run {field} must be a SHA-256 digest")
    _require_object(
        record["verifier_identity"], "packaged acceptance verifier_identity",
        {"identity", "authority", "tool_sha256"},
        {"identity", "authority", "tool_sha256"})
    _require_string(record["verifier_identity"]["identity"], "verifier identity")
    _require_string(record["verifier_identity"]["authority"], "verifier authority")
    if not _is_sha256(record["verifier_identity"]["tool_sha256"]):
        raise ValidationError("verifier tool_sha256 must be a SHA-256 digest")
    _validate_acceptance_artifact(
        record["acceptance_evidence_manifest"], "acceptance evidence manifest")
    _require_object(
        record["collection_identity"], "packaged acceptance collection_identity",
        {"collection_root_sha256", "output_manifest_sha256"},
        {"collection_root_sha256", "output_manifest_sha256"})
    for field in ("collection_root_sha256", "output_manifest_sha256"):
        if not _is_sha256(record["collection_identity"][field]):
            raise ValidationError(f"collection identity {field} must be a SHA-256 digest")
    _require_object(record["gates"], "packaged acceptance gates",
                    PACKAGED_ACCEPTANCE_GATES, PACKAGED_ACCEPTANCE_GATES)
    for name, gate in record["gates"].items():
        _require_object(gate, f"packaged acceptance gate {name}",
                        ACCEPTANCE_GATE_FIELDS, ACCEPTANCE_GATE_FIELDS)
        if not isinstance(gate["accepted"], bool):
            raise ValidationError(f"packaged acceptance gate {name}.accepted must be boolean")
        if not isinstance(gate["artifacts"], list):
            raise ValidationError(f"packaged acceptance gate {name}.artifacts must be an array")
        for index, artifact in enumerate(gate["artifacts"]):
            _validate_acceptance_artifact(artifact, f"packaged acceptance gate {name} artifact {index}")
        if gate["accepted"] and not gate["artifacts"]:
            raise ValidationError(f"accepted packaged gate {name} requires hashed evidence artifacts")
    if record["gates"]["camera_sensor_asset_generated"]["accepted"]:
        raise ValidationError(
            "camera_sensor_asset_generated must remain false until the editor generator is repaired and the asset regenerated")
    return record


def camera_manifest_intent(plan):
    requested_hfov = float(plan["camera"]["requested_hfov_degrees"])
    requested_vfov = float(plan["camera"]["requested_vfov_degrees"])
    aspect = math.tan(math.radians(requested_hfov / 2.0)) / math.tan(
        math.radians(requested_vfov / 2.0))
    width = DEFAULT_RENDER_WIDTH
    height = DEFAULT_RENDER_HEIGHT
    effective_vfov = math.degrees(2.0 * math.atan(
        math.tan(math.radians(requested_hfov / 2.0)) / (width / height)))
    return copy.deepcopy(plan["camera"]) | {
        "intended_width": width,
        "intended_height": height,
        "expected_effective_hfov_degrees": requested_hfov,
        "expected_effective_vfov_degrees": effective_vfov,
        "fov_tolerance_degrees": CAMERA_FOV_TOLERANCE_DEGREES,
        "aspect_tolerance_relative": CAMERA_ASPECT_TOLERANCE,
        "runtime_readback": {"state": "pending", "evidence": None},
    }


def _exact(value, expected, label, tolerance=1.0e-9):
    actual = _require_number(value, label)
    if abs(actual - expected) > tolerance:
        raise ValidationError(f"{label} must be {expected}")


def validate_synthetic_bayer_policy(policy):
    _require_object(
        policy, "synthetic_bayer_policy", SYNTHETIC_BAYER_POLICY_FIELDS,
        SYNTHETIC_BAYER_POLICY_FIELDS)
    expected = {
        "policy_version": SYNTHETIC_BAYER_POLICY_VERSION,
        "provenance": PRODUCTION_FORMAT_TRUTH,
        "source": "SCS_SceneColorHDR/PF_FloatRGBA/Float16x4",
        "black_level": 0, "white_level": 65535,
        "rounding": "round_half_up_nonnegative", "cfa_pattern": "RGGB",
        "cfa_origin": "top_left_R", "byte_order": "little_endian",
        "row_order": "top_to_bottom",
        "even_dimension_policy": "require_even_width_and_height",
        "normalization": "none", "white_balance": "none", "gamma": "none",
        "tone_mapping": "none",
    }
    for field, value in expected.items():
        if policy[field] != value:
            raise ValidationError(f"synthetic_bayer_policy.{field} must be {value!r}")
    _require_number(
        policy["fixed_global_gain"], "synthetic_bayer_policy.fixed_global_gain",
        minimum=1.0e-300)
    if not isinstance(policy["optional_preview"], bool):
        raise ValidationError("synthetic_bayer_policy.optional_preview must be boolean")
    return copy.deepcopy(policy)


def validate_plan(plan):
    """Validate and return a defensive copy of a sequence_runs plan."""
    _require_object(plan, "plan", TOP_FIELDS, TOP_REQUIRED_FIELDS)
    if plan["schema_version"] != SCHEMA_VERSION:
        raise ValidationError(f"schema_version must be {SCHEMA_VERSION}")
    if plan["document_type"] != DOCUMENT_TYPE:
        raise ValidationError("document_type must be sequence_runs; static_clid_groups is a separate document type")
    _require_string(plan["sequence_run_id"], "sequence_run_id")
    statement = _require_string(
        plan["non_official_format_compatibility_statement"],
        "non_official_format_compatibility_statement")
    if "not an official CLID" not in statement:
        raise ValidationError("compatibility statement must explicitly say this is not an official CLID format")
    if "synthetic_bayer_policy" in plan:
        validate_synthetic_bayer_policy(plan["synthetic_bayer_policy"])
    capture_mode = plan.get("capture_mode", "preview")
    if capture_mode not in ("preview", "production_raw"):
        raise ValidationError("capture_mode must be preview or production_raw")
    if capture_mode == "production_raw" and "synthetic_bayer_policy" not in plan:
        raise ValidationError("production_raw capture_mode requires synthetic_bayer_policy")
    if capture_mode == "preview" and "synthetic_bayer_policy" in plan:
        raise ValidationError("preview capture_mode cannot include synthetic_bayer_policy")

    camera = plan["camera"]
    _require_object(camera, "camera", CAMERA_FIELDS, CAMERA_FIELDS)
    _exact(camera["requested_hfov_degrees"], 63.0, "camera.requested_hfov_degrees")
    _exact(camera["requested_vfov_degrees"], 46.0, "camera.requested_vfov_degrees")
    if camera["effective_aspect_contract"] != "derive_effective_aspect_from_requested_hfov_vfov":
        raise ValidationError("camera.effective_aspect_contract violates the current effective-aspect contract")

    capture = plan["capture"]
    _require_object(capture, "capture", CAPTURE_FIELDS, CAPTURE_FIELDS)
    _exact(capture["cadence_hz"], 10.0, "capture.cadence_hz")
    tolerance = _require_number(capture["cadence_tolerance_hz"], "capture.cadence_tolerance_hz", minimum=0.0)
    if tolerance > 0.5:
        raise ValidationError("capture.cadence_tolerance_hz must be no greater than 0.5")
    if capture["fixed_exposure"] is not True:
        raise ValidationError("capture.fixed_exposure must be true")
    channels = capture["auxiliary_channels"]
    if not isinstance(channels, list) or not all(isinstance(item, str) and item for item in channels):
        raise ValidationError("capture.auxiliary_channels must be an array of non-empty strings")
    if len(channels) != len(set(channels)):
        raise ValidationError("capture.auxiliary_channels must not contain duplicates")
    if not isinstance(capture["same_frame_auxiliary_synchronization"], bool):
        raise ValidationError("capture.same_frame_auxiliary_synchronization must be boolean")

    lighting = plan["lighting"]
    _require_object(lighting, "lighting", LIGHTING_FIELDS, LIGHTING_FIELDS)
    _exact(lighting["moving_source_k"], 0.5, "lighting.moving_source_k")
    _require_number(lighting["calibrated_reference_intensity"], "lighting.calibrated_reference_intensity", minimum=0.0)
    _exact(lighting["unreal_outer_half_angle_degrees"], 30.0, "lighting.unreal_outer_half_angle_degrees")
    _require_number(lighting["ambient_on_scene_light_intensity_scale"], "lighting.ambient_on_scene_light_intensity_scale", minimum=0.0)

    environments = plan["environments"]
    if not isinstance(environments, list) or not environments:
        raise ValidationError("plan requires at least one environment")
    ids = set()
    outputs = set()
    for index, environment in enumerate(environments):
        label = f"environments[{index}]"
        required = ENVIRONMENT_FIELDS - {"config_file"}
        _require_object(environment, label, ENVIRONMENT_FIELDS, required)
        environment_id = _require_string(environment["environment_id"], f"{label}.environment_id")
        if environment_id in ids:
            raise ValidationError(f"duplicate environment_id: {environment_id}")
        ids.add(environment_id)
        _require_string(environment["map_identity"], f"{label}.map_identity")
        _portable_relative_path(environment["path_file"], f"{label}.path_file")
        output = _portable_relative_path(environment["output_path"], f"{label}.output_path")
        if output in outputs:
            raise ValidationError(f"duplicate environment output_path: {output}")
        output_parts = PurePosixPath(output).parts
        for existing in outputs:
            existing_parts = PurePosixPath(existing).parts
            if (output_parts[:len(existing_parts)] == existing_parts
                    or existing_parts[:len(output_parts)] == output_parts):
                raise ValidationError(
                    f"environment output paths must not overlap: {existing} and {output}")
        outputs.add(output)
        if "config_file" in environment:
            _portable_relative_path(environment["config_file"], f"{label}.config_file")
    return copy.deepcopy(plan)


def validate_static_clid_groups(document):
    """Dependency-free enforcement of the static document's strict invariants."""
    top = {"schema_version", "document_type", "raw_contract", "groups"}
    _require_object(document, "static_clid_groups", top, top)
    if document["schema_version"] != SCHEMA_VERSION:
        raise ValidationError(f"schema_version must be {SCHEMA_VERSION}")
    if document["document_type"] != "static_clid_groups":
        raise ValidationError("document_type must be static_clid_groups")
    raw_fields = {
        "policy_version", "encoding", "provenance", "source", "scene_linear",
        "cfa_pattern", "cfa_origin", "byte_order", "demosaiced", "fixed_exposure",
        "fixed_global_gain", "black_level", "white_level", "rounding", "normalization",
        "white_balance", "gamma", "tone_mapping",
    }
    raw = document["raw_contract"]
    _require_object(raw, "raw_contract", raw_fields, raw_fields)
    expected_raw = {
        "policy_version": SYNTHETIC_BAYER_POLICY_VERSION,
        "encoding": "synthetic_rggb16le", "provenance": PRODUCTION_FORMAT_TRUTH,
        "source": "SCS_SceneColorHDR/PF_FloatRGBA/Float16x4",
        "scene_linear": True, "cfa_pattern": "RGGB", "cfa_origin": "top_left_R",
        "byte_order": "little_endian", "demosaiced": False, "fixed_exposure": True,
        "black_level": 0, "white_level": 65535,
        "rounding": "round_half_up_nonnegative", "normalization": "none",
        "white_balance": "none", "gamma": "none", "tone_mapping": "none",
    }
    gain = _require_number(raw["fixed_global_gain"], "raw_contract.fixed_global_gain", minimum=1.0e-300)
    if {key: value for key, value in raw.items() if key != "fixed_global_gain"} != expected_raw:
        raise ValidationError(
            "raw_contract must declare the versioned renderer-synthetic RGGB16LE policy")
    groups = document["groups"]
    if not isinstance(groups, list) or not groups:
        raise ValidationError("static_clid_groups.groups must be a non-empty array")
    group_fields = {
        "group_id", "environment_id", "map_identity", "pose_sha256",
        "fixed_exposure", "ambient_member_k", "members",
    }
    member_fields = {"k", "role", "path", "sha256"}
    expected_levels = [0.0, 0.25, 0.5, 0.75, 1.0]
    group_ids = set()
    group_identities = set()
    member_paths = set()
    for group_index, group in enumerate(groups):
        label = f"groups[{group_index}]"
        _require_object(group, label, group_fields, group_fields)
        for name in ("group_id", "environment_id", "map_identity"):
            _require_string(group[name], f"{label}.{name}")
        if group["group_id"] in group_ids:
            raise ValidationError(f"duplicate group_id: {group['group_id']}")
        group_ids.add(group["group_id"])
        if not _is_sha256(group["pose_sha256"]):
            raise ValidationError(f"{label}.pose_sha256 must be a SHA-256 digest")
        identity = (group["environment_id"], group["map_identity"], group["pose_sha256"])
        if identity in group_identities:
            raise ValidationError(f"duplicate static group identity: {identity}")
        group_identities.add(identity)
        if group["fixed_exposure"] is not True or group["ambient_member_k"] != 0:
            raise ValidationError(f"{label} must declare fixed exposure and ambient_member_k=0")
        members = group["members"]
        if not isinstance(members, list) or len(members) != 5:
            raise ValidationError(f"{label}.members must contain exactly five members")
        levels = []
        for member_index, member in enumerate(members):
            member_label = f"{label}.members[{member_index}]"
            _require_object(member, member_label, member_fields, member_fields)
            level = _require_number(member["k"], f"{member_label}.k")
            levels.append(level)
            required_role = "ambient_target" if level == 0.0 else "source_input"
            if member["role"] != required_role:
                raise ValidationError(f"{member_label}.role must be {required_role}")
            member_path = _portable_relative_path(member["path"], f"{member_label}.path")
            if member_path in member_paths:
                raise ValidationError(f"duplicate static member path: {member_path}")
            member_paths.add(member_path)
            if not _is_sha256(member["sha256"]):
                raise ValidationError(f"{member_label}.sha256 must be a SHA-256 digest")
        if sorted(levels) != expected_levels:
            raise ValidationError(f"{label} must contain exactly k={{0,0.25,0.5,0.75,1.0}}")
    return copy.deepcopy(document)


def _normalized_axis(value, names, label):
    if not isinstance(value, dict):
        raise ValidationError(f"{label} must be an object")
    by_lower = {str(key).lower(): item for key, item in value.items()}
    normalized = {}
    for name in names:
        if name.lower() not in by_lower:
            raise ValidationError(f"{label} is missing {name}")
        normalized[name] = _require_number(by_lower[name.lower()], f"{label}.{name}")
    return normalized


def canonical_pose(camera, label="camera pose"):
    if not isinstance(camera, dict):
        raise ValidationError(f"{label} must be an object")
    location = camera.get("camera_location", camera.get("location"))
    rotation = camera.get("camera_rotation", camera.get("rotation"))
    normalized_location = _normalized_axis(location, ("X", "Y", "Z"), f"{label}.location")
    normalized_rotation = _normalized_axis(
        rotation, ("Pitch", "Yaw", "Roll"), f"{label}.rotation")
    return {
        "camera_location": {
            name: round(value, 6) for name, value in normalized_location.items()},
        "camera_rotation": {
            name: round((value + 180.0) % 360.0 - 180.0, 6)
            for name, value in normalized_rotation.items()},
    }


def pose_hash(camera):
    return sha256_bytes(canonical_json(canonical_pose(camera)))


def validate_runtime_world_transform(transform, label):
    """Validate and return the canonical pose from an actor transform readback."""
    _require_object(transform, label, RUNTIME_TRANSFORM_FIELDS, RUNTIME_TRANSFORM_FIELDS)
    if transform["state"] != "verified":
        raise ValidationError(f"{label} is unverified")
    actual = {}
    for name, axes in (("location", {"x", "y", "z"}),
                       ("rotation", {"pitch", "yaw", "roll"})):
        readback = transform[name]
        _require_object(
            readback, f"{label}.{name}", RUNTIME_TRANSFORM_READBACK_FIELDS,
            RUNTIME_TRANSFORM_READBACK_FIELDS)
        if (readback["state"] != "verified"
                or readback["method"] != RUNTIME_TRANSFORM_METHODS[name]):
            raise ValidationError(f"{label}.{name} getter provenance mismatched")
        value = readback["actual"]
        _require_object(value, f"{label}.{name}.actual", axes, axes)
        actual[name] = {
            axis: _require_number(value[axis], f"{label}.{name}.actual.{axis}")
            for axis in axes}
    return canonical_pose(actual, label)


def _validate_manifest_camera(camera, expected):
    _require_object(camera, "manifest.camera", MANIFEST_CAMERA_FIELDS, MANIFEST_CAMERA_FIELDS)
    runtime_readback = camera["runtime_readback"]
    camera_intent = copy.deepcopy(camera)
    camera_intent["runtime_readback"] = {"state": "pending", "evidence": None}
    if camera_intent != expected:
        raise ValidationError("manifest camera intent does not match the current validated plan")
    _validate_runtime_readback(runtime_readback, "manifest.camera.runtime_readback")


def _validate_artifacts(artifacts, label):
    if not isinstance(artifacts, list):
        raise ValidationError(f"{label} must be an array")
    paths = set()
    for index, artifact in enumerate(artifacts):
        artifact_label = f"{label}[{index}]"
        _require_object(artifact, artifact_label, ARTIFACT_FIELDS, ARTIFACT_FIELDS)
        path = _portable_relative_path(artifact["path"], f"{artifact_label}.path")
        if path in paths:
            raise ValidationError(f"duplicate artifact path: {path}")
        paths.add(path)
        if not _is_sha256(artifact["sha256"]):
            raise ValidationError(f"{artifact_label}.sha256 must be a SHA-256 digest")
        _require_integer(artifact["size_bytes"], f"{artifact_label}.size_bytes", minimum=0)


def validate_sequence_manifest(manifest, plan, plan_digest, expected_inputs):
    """Strictly validate untrusted resume state before any field is reused."""
    _require_object(manifest, "manifest", MANIFEST_TOP_FIELDS, MANIFEST_TOP_FIELDS)
    if manifest["schema_version"] != SCHEMA_VERSION or manifest["document_type"] != DOCUMENT_TYPE:
        raise ValidationError("manifest schema/document identity is not supported")
    if manifest["sequence_run_id"] != plan["sequence_run_id"]:
        raise ValidationError("existing manifest belongs to a different sequence_run_id")
    if manifest["plan_sha256"] != plan_digest:
        raise ValidationError("existing manifest plan_sha256 does not match the current plan")
    plan_path = _portable_relative_path(manifest["plan_path"], "manifest.plan_path")
    if plan_path != expected_inputs["plan_path"]:
        raise ValidationError("existing manifest plan_path does not match the current plan")
    if manifest["format_truth"] not in (FORMAT_TRUTH, PRODUCTION_FORMAT_TRUTH):
        raise ValidationError("manifest format identity is not canonical")
    if not isinstance(manifest["production_raw_backend_verified"], bool):
        raise ValidationError("manifest backend verification state must be boolean")
    if (manifest["format_truth"] == FORMAT_TRUTH
            and manifest["production_raw_backend_verified"] is not False):
        raise ValidationError("preview manifests cannot verify the production raw backend")
    if manifest["production_raw_backend_verified"] and manifest["state"] != "complete":
        raise ValidationError("verified production raw backend requires state=complete")
    _validate_external_acceptance(manifest["external_packaged_acceptance"])
    if (manifest["production_raw_backend_verified"]
            and manifest["external_packaged_acceptance"]["state"] != "verified"):
        raise ValidationError("verified production raw backend requires external packaged acceptance")
    if manifest["non_official_format_compatibility_statement"] != plan[
            "non_official_format_compatibility_statement"]:
        raise ValidationError("manifest compatibility statement does not match the current plan")
    if manifest["state"] not in ("planned", "running", "complete", "failed", "interrupted"):
        raise ValidationError("manifest.state is invalid")
    for field in ("created_at", "updated_at"):
        _require_string(manifest[field], f"manifest.{field}")
    _require_nullable_string(manifest["completed_at"], "manifest.completed_at")
    _validate_manifest_camera(manifest["camera"], camera_manifest_intent(plan))
    if manifest["capture"] != plan["capture"] or manifest["lighting"] != plan["lighting"]:
        raise ValidationError("manifest capture/lighting identity does not match the current plan")

    environments = manifest["environments"]
    if not isinstance(environments, list) or len(environments) != len(plan["environments"]):
        raise ValidationError("manifest environments must exactly match the current plan")
    by_plan_id = {item["environment_id"]: item for item in plan["environments"]}
    seen_ids = set()
    seen_outputs = set()
    for index, environment in enumerate(environments):
        label = f"manifest.environments[{index}]"
        _require_object(
            environment, label, MANIFEST_ENVIRONMENT_FIELDS, MANIFEST_ENVIRONMENT_FIELDS)
        env_id = _require_string(environment["environment_id"], f"{label}.environment_id")
        if env_id in seen_ids or env_id not in by_plan_id:
            raise ValidationError(f"duplicate or unknown manifest environment_id: {env_id}")
        seen_ids.add(env_id)
        planned = by_plan_id[env_id]
        inputs = expected_inputs[env_id]
        expected_env = {
            "map_identity": planned["map_identity"], "path_file": planned["path_file"],
            "path_sha256": inputs["hashes"]["path_sha256"],
            "config_file": planned.get("config_file"),
            "config_sha256": inputs["hashes"].get("config_sha256"),
            "output_path": planned["output_path"],
        }
        for field, expected in expected_env.items():
            if environment[field] != expected:
                raise ValidationError(f"{label}.{field} does not match the current validated plan")
        output = _portable_relative_path(environment["output_path"], f"{label}.output_path")
        if output in seen_outputs:
            raise ValidationError(f"duplicate manifest environment output_path: {output}")
        seen_outputs.add(output)
        if environment["state"] not in ("planned", "running", "complete", "failed", "interrupted"):
            raise ValidationError(f"{label}.state is invalid")
        conditions = environment["conditions"]
        if not isinstance(conditions, list) or len(conditions) != len(CONDITION_IDS):
            raise ValidationError(f"{label}.conditions must contain exactly four canonical conditions")
        seen_conditions = set()
        for condition_index, condition in enumerate(conditions):
            condition_label = f"{label}.conditions[{condition_index}]"
            _require_object(
                condition, condition_label, MANIFEST_CONDITION_FIELDS,
                MANIFEST_CONDITION_FIELDS)
            condition_id = condition["condition_id"]
            if condition_id not in CONDITION_IDS or condition_id in seen_conditions:
                raise ValidationError(f"duplicate or unknown condition_id: {condition_id}")
            seen_conditions.add(condition_id)
            if condition["state"] not in ("planned", "running", "complete", "failed", "interrupted"):
                raise ValidationError(f"{condition_label}.state is invalid")
            for field in ("attempt_count", "retry_attempt_count", "tamper_recovery_count"):
                _require_integer(condition[field], f"{condition_label}.{field}", minimum=0)
            if condition["attempt_nonce"] is not None:
                nonce = _require_string(condition["attempt_nonce"], f"{condition_label}.attempt_nonce")
                if len(nonce) != 64 or any(character not in "0123456789abcdef" for character in nonce):
                    raise ValidationError(f"{condition_label}.attempt_nonce must be a 256-bit lowercase hex nonce")
            for field in ("created_at",):
                _require_string(condition[field], f"{condition_label}.{field}")
            for field in ("started_at", "finished_at"):
                _require_nullable_string(condition[field], f"{condition_label}.{field}")
            if not isinstance(condition["diagnostics"], list) or not all(
                    isinstance(item, str) for item in condition["diagnostics"]):
                raise ValidationError(f"{condition_label}.diagnostics must be strings")
            if not isinstance(condition["argv"], list) or not all(
                    isinstance(item, str) for item in condition["argv"]):
                raise ValidationError(f"{condition_label}.argv must be string provenance")
            if not _is_sha256(condition["input_digest"]):
                raise ValidationError(f"{condition_label}.input_digest must be SHA-256")
            expected_digest = condition_input_digest(
                plan_digest, planned, condition_id, inputs["hashes"])
            if condition["input_digest"] != expected_digest:
                raise ValidationError(f"{condition_label}.input_digest does not match the current plan")
            for hash_field in ("pose_hashes", "observed_pose_hashes"):
                hashes = condition[hash_field]
                if not isinstance(hashes, list) or not all(_is_sha256(item) for item in hashes):
                    raise ValidationError(f"{condition_label}.{hash_field} must contain SHA-256 digests")
            if condition["frame_count"] is not None:
                _require_integer(condition["frame_count"], f"{condition_label}.frame_count", minimum=0)
            _validate_artifacts(condition["artifacts"], f"{condition_label}.artifacts")
            if condition["verification_state"] not in ("pending", "verified", "invalid", "failed"):
                raise ValidationError(f"{condition_label}.verification_state is invalid")
            expected_output = f"{planned['output_path']}/{condition_id}"
            if condition["output_path"] != expected_output:
                raise ValidationError(f"{condition_label}.output_path is noncanonical")
            _portable_relative_path(condition["output_path"], f"{condition_label}.output_path")
            _validate_runtime_readback(condition["runtime_readback"], f"{condition_label}.runtime_readback")
            expected_intent = _new_condition(
                condition_id, [], expected_digest, inputs["pose_hashes"],
                condition["created_at"], plan,
                production_raw=manifest["format_truth"] == PRODUCTION_FORMAT_TRUTH)
            for field in (
                    "ambient_state", "source_state", "source_k",
                    "calibrated_reference_intensity", "exposure_contract_intent",
                    "camera_intent", "cone_intent", "format_truth", "pose_hashes"):
                if condition[field] != expected_intent[field]:
                    raise ValidationError(f"{condition_label}.{field} is noncanonical")
            if condition["verification_state"] == "verified":
                if condition["state"] != "complete":
                    raise ValidationError(f"{condition_label} cannot be verified unless complete")
                if condition["observed_pose_hashes"] != condition["pose_hashes"]:
                    raise ValidationError(f"{condition_label} has inconsistent verified pose evidence")
                if condition["runtime_readback"]["state"] != "observed":
                    raise ValidationError(f"{condition_label} lacks observed runtime evidence")
            if condition["state"] == "complete" and condition["verification_state"] != "verified":
                raise ValidationError(f"{condition_label} cannot be complete unless verified")
        if seen_conditions != set(CONDITION_IDS):
            raise ValidationError(f"{label}.conditions omit canonical condition IDs")
    if seen_ids != set(by_plan_id):
        raise ValidationError("manifest omits planned environments")
    return copy.deepcopy(manifest)


def _has_symlink_component(path):
    absolute = os.path.abspath(path)
    drive, tail = os.path.splitdrive(absolute)
    current = drive + os.sep
    for part in Path(tail).parts:
        if part == os.sep:
            continue
        current = os.path.join(current, part)
        if os.path.lexists(current) and os.path.islink(current):
            return True
    return False


def resolve_input(plan_dir, relative, label):
    _portable_relative_path(relative, label)
    lexical = os.path.abspath(os.path.join(plan_dir, *PurePosixPath(relative).parts))
    if _has_symlink_component(lexical):
        raise ValidationError(f"{label} contains a symlink component")
    plan_real = os.path.realpath(plan_dir)
    resolved = os.path.realpath(lexical)
    if os.path.commonpath([plan_real, resolved]) != plan_real:
        raise ValidationError(f"{label} escapes the plan directory")
    if not os.path.isfile(resolved):
        raise ValidationError(f"{label} does not exist as a regular file: {relative}")
    return resolved


def validate_collection_root(root):
    absolute = os.path.abspath(root)
    real = os.path.realpath(absolute)
    protected = {os.path.realpath(os.sep), os.path.realpath(os.path.expanduser("~"))}
    repository = os.path.realpath(Path(__file__).resolve().parents[2])
    protected.add(repository)
    if absolute != real or _has_symlink_component(absolute):
        raise ValidationError(f"refusing collection root with a symlink component: {root}")
    if real in protected or any(os.path.commonpath([item, real]) == real for item in protected):
        raise ValidationError(f"refusing broad or protected collection root: {root}")
    return real


def resolve_output(root, relative, label="output_path"):
    _portable_relative_path(relative, label)
    lexical = os.path.abspath(os.path.join(root, *PurePosixPath(relative).parts))
    if os.path.commonpath([root, lexical]) != root or _has_symlink_component(lexical):
        raise ValidationError(f"{label} escapes the collection root or contains a symlink")
    return lexical


def _fsync_directory(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write_json(path, value, replace=os.replace):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        replace(temporary, path)
        _fsync_directory(directory)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def atomic_write_bytes(path, value, replace=os.replace):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        replace(temporary, path)
        _fsync_directory(directory)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


class CollectionRootLock:
    def __init__(self, root):
        self.root = root
        self.fd = None

    def __enter__(self):
        path = os.path.join(self.root, LOCK_FILE)
        self.fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            if not stat.S_ISREG(os.fstat(self.fd).st_mode):
                raise ValidationError("collection lock is not a regular file")
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(self.fd)
            self.fd = None
            raise CollectionError(f"collection root is locked: {self.root}") from exc
        return self

    def __exit__(self, *_):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


def initialize_collection_root(root):
    root = validate_collection_root(root)
    if os.path.lexists(root) and not os.path.isdir(root):
        raise ValidationError("collection root exists but is not a directory")
    os.makedirs(root, mode=0o700, exist_ok=True)
    marker_path = os.path.join(root, OWNER_MARKER)
    if os.path.exists(marker_path):
        if os.path.islink(marker_path):
            raise ValidationError("collection ownership marker must not be a symlink")
        with open(marker_path, "r", encoding="utf-8") as stream:
            marker = json.load(stream)
        if marker != {"owner": OWNER_ID, "root_realpath": root}:
            raise ValidationError("collection root has the wrong ownership marker")
    else:
        existing = [name for name in os.listdir(root) if name != LOCK_FILE]
        if existing:
            raise ValidationError("refusing to claim a non-empty unowned collection root")
        fd = os.open(marker_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"owner": OWNER_ID, "root_realpath": root}, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        _fsync_directory(root)
    return root


def read_recorded_path(path):
    with open(path, "r", encoding="utf-8") as stream:
        document = json.load(stream)
    samples = document.get("samples") if isinstance(document, dict) else None
    if not isinstance(samples, list) or not samples:
        raise ValidationError(f"recorded path must contain a non-empty samples array: {path}")
    return document


def pose_hashes_for_path(document):
    hashes = []
    for sample in document["samples"]:
        if not isinstance(sample, dict):
            raise ValidationError("every recorded-path sample must be an object")
        camera = sample.get("camera") or sample.get("viewport_desc") or sample.get("camera_desc") or sample
        hashes.append(pose_hash(camera))
    return hashes


def artifact_records(condition_dir):
    if (not os.path.isdir(condition_dir) or os.path.islink(condition_dir)
            or _has_symlink_component(condition_dir)):
        return []
    records = []
    for directory, dirnames, filenames in os.walk(condition_dir, followlinks=False):
        if any(os.path.islink(os.path.join(directory, name)) for name in dirnames):
            return []
        dirnames[:] = sorted(dirnames)
        for filename in sorted(filenames):
            path = os.path.join(directory, filename)
            if os.path.islink(path) or not os.path.isfile(path):
                return []
            records.append({
                "path": Path(os.path.relpath(path, condition_dir)).as_posix(),
                "sha256": sha256_file(path),
                "size_bytes": os.path.getsize(path),
            })
    return records


def verify_artifact_records(condition_dir, artifacts):
    if not artifacts:
        return False
    for artifact in artifacts:
        try:
            relative = _portable_relative_path(artifact["path"], "artifact.path")
            expected = artifact["sha256"]
        except (KeyError, ValidationError):
            return False
        path = os.path.join(condition_dir, *PurePosixPath(relative).parts)
        if not os.path.isfile(path) or os.path.islink(path) or sha256_file(path) != expected:
            return False
    return True


def validate_production_raw_outputs(
        metadata, condition_dir, policy, frame_count, condition, *, standalone=False):
    render = metadata.get("render")
    if (not isinstance(render, dict)
            or render.get("rgb_capture_source") != "scene-capture"
            or "raw_bayer" not in render.get("output_channels", [])):
        raise ValidationError("production raw render descriptor is not the dedicated scene-capture path")
    volume_state = metadata.get("post_process_volume_inheritance")
    if volume_state != {"requested": False, "volume_count": 0}:
        raise ValidationError("production raw inherited or failed to disprove post-process volumes")
    production = metadata.get("production_raw")
    _require_object(
        production, "production_raw",
        {"backend_requested", "backend_runtime_verified", "policy", "frame_evidence",
         "provenance_limitation"},
        {"backend_requested", "backend_runtime_verified", "policy", "frame_evidence",
         "provenance_limitation"})
    if production["backend_requested"] is not True or production["backend_runtime_verified"] is not True:
        raise ValidationError("executor did not runtime-verify the requested production raw backend")
    if production["policy"] != policy:
        raise ValidationError("executor synthetic Bayer policy differs from the validated plan")
    preview_files = sorted(Path(condition_dir, "frames", "rgb").glob("frame_*.png"))
    if not policy["optional_preview"] and preview_files:
        raise ValidationError("production raw emitted undeclared RGB preview artifacts")
    if policy["optional_preview"] and [path.name for path in preview_files] != [
            f"frame_{index:04d}.png" for index in range(frame_count)]:
        raise ValidationError("optional raw preview frame set is incomplete")
    limitation = _require_string(production["provenance_limitation"], "production_raw.provenance_limitation")
    if "not native camera RAW" not in limitation or "not an official CLID" not in limitation:
        raise ValidationError("production raw provenance limitation is incomplete")
    frames = production["frame_evidence"]
    if not isinstance(frames, list) or len(frames) != frame_count:
        raise ValidationError("production raw frame evidence count is incomplete")
    expected_gain = float(policy["fixed_global_gain"])
    seen_capture_serials = set()
    seen_capture_transactions = set()
    observed_pre_exposure = None
    observed_exposure_scale = None
    for index, frame in enumerate(frames):
        label = f"production_raw.frame_evidence[{index}]"
        required = {
            "contract_version", "frame_index", "provenance", "policy", "raw_artifact",
            "capture_runtime_evidence", "synchronized_component_capture_identities",
            "pose_light_runtime_readback", "light_command",
        }
        _require_object(frame, label, required, required)
        if (frame["contract_version"] != "spear.synthetic_bayer_frame.v1"
                or frame["frame_index"] != index
                or frame["provenance"] != PRODUCTION_FORMAT_TRUTH
                or frame["policy"] != policy):
            raise ValidationError(f"{label} identity/policy is not canonical")
        artifact = frame["raw_artifact"]
        artifact_fields = {
            "path", "sha256", "size_bytes", "width", "height", "sample_count",
            "negative_input_count", "saturation_count",
        }
        _require_object(artifact, f"{label}.raw_artifact", artifact_fields, artifact_fields)
        expected_path = f"frames/raw_bayer/frame_{index:04d}.bayer16le"
        if artifact["path"] != expected_path or not _is_sha256(artifact["sha256"]):
            raise ValidationError(f"{label} raw path/hash declaration is invalid")
        width = _require_integer(artifact["width"], f"{label}.width", minimum=1)
        height = _require_integer(artifact["height"], f"{label}.height", minimum=1)
        if width % 2 or height % 2:
            raise ValidationError(f"{label} dimensions violate the even-dimension policy")
        expected_size = width * height * 2
        if (artifact["sample_count"] != width * height
                or artifact["size_bytes"] != expected_size):
            raise ValidationError(f"{label} raw sample/byte length is inconsistent")
        raw_path = resolve_output(condition_dir, expected_path, f"{label}.path")
        if os.path.islink(raw_path) or not os.path.isfile(raw_path):
            raise ValidationError(f"{label} raw artifact is missing")
        with open(raw_path, "rb") as stream:
            payload = stream.read()
        if len(payload) != expected_size or sha256_bytes(payload) != artifact["sha256"]:
            raise ValidationError(f"{label} raw artifact length/hash mismatch")
        sidecar_path = raw_path + ".json"
        if os.path.islink(sidecar_path) or not os.path.isfile(sidecar_path):
            raise ValidationError(f"{label} JSON evidence sidecar is missing")
        with open(sidecar_path, "r", encoding="utf-8") as stream:
            if json.load(stream) != frame:
                raise ValidationError(f"{label} JSON evidence sidecar differs from metadata")
        saturation_count = sum(
            payload[offset] == 0xff and payload[offset + 1] == 0xff
            for offset in range(0, len(payload), 2))
        if artifact["saturation_count"] != saturation_count:
            raise ValidationError(f"{label} saturation accounting does not match bytes")
        negative_count = _require_integer(
            artifact["negative_input_count"], f"{label}.negative_input_count", minimum=0)
        if negative_count > width * height:
            raise ValidationError(f"{label} negative-input accounting exceeds sample count")

        capture = frame["capture_runtime_evidence"]
        _require_object(
            capture, f"{label}.capture_runtime_evidence",
            CLID_RAW_RUNTIME_EVIDENCE_FIELDS, CLID_RAW_RUNTIME_EVIDENCE_FIELDS)
        if (capture.get("contract_version") != "spear.clid_raw_runtime_evidence.v1"
                or capture.get("provenance") != PRODUCTION_FORMAT_TRUTH):
            raise ValidationError(f"{label} raw capture evidence identity is invalid")
        readbacks = capture.get("readbacks")
        expected_readbacks = dict(CLID_RAW_STATIC_EXPECTED_READBACKS)
        expected_readbacks.update({
            "width": width, "height": height,
            "row_pitch_bytes": width * 8, "mapped_buffer_height": height})
        _require_object(
            readbacks, f"{label}.capture_runtime_evidence.readbacks",
            CLID_RAW_READBACK_NAMES, CLID_RAW_READBACK_NAMES)
        values = {}
        for name, readback in readbacks.items():
            _require_object(
                readback, f"{label}.capture_runtime_evidence.readbacks.{name}",
                CLID_RAW_VERIFIED_READBACK_FIELDS, CLID_RAW_VERIFIED_READBACK_FIELDS)
            if readback.get("state") != "verified":
                raise ValidationError(f"{label} raw capture readback {name} is unverifiable")
            if readback.get("method") != CLID_RAW_RUNTIME_METHODS[name]:
                raise ValidationError(
                    f"{label} raw capture readback {name} getter provenance mismatched")
            values[name] = readback.get("actual")
        for name, expected in expected_readbacks.items():
            value = values.get(name)
            if name in CLID_RAW_INTEGER_READBACKS:
                value_has_expected_type = type(value) is int
            elif name in CLID_RAW_NUMBER_READBACKS:
                value_has_expected_type = (
                    isinstance(value, (int, float)) and not isinstance(value, bool)
                    and math.isfinite(float(value)))
            else:
                value_has_expected_type = type(value) is type(expected)
            if name in {"row_pitch_bytes", "mapped_buffer_height"}:
                value_matches_expected = value_has_expected_type and value >= expected
            else:
                value_matches_expected = value_has_expected_type and value == expected
            if not value_matches_expected:
                raise ValidationError(f"{label} raw capture readback {name} mismatched")
        engine_frame = values.get("engine_frame_identity")
        if isinstance(engine_frame, bool) or not isinstance(engine_frame, int) or engine_frame < 0:
            raise ValidationError(f"{label} engine frame identity is invalid")
        capture_serial = values.get("capture_serial")
        capture_transaction = values.get("capture_transaction_identity")
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 0
               for value in (capture_serial, capture_transaction)):
            raise ValidationError(f"{label} completed-buffer capture identity is invalid")
        if capture_serial in seen_capture_serials or capture_transaction in seen_capture_transactions:
            raise ValidationError(f"{label} reused a stale or duplicate capture identity")
        seen_capture_serials.add(capture_serial)
        seen_capture_transactions.add(capture_transaction)
        pre_exposure = values.get("capture_pre_exposure")
        if observed_pre_exposure is None:
            observed_pre_exposure = float(pre_exposure)
        elif abs(float(pre_exposure) - observed_pre_exposure) > 1.0e-9:
            raise ValidationError(f"{label} capture-time exposure drifted")
        exposure_scale = values.get("capture_exposure_scale")
        if not math.isclose(
                float(exposure_scale), 1.0 / float(pre_exposure),
                rel_tol=1.0e-6, abs_tol=1.0e-9):
            raise ValidationError(
                f"{label} derived capture-time exposure scale is inconsistent "
                "with renderer-observed pre-exposure")
        if observed_exposure_scale is None:
            observed_exposure_scale = float(exposure_scale)
        elif abs(float(exposure_scale) - observed_exposure_scale) > 1.0e-9:
            raise ValidationError(f"{label} capture-time effective exposure drifted")
        orientation = values.get("orientation")
        expected_orientations = ({"unverified_requires_packaged_asymmetric_chart"} if standalone else {
            "unverified_requires_packaged_asymmetric_chart",
            "observed_packaged_chart:row_0_top_left_rows_top_to_bottom"})
        if type(orientation) is not str or orientation not in expected_orientations:
            raise ValidationError(f"{label} orientation declaration is invalid or hardcoded as proof")
        synchronized = frame["synchronized_component_capture_identities"]
        if not isinstance(synchronized, list) or not synchronized:
            raise ValidationError(f"{label} has no auxiliary synchronization evidence")
        raw_identity_matched = False
        for identity in synchronized:
            if not isinstance(identity, dict) or set(identity) != {
                    "engine_frame_identity", "capture_serial", "capture_transaction_identity"}:
                raise ValidationError(f"{label} contains incomplete synchronized capture identity")
            identity_values = {}
            for name, readback in identity.items():
                _require_object(
                    readback, f"{label}.synchronized_component_capture_identities.{name}",
                    CLID_RAW_VERIFIED_READBACK_FIELDS, CLID_RAW_VERIFIED_READBACK_FIELDS)
                if (readback.get("state") != "verified"
                        or readback.get("method") != CLID_RAW_RUNTIME_METHODS[name]):
                    raise ValidationError(f"{label} contains unverifiable synchronized capture identity")
                identity_values[name] = readback.get("actual")
            if any(isinstance(value, bool) or not isinstance(value, int) or value < 0
                   for value in identity_values.values()):
                raise ValidationError(f"{label} contains invalid synchronized capture identity")
            if (identity_values["engine_frame_identity"] != engine_frame
                    or identity_values["capture_transaction_identity"] != capture_transaction):
                raise ValidationError(f"{label} raw/auxiliary completed-buffer identities differ")
            if identity_values["capture_serial"] == capture_serial:
                raw_identity_matched = True
        if not raw_identity_matched:
            raise ValidationError(f"{label} raw completed-buffer identity is absent from synchronization evidence")

        optics = frame["pose_light_runtime_readback"]
        try:
            if optics["capture_path"] != "scene-capture":
                raise ValidationError(f"{label} was not observed through scene capture")
            camera = optics["camera"]
            validate_runtime_world_transform(
                camera["actual_world_transform"], f"{label}.camera.actual_world_transform")
            if any(camera["dimensions"][axis]["verdict"] != "pass" for axis in ("width", "height")):
                raise ValidationError(f"{label} runtime dimensions failed")
            if camera["horizontal_fov_degrees"]["verdict"] != "pass":
                raise ValidationError(f"{label} runtime horizontal FOV failed")
            if camera["effective_vertical_fov_degrees"]["verdict"] != "pass":
                raise ValidationError(f"{label} runtime effective vertical FOV failed")
            if camera["aspect_ratio"]["verdict"] != "pass":
                raise ValidationError(f"{label} runtime aspect/VFOV contract failed")
            if optics["spotlight_cone"]["verdict"] != "pass":
                raise ValidationError(f"{label} runtime 30-degree half-angle failed")
            if optics.get("capture_transaction_identity") != capture_transaction:
                raise ValidationError(f"{label} pose/light evidence belongs to another capture")
            for delta_name in (
                    "requested_to_actual_camera_transform_delta",
                    "requested_to_actual_light_transform_delta",
                    "camera_to_light_transform_delta"):
                delta = optics[delta_name]
                if (delta["translation_verdict"] != "pass"
                        or delta["rotation_verdict"] != "pass"):
                    raise ValidationError(f"{label} transform gate failed: {delta_name}")
            light = optics["light"]
            if light["actual_world_transform"]["state"] != "verified":
                raise ValidationError(f"{label} light pose readback is unverified")
            intensity = light["intensity"]
            command = frame["light_command"]
            if standalone:
                if (not isinstance(command, dict)
                        or not isinstance(command.get("enabled"), bool)
                        or isinstance(command.get("intensity"), bool)
                        or not isinstance(command.get("intensity"), (int, float))
                        or not math.isfinite(float(command["intensity"]))
                        or float(command["intensity"]) < 0.0):
                    raise ValidationError(f"{label} standalone light command is invalid")
                expected_intensity = (
                    float(command["intensity"]) if command["enabled"] else 0.0)
            else:
                expected_intensity = float(condition["source_k"]) * float(
                    condition["calibrated_reference_intensity"])
            if (intensity.get("state") != "verified"
                    or abs(float(intensity.get("actual")) - expected_intensity) > 1.0e-6):
                raise ValidationError(f"{label} realized light intensity mismatched")
            if not standalone:
                if (not isinstance(command, dict)
                        or bool(command.get("enabled")) is not (
                            float(condition["source_k"]) > 0.0)
                        or abs(float(command.get("intensity")) - expected_intensity) > 1.0e-6):
                    raise ValidationError(f"{label} commanded light state mismatched")
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, ValidationError):
                raise
            raise ValidationError(f"{label} pose/light readback is incomplete: {exc}") from exc
        if float(frame["policy"]["fixed_global_gain"]) != expected_gain:
            raise ValidationError(f"{label} fixed global gain drifted")
    return True


def make_dataset_config(root, plan):
    channels = plan["capture"]["auxiliary_channels"]
    relative = "inputs/auxiliary_dataset_config.json"
    path = resolve_output(root, relative, "generated_dataset_config")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    value = {
        "schema_version": "1.0.0",
        "trajectory": {"kitti_poses": True},
        "structured_channels": {
            "enabled": True,
            "channels": channels,
            "save_previews": False,
        },
    }
    atomic_write_json(path, value)
    return relative


def condition_input_digest(plan_digest, environment, condition_id, input_hashes):
    return sha256_bytes(canonical_json({
        "plan_digest": plan_digest,
        "environment": environment,
        "condition_id": condition_id,
        "inputs": input_hashes,
    }))


def build_replay_argv(plan, environment, condition_id, path_file, condition_dir,
                      plan_digest, input_digest, dataset_config_file=None, attempt_nonce=None,
                      production_raw=False):
    specs = {item[0]: item[1:] for item in CONDITION_SPECS}
    if condition_id not in specs:
        raise ValidationError(f"unknown condition: {condition_id}")
    ambient_on, source_on = specs[condition_id]
    lighting = plan["lighting"]
    capture = plan["capture"]
    source_k = float(lighting["moving_source_k"]) if source_on else 0.0
    reference = float(lighting["calibrated_reference_intensity"])
    format_truth = PRODUCTION_FORMAT_TRUTH if production_raw else FORMAT_TRUTH
    argv = [
        sys.executable, "examples/flashlight/render_recorded_path.py",
        "--path-file", path_file,
        "--map-path", environment["map_identity"],
        "--output-dir", condition_dir,
        "--fps", "10.0",
        "--width", str(DEFAULT_RENDER_WIDTH),
        "--height", str(DEFAULT_RENDER_HEIGHT),
        "--camera-hfov", "63.0",
        "--camera-vfov", "46.0",
        "--effective-aspect-contract", plan["camera"]["effective_aspect_contract"],
        "--outer-cone-angle", "30.0",
        "--disable-auto-exposure",
        "--rgb-capture-source", "scene-capture",
        "--intensity", repr(source_k * reference),
        "--sequence-run-id", plan["sequence_run_id"],
        "--condition-id", condition_id,
        "--ambient-state", "on" if ambient_on else "off",
        "--source-state", "on" if source_on else "off",
        "--source-k", repr(source_k),
        "--calibrated-reference-intensity", repr(reference),
        "--exposure-contract-intent", "fixed_exposure_requested",
        "--format-truth", format_truth,
        "--plan-digest", plan_digest,
        "--input-digest", input_digest,
    ]
    if attempt_nonce is not None:
        argv.extend(["--attempt-nonce", attempt_nonce])
    if source_on:
        argv.append("--enable-flashlight")
    else:
        argv.append("--disable-flashlight")
    if ambient_on:
        argv.extend(["--scene-light-intensity-scale", repr(float(lighting["ambient_on_scene_light_intensity_scale"]))])
    else:
        argv.append("--disable-scene-lights")
    if dataset_config_file is not None:
        argv.extend(["--dataset-config", dataset_config_file])
    if production_raw:
        policy = validate_synthetic_bayer_policy(plan.get("synthetic_bayer_policy"))
        argv.extend([
            "--rgb-format", "bayer_rggb16le",
            "--synthetic-bayer-fixed-global-gain", repr(float(policy["fixed_global_gain"])),
        ])
        if policy["optional_preview"]:
            argv.append("--raw-preview")
    return argv


def _new_condition(
        condition_id, argv, input_digest, pose_hashes, now, plan, production_raw=False):
    ambient_on, source_on = {item[0]: item[1:] for item in CONDITION_SPECS}[condition_id]
    source_k = float(plan["lighting"]["moving_source_k"]) if source_on else 0.0
    return {
        "condition_id": condition_id,
        "state": "planned",
        "attempt_count": 0,
        "retry_attempt_count": 0,
        "tamper_recovery_count": 0,
        "created_at": now,
        "started_at": None,
        "finished_at": None,
        "diagnostics": [],
        "argv": argv,
        "input_digest": input_digest,
        "pose_hashes": pose_hashes,
        "observed_pose_hashes": [],
        "frame_count": None,
        "artifacts": [],
        "verification_state": "pending",
        "output_path": None,
        "ambient_state": "on" if ambient_on else "off",
        "source_state": "on" if source_on else "off",
        "source_k": source_k,
        "calibrated_reference_intensity": float(plan["lighting"]["calibrated_reference_intensity"]),
        "exposure_contract_intent": "fixed_exposure_requested",
        "camera_intent": copy.deepcopy(plan["camera"]),
        "cone_intent": {"unreal_outer_half_angle_degrees": 30.0},
        "format_truth": PRODUCTION_FORMAT_TRUTH if production_raw else FORMAT_TRUTH,
        "runtime_readback": {"state": "pending", "evidence": None},
        "attempt_nonce": None,
    }


def _default_executor(argv):
    repository = str(Path(__file__).resolve().parents[2])
    return subprocess.run(argv, cwd=repository, check=False).returncode


class CollectionExecutor:
    def __init__(self, plan_file, output_dir, *, dry_run=False, max_attempts=3,
                 production_raw=False, executor=None, atomic_writer=atomic_write_json,
                 now=utc_now, packaged_acceptance_record=None,
                 packaged_acceptance_authority=None, packaged_acceptance_sha256=None):
        self.plan_file = os.path.abspath(plan_file)
        self.plan_dir = os.path.dirname(self.plan_file)
        self.output_dir_arg = output_dir
        self.dry_run = bool(dry_run)
        self.max_attempts = int(max_attempts)
        self.production_raw = bool(production_raw)
        self.executor = executor or _default_executor
        self.atomic_writer = atomic_writer
        self.now = now
        self.packaged_acceptance_record = packaged_acceptance_record
        self.packaged_acceptance_authority = packaged_acceptance_authority
        self.packaged_acceptance_sha256 = packaged_acceptance_sha256
        self.acceptance_record = None
        self.acceptance_record_path = None
        self.acceptance_record_bytes = None
        if self.max_attempts <= 0:
            raise ValidationError("max_attempts must be positive")

    def preflight(self):
        if (not os.path.isfile(self.plan_file) or os.path.islink(self.plan_file)
                or _has_symlink_component(self.plan_file)):
            raise ValidationError("plan must be a regular, non-symlink file")
        with open(self.plan_file, "r", encoding="utf-8") as stream:
            self.plan = validate_plan(json.load(stream))
        if self.production_raw:
            if self.plan.get("capture_mode") != "production_raw":
                raise ValidationError(
                    "--production-raw requires capture_mode=production_raw in the plan")
            validate_synthetic_bayer_policy(self.plan["synthetic_bayer_policy"])
        elif self.plan.get("capture_mode", "preview") != "preview":
            raise ValidationError("production_raw plans require the --production-raw CLI flag")
        # Validate the basename before collection-root creation or any product
        # mutation, then reuse this canonical value for generation and resume.
        self.plan_path = _portable_relative_path(
            os.path.basename(self.plan_file), "plan filename")
        self.plan_digest = sha256_file(self.plan_file)
        if self.packaged_acceptance_sha256 is not None:
            raise ValidationError(
                "a caller-supplied packaged acceptance SHA-256 is not an acceptance authority")
        if bool(self.packaged_acceptance_record) != bool(self.packaged_acceptance_authority):
            raise ValidationError(
                "packaged acceptance record and independent authority file are required together")
        if self.packaged_acceptance_record:
            record_path = os.path.abspath(self.packaged_acceptance_record)
            if (not os.path.isfile(record_path) or os.path.islink(record_path)
                    or _has_symlink_component(record_path)):
                raise ValidationError("packaged acceptance record must be a regular non-symlink file")
            with open(record_path, "rb") as stream:
                self.acceptance_record_bytes = stream.read()
            try:
                record = json.loads(self.acceptance_record_bytes)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValidationError("packaged acceptance record is not valid UTF-8 JSON") from exc
            self.acceptance_record = validate_packaged_acceptance_record(
                record, self.plan["sequence_run_id"], self.plan_digest)
            self.acceptance_record_path = record_path
        self.output_dir = validate_collection_root(self.output_dir_arg)
        self.inputs = {}
        for environment in self.plan["environments"]:
            path = resolve_input(self.plan_dir, environment["path_file"], "environment.path_file")
            recorded = read_recorded_path(path)
            config = None
            hashes = {"path_sha256": sha256_file(path)}
            if environment.get("config_file"):
                config = resolve_input(self.plan_dir, environment["config_file"], "environment.config_file")
                hashes["config_sha256"] = sha256_file(config)
            self.inputs[environment["environment_id"]] = {
                "path": path,
                "config": config,
                "hashes": hashes,
                "pose_hashes": pose_hashes_for_path(recorded),
            }
        self.canonical_input_digest = sha256_bytes(canonical_json({
            "plan_sha256": self.plan_digest,
            "inputs": {
                environment_id: value["hashes"]
                for environment_id, value in sorted(self.inputs.items())
            },
        }))
        if (self.acceptance_record is not None
                and self.acceptance_record["canonical_input_digest"] != self.canonical_input_digest):
            raise ValidationError("packaged acceptance canonical input digest does not match")
        return self

    def _acceptance_authority_path(self):
        parent = os.path.dirname(self.output_dir)
        if _has_symlink_component(parent):
            raise ValidationError("packaged acceptance authority parent must not contain symlinks")
        root_identity = sha256_bytes(os.path.realpath(self.output_dir).encode("utf-8"))
        return os.path.join(
            parent, f"{PACKAGED_ACCEPTANCE_AUTHORITY_PREFIX}{root_identity}.json")

    def _collection_output_identity(self):
        outputs = []
        for environment in self.manifest["environments"]:
            for condition in environment["conditions"]:
                outputs.append({
                    "environment_id": environment["environment_id"],
                    "condition_id": condition["condition_id"],
                    "input_digest": condition["input_digest"],
                    "output_path": condition["output_path"],
                    "artifacts": condition["artifacts"],
                })
        return sha256_bytes(canonical_json(outputs))

    def _verify_acceptance_artifact(self, artifact):
        # Evidence paths are anchored beside the canonical sibling authority,
        # not beside the verbatim record copy inside the collection tree. This
        # stable base survives resume without weakening path/hash validation.
        path = resolve_input(
            os.path.dirname(self._acceptance_authority_path()), artifact["path"],
            "packaged acceptance evidence artifact")
        return (os.path.getsize(path) == artifact["size_bytes"]
                and sha256_file(path) == artifact["sha256"])

    def _verify_packaged_acceptance_authority(self):
        if self.acceptance_record is None:
            return False
        expected_authority = self._acceptance_authority_path()
        supplied_authority = os.path.abspath(self.packaged_acceptance_authority)
        if os.path.realpath(supplied_authority) != os.path.realpath(expected_authority):
            raise ValidationError("packaged acceptance authority is not the canonical sibling authority")
        if os.path.islink(supplied_authority) or _has_symlink_component(supplied_authority):
            raise ValidationError("packaged acceptance authority must not use symlinks")
        fd = os.open(supplied_authority, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise ValidationError(
                    "packaged acceptance authority must be a single-link 0600 file owned by this user")
            with os.fdopen(fd, "r", encoding="utf-8") as stream:
                fd = None
                authority = json.load(stream)
        finally:
            if fd is not None:
                os.close(fd)
        fields = {
            "schema_version", "authority_type", "issued_at", "collection_root_sha256",
            "acceptance_record_sha256", "canonical_plan_sha256",
            "canonical_input_digest", "collection_output_identity", "verifier_identity",
        }
        _require_object(authority, "packaged acceptance authority", fields, fields)
        if (authority["schema_version"] != SCHEMA_VERSION
                or authority["authority_type"] != PACKAGED_ACCEPTANCE_AUTHORITY_TYPE):
            raise ValidationError("packaged acceptance authority identity is unsupported")
        _require_string(authority["issued_at"], "packaged acceptance authority issued_at")
        record = self.acceptance_record
        output_identity = self._collection_output_identity()
        expected = {
            "collection_root_sha256": sha256_bytes(
                os.path.realpath(self.output_dir).encode("utf-8")),
            "acceptance_record_sha256": sha256_file(self.acceptance_record_path),
            "canonical_plan_sha256": self.plan_digest,
            "canonical_input_digest": self.canonical_input_digest,
            "collection_output_identity": output_identity,
            "verifier_identity": record["verifier_identity"],
        }
        for field, value in expected.items():
            if authority[field] != value:
                raise ValidationError(f"packaged acceptance authority {field} does not match")
        if record["collection_identity"] != {
                "collection_root_sha256": expected["collection_root_sha256"],
                "output_manifest_sha256": output_identity}:
            raise ValidationError("packaged acceptance collection/output identity does not match")
        artifacts = [record["acceptance_evidence_manifest"]]
        artifacts.extend(
            artifact for gate in record["gates"].values() for artifact in gate["artifacts"])
        if not all(self._verify_acceptance_artifact(artifact) for artifact in artifacts):
            raise ValidationError("packaged acceptance evidence artifact hash or size does not match")
        # Orientation is never inferred from the renderer declaration: it must
        # be an accepted gate with at least one independently hashed artifact.
        orientation = record["gates"]["asymmetric_chart_orientation"]
        if orientation["accepted"] and not orientation["artifacts"]:
            raise ValidationError("asymmetric chart orientation lacks bound evidence")
        return all(gate["accepted"] for gate in record["gates"].values())

    def _write_manifest(self):
        self.manifest["updated_at"] = self.now()
        self.atomic_writer(os.path.join(self.output_dir, MANIFEST_FILE), self.manifest)

    def _receipt_key(self, environment_id, condition_id):
        return f"{environment_id}/{condition_id}"

    def _load_attempt_ledger(self):
        path = self._attempt_authority_path()
        if not os.path.lexists(path):
            self.attempt_ledger = {
                "schema_version": SCHEMA_VERSION, "owner": OWNER_ID, "receipts": {}}
            return
        if os.path.islink(path) or _has_symlink_component(path):
            raise ValidationError("attempt authority must be a regular, non-symlink file")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise ValidationError(
                    "attempt authority must be a single-link 0600 file owned by this user")
            with os.fdopen(fd, "r", encoding="utf-8") as stream:
                fd = None
                ledger = json.load(stream)
        finally:
            if fd is not None:
                os.close(fd)
        _require_object(
            ledger, "attempt ledger", {"schema_version", "owner", "receipts"},
            {"schema_version", "owner", "receipts"})
        if ledger["schema_version"] != SCHEMA_VERSION or ledger["owner"] != OWNER_ID:
            raise ValidationError("attempt ledger identity is not supported")
        if not isinstance(ledger["receipts"], dict):
            raise ValidationError("attempt ledger receipts must be an object")
        valid_keys = {
            self._receipt_key(environment["environment_id"], condition_id)
            for environment in self.plan["environments"] for condition_id in CONDITION_IDS}
        for key, receipt in ledger["receipts"].items():
            if key not in valid_keys:
                raise ValidationError(f"attempt ledger contains unknown receipt: {key}")
            _require_object(
                receipt, f"attempt ledger receipt {key}",
                {"nonce", "state", "metadata_sha256", "artifacts_sha256"},
                {"nonce", "state", "metadata_sha256", "artifacts_sha256"})
            if (not isinstance(receipt["nonce"], str) or len(receipt["nonce"]) != 64
                    or any(character not in "0123456789abcdef" for character in receipt["nonce"])):
                raise ValidationError(f"attempt ledger receipt {key} has an invalid nonce")
            if receipt["state"] not in ("issued", "accepted"):
                raise ValidationError(f"attempt ledger receipt {key} has an invalid state")
            for field in ("metadata_sha256", "artifacts_sha256"):
                value = receipt[field]
                if value is not None and not _is_sha256(value):
                    raise ValidationError(f"attempt ledger receipt {key}.{field} is invalid")
            if receipt["state"] == "issued" and any(
                    receipt[field] is not None for field in ("metadata_sha256", "artifacts_sha256")):
                raise ValidationError(f"issued attempt ledger receipt {key} cannot assert outputs")
            if receipt["state"] == "accepted" and any(
                    receipt[field] is None for field in ("metadata_sha256", "artifacts_sha256")):
                raise ValidationError(f"accepted attempt ledger receipt {key} lacks output provenance")
        self.attempt_ledger = ledger

    def _write_attempt_ledger(self):
        self.atomic_writer(self._attempt_authority_path(), self.attempt_ledger)

    def _attempt_authority_path(self):
        # Attempt issuance is anchored outside the mutable collection tree.
        # Collection-state mutation therefore cannot mint an accepted nonce.
        parent = os.path.dirname(self.output_dir)
        if _has_symlink_component(parent):
            raise ValidationError("attempt authority parent must not contain symlinks")
        identity = sha256_bytes(os.path.realpath(self.output_dir).encode("utf-8"))
        return os.path.join(parent, f"{ATTEMPT_AUTHORITY_PREFIX}{identity}.json")

    def _load_or_initialize_manifest(self, dataset_config_relative):
        path = os.path.join(self.output_dir, MANIFEST_FILE)
        now = self.now()
        if os.path.lexists(path):
            if os.path.islink(path) or not os.path.isfile(path):
                raise ValidationError("sequence manifest must be a regular, non-symlink file")
            with open(path, "r", encoding="utf-8") as stream:
                loaded = json.load(stream)
            manifest = validate_sequence_manifest(
                loaded, self.plan, self.plan_digest,
                self.inputs | {"plan_path": self.plan_path})
            self.manifest = manifest
            acceptance = manifest["external_packaged_acceptance"]
            if acceptance["state"] == "verified":
                if not all(
                        self._condition_is_verified(condition)
                        for environment in manifest["environments"]
                        for condition in environment["conditions"]):
                    raise ValidationError(
                        "stored packaged acceptance output/evidence identity no longer verifies")
                acceptance_path = resolve_output(
                    self.output_dir, acceptance["path"], "external packaged acceptance")
                if (os.path.islink(acceptance_path) or not os.path.isfile(acceptance_path)
                        or sha256_file(acceptance_path) != acceptance["sha256"]):
                    raise ValidationError("stored packaged acceptance record failed its SHA-256 gate")
                with open(acceptance_path, "rb") as stream:
                    stored_record_bytes = stream.read()
                if (self.acceptance_record_bytes is not None
                        and self.acceptance_record_bytes != stored_record_bytes):
                    raise ValidationError(
                        "supplied packaged acceptance record differs from verified stored bytes")
                try:
                    stored_record = json.loads(stored_record_bytes)
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValidationError(
                        "stored packaged acceptance record is not valid UTF-8 JSON") from exc
                self.acceptance_record = validate_packaged_acceptance_record(
                    stored_record, self.plan["sequence_run_id"], self.plan_digest)
                self.acceptance_record_bytes = stored_record_bytes
                self.acceptance_record_path = acceptance_path
                authority_path = self._acceptance_authority_path()
                if (os.path.basename(authority_path) != acceptance["authority_path"]
                        or os.path.islink(authority_path) or not os.path.isfile(authority_path)
                        or sha256_file(authority_path) != acceptance["authority_sha256"]):
                    raise ValidationError("stored packaged acceptance authority failed its identity/hash gate")
                if self.packaged_acceptance_authority is not None and os.path.realpath(
                        os.path.abspath(self.packaged_acceptance_authority)) != os.path.realpath(
                            authority_path):
                    raise ValidationError("supplied packaged acceptance authority is not the stored authority")
                self.packaged_acceptance_authority = authority_path
                if (self.acceptance_record["verifier_identity"]["identity"]
                        != acceptance["verifier_identity"]):
                    raise ValidationError("stored packaged acceptance verifier identity does not match")
                if not self._verify_packaged_acceptance_authority():
                    raise ValidationError("stored packaged acceptance gates are no longer all accepted")
            expected_format = PRODUCTION_FORMAT_TRUTH if self.production_raw else FORMAT_TRUTH
            if manifest["format_truth"] != expected_format:
                raise ValidationError(
                    "existing manifest capture mode does not match --production-raw request")
        else:
            manifest = {
                "schema_version": SCHEMA_VERSION,
                "document_type": DOCUMENT_TYPE,
                "sequence_run_id": self.plan["sequence_run_id"],
                "state": "planned",
                "created_at": now,
                "updated_at": now,
                "completed_at": None,
                "plan_path": self.plan_path,
                "plan_sha256": self.plan_digest,
                "format_truth": (
                    PRODUCTION_FORMAT_TRUTH if self.production_raw else FORMAT_TRUTH),
                "non_official_format_compatibility_statement": self.plan["non_official_format_compatibility_statement"],
                "production_raw_backend_verified": False,
                "external_packaged_acceptance": {
                    "state": "pending", "path": None, "sha256": None,
                    "authority_path": None, "authority_sha256": None,
                    "verifier_identity": None},
                "camera": camera_manifest_intent(self.plan),
                "capture": copy.deepcopy(self.plan["capture"]),
                "lighting": copy.deepcopy(self.plan["lighting"]),
                "environments": [],
            }
        manifest["plan_sha256"] = self.plan_digest
        manifest["non_official_format_compatibility_statement"] = self.plan[
            "non_official_format_compatibility_statement"]
        previous_camera_readback = manifest.get("camera", {}).get(
            "runtime_readback", {"state": "pending", "evidence": None})
        manifest["camera"] = camera_manifest_intent(self.plan)
        manifest["camera"]["runtime_readback"] = previous_camera_readback
        manifest["capture"] = copy.deepcopy(self.plan["capture"])
        manifest["lighting"] = copy.deepcopy(self.plan["lighting"])
        by_environment = {item["environment_id"]: item for item in manifest["environments"]}
        manifest["environments"] = []
        for environment in self.plan["environments"]:
            env_id = environment["environment_id"]
            environment_output = environment["output_path"]
            env_record = by_environment.get(env_id)
            if env_record is None:
                env_record = {
                    "environment_id": env_id,
                    "map_identity": environment["map_identity"],
                    "path_file": environment["path_file"],
                    "path_sha256": self.inputs[env_id]["hashes"]["path_sha256"],
                    "config_file": environment.get("config_file"),
                    "config_sha256": self.inputs[env_id]["hashes"].get("config_sha256"),
                    "output_path": environment_output,
                    "state": "planned",
                    "conditions": [],
                }
            manifest["environments"].append(env_record)
            env_record.update({
                "map_identity": environment["map_identity"],
                "path_file": environment["path_file"],
                "path_sha256": self.inputs[env_id]["hashes"]["path_sha256"],
                "config_file": environment.get("config_file"),
                "config_sha256": self.inputs[env_id]["hashes"].get("config_sha256"),
                "output_path": environment_output,
            })
            by_condition = {item["condition_id"]: item for item in env_record["conditions"]}
            env_record["conditions"] = []
            for condition_id in CONDITION_IDS:
                condition_output = f"{environment_output}/{condition_id}"
                digest = condition_input_digest(
                    self.plan_digest, environment, condition_id, self.inputs[env_id]["hashes"])
                replay_dataset_config = self.inputs[env_id]["config"]
                if replay_dataset_config is None and dataset_config_relative:
                    replay_dataset_config = resolve_output(
                        self.output_dir, dataset_config_relative, "generated_dataset_config")
                argv = build_replay_argv(
                    self.plan, environment, condition_id, self.inputs[env_id]["path"],
                    resolve_output(self.output_dir, condition_output, "condition.output_path"),
                    self.plan_digest, digest,
                    replay_dataset_config,
                    production_raw=self.production_raw)
                condition = by_condition.get(condition_id)
                if condition is None:
                    condition = _new_condition(
                        condition_id, argv, digest, self.inputs[env_id]["pose_hashes"], now,
                        self.plan, production_raw=self.production_raw)
                    condition["output_path"] = condition_output
                else:
                    # argv is untrusted provenance.  It is never used to construct
                    # the command and is overwritten from the current plan here.
                    condition["argv"] = argv
                    condition["output_path"] = condition_output
                    intent = _new_condition(
                        condition_id, argv, digest, self.inputs[env_id]["pose_hashes"], now,
                        self.plan, production_raw=self.production_raw)
                    for field in (
                            "ambient_state", "source_state", "source_k",
                            "calibrated_reference_intensity", "exposure_contract_intent",
                            "camera_intent", "cone_intent", "format_truth"):
                        condition[field] = intent[field]
                    if condition["state"] == "running":
                        condition["state"] = "interrupted"
                        condition["finished_at"] = now
                        condition["diagnostics"].append("stale running condition marked interrupted during resume")
                    if condition.get("input_digest") != digest:
                        condition.update({
                            "state": "planned", "input_digest": digest,
                            "attempt_count": 0, "retry_attempt_count": 0,
                            "frame_count": None, "artifacts": [], "verification_state": "pending",
                            "pose_hashes": self.inputs[env_id]["pose_hashes"],
                            "observed_pose_hashes": [],
                            "runtime_readback": {"state": "pending", "evidence": None},
                        })
                env_record["conditions"].append(condition)
        self.manifest = manifest

    def _condition_is_verified(self, condition):
        if (condition.get("state") != "complete"
                or condition.get("verification_state") != "verified"):
            return False
        verified, _ = self._verify_replay_evidence(condition, require_manifest_match=True)
        return verified

    def _result_code(self, result):
        if isinstance(result, int):
            return result
        if isinstance(result, dict):
            return int(result.get("returncode", 0))
        return int(getattr(result, "returncode", 0))

    def _verify_replay_evidence(self, condition, *, require_manifest_match):
        condition_dir = resolve_output(self.output_dir, condition["output_path"], "condition.output_path")
        expected_pose_hashes = list(condition["pose_hashes"])
        environment_id = next(
            environment["environment_id"] for environment in self.manifest["environments"]
            if any(item is condition for item in environment["conditions"]))
        receipt_key = self._receipt_key(environment_id, condition["condition_id"])
        receipt = self.attempt_ledger["receipts"].get(receipt_key)
        expected_receipt_state = "accepted" if require_manifest_match else "issued"
        if (not isinstance(receipt, dict) or receipt.get("state") != expected_receipt_state
                or receipt.get("nonce") != condition.get("attempt_nonce")):
            return False, "manifest nonce has no matching orchestrator attempt receipt"
        metadata_path = os.path.join(condition_dir, "metadata.json")
        if (not os.path.isfile(metadata_path) or os.path.islink(metadata_path)
                or _has_symlink_component(metadata_path)):
            return False, "executor produced no regular replay metadata pose evidence"
        try:
            with open(metadata_path, "r", encoding="utf-8") as stream:
                metadata = json.load(stream)
            if not isinstance(metadata, dict):
                raise ValidationError("replay metadata must be an object")
            if metadata.get("schema_version") != SCHEMA_VERSION:
                raise ValidationError(f"replay metadata schema_version must be exactly {SCHEMA_VERSION}")
            for field in ("render", "collection_provenance", "observed_pose_evidence"):
                if field not in metadata:
                    raise ValidationError(f"replay metadata is missing {field}")
            render = metadata["render"]
            provenance = metadata["collection_provenance"]
            evidence = metadata["observed_pose_evidence"]
            if not isinstance(render, dict) or not isinstance(provenance, dict):
                raise ValidationError("replay metadata render/provenance must be objects")
            _require_object(
                evidence, "observed_pose_evidence", {"state", "source", "pose_hashes", "poses"},
                {"state", "source", "pose_hashes", "poses"})
            if evidence["state"] != "verified" or evidence["source"] != "runtime_world_transform_readback":
                raise ValidationError("observed pose evidence is not a verified runtime readback")
            observed_pose_hashes = evidence["pose_hashes"]
            if not isinstance(observed_pose_hashes, list) or not all(
                    _is_sha256(item) for item in observed_pose_hashes):
                raise ValidationError("observed pose hashes must be SHA-256 digests")
            result_frame_count = _require_integer(
                render.get("frame_count"), "replay metadata render.frame_count", minimum=0)
            observed_poses = evidence["poses"]
            if not isinstance(observed_poses, list):
                raise ValidationError("observed poses must be an array")
            independently_hashed = []
            for index, pose in enumerate(observed_poses):
                canonical = canonical_pose(pose, f"observed_pose_evidence.poses[{index}]")
                if pose != canonical:
                    raise ValidationError("observed poses must use exact canonical fields and values")
                independently_hashed.append(sha256_bytes(canonical_json(canonical)))
            if observed_pose_hashes != independently_hashed:
                raise ValidationError("observed pose hashes do not match independently hashed readbacks")
            nonce = condition.get("attempt_nonce")
            if not isinstance(nonce, str) or len(nonce) != 64:
                raise ValidationError("condition has no accepted orchestrator attempt nonce")
            identity = {
                "sequence_run_id": self.plan["sequence_run_id"],
                "condition_id": condition["condition_id"],
                "ambient_state": condition["ambient_state"],
                "source_state": condition["source_state"],
                "source_k": condition["source_k"],
                "calibrated_reference_intensity": condition["calibrated_reference_intensity"],
                "exposure_contract_intent": condition["exposure_contract_intent"],
                "camera_intent": condition["camera_intent"],
                "cone_intent": condition["cone_intent"],
                "format_truth": condition["format_truth"],
                "plan_digest": self.plan_digest,
                "input_digest": condition["input_digest"],
                "attempt_nonce": nonce,
            }
            _require_object(provenance, "collection_provenance", set(identity), set(identity))
            if provenance != identity:
                raise ValidationError("replay metadata provenance is not the exact canonical attempt identity")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return False, f"invalid executor-produced pose evidence: {exc}"
        artifacts = artifact_records(condition_dir)
        production_raw = condition["format_truth"] == PRODUCTION_FORMAT_TRUTH
        if production_raw:
            try:
                validate_production_raw_outputs(
                    metadata, condition_dir, self.plan["synthetic_bayer_policy"],
                    int(result_frame_count), condition)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                return False, f"invalid production raw evidence: {exc}"
            raw_dir = os.path.join(condition_dir, "frames", "raw_bayer")
            rgb_frames = sorted(Path(raw_dir).glob("frame_*.bayer16le")) if os.path.isdir(raw_dir) else []
            expected_names = [
                f"frame_{index:04d}.bayer16le" for index in range(int(result_frame_count))]
        else:
            rgb_dir = os.path.join(condition_dir, "frames", "rgb")
            rgb_frames = sorted(Path(rgb_dir).glob("frame_*.png")) if os.path.isdir(rgb_dir) else []
            expected_names = [f"frame_{index:04d}.png" for index in range(int(result_frame_count))]
        runtime_readback = {
            "state": "observed",
            "evidence": {
                "path": "metadata.json", "sha256": sha256_file(metadata_path),
                "source": evidence["source"],
                "attempt_nonce": condition["attempt_nonce"],
            },
        }
        if not artifacts:
            return False, "executor produced no verifiable artifacts"
        if int(result_frame_count) != len(expected_pose_hashes):
            return False, "frame count does not match recorded-path pose count"
        if len(rgb_frames) != int(result_frame_count) or any(
                path.is_symlink() or not path.is_file() for path in rgb_frames):
            return False, "RGB artifact count does not match replay metadata frame count"
        if [path.name for path in rgb_frames] != expected_names:
            return False, "RGB artifacts do not have the exact per-index frame set"
        if list(observed_pose_hashes) != expected_pose_hashes:
            return False, "per-index pose hashes do not match the recorded path"
        if not verify_artifact_records(condition_dir, artifacts):
            return False, "artifact checksum verification failed"
        metadata_sha256 = sha256_file(metadata_path)
        artifacts_sha256 = sha256_bytes(canonical_json(artifacts))
        if require_manifest_match:
            if (condition.get("frame_count") != int(result_frame_count)
                    or condition.get("artifacts") != artifacts
                    or condition.get("observed_pose_hashes") != list(observed_pose_hashes)
                    or condition.get("runtime_readback") != runtime_readback
                    or receipt.get("metadata_sha256") != metadata_sha256
                    or receipt.get("artifacts_sha256") != artifacts_sha256):
                return False, "manifest completion evidence does not exactly match replay outputs"
        else:
            condition["frame_count"] = int(result_frame_count)
            condition["artifacts"] = artifacts
            condition["observed_pose_hashes"] = list(observed_pose_hashes)
            condition["runtime_readback"] = runtime_readback
            self.attempt_ledger["receipts"][receipt_key] = {
                "nonce": condition["attempt_nonce"], "state": "accepted",
                "metadata_sha256": metadata_sha256,
                "artifacts_sha256": artifacts_sha256,
            }
            self._write_attempt_ledger()
        return True, None

    def _verify_completed_attempt(self, condition, result):
        del result
        return self._verify_replay_evidence(condition, require_manifest_match=False)

    def _update_environment_state(self, env_record):
        states = [condition["state"] for condition in env_record["conditions"]]
        if all(state == "complete" for state in states):
            counts = {condition["frame_count"] for condition in env_record["conditions"]}
            poses = {tuple(condition["observed_pose_hashes"]) for condition in env_record["conditions"]}
            verified = all(condition["verification_state"] == "verified" for condition in env_record["conditions"])
            env_record["state"] = "complete" if len(counts) == 1 and len(poses) == 1 and verified else "failed"
            if env_record["state"] == "failed":
                for condition in env_record["conditions"]:
                    condition["diagnostics"].append("four-condition equal-count/pose/artifact sequence verification failed")
        elif any(state == "failed" for state in states):
            env_record["state"] = "failed"
        elif any(state in ("running", "interrupted") for state in states):
            env_record["state"] = "running"
        else:
            env_record["state"] = "planned"

    def _finalize_camera_runtime_evidence(self):
        observations = []
        for environment in self.manifest["environments"]:
            for condition in environment["conditions"]:
                metadata_path = resolve_output(
                    self.output_dir, f"{condition['output_path']}/metadata.json",
                    "condition metadata")
                with open(metadata_path, "r", encoding="utf-8") as stream:
                    frames = json.load(stream)["production_raw"]["frame_evidence"]
                for frame in frames:
                    camera = frame["pose_light_runtime_readback"]["camera"]
                    capture_readbacks = frame["capture_runtime_evidence"]["readbacks"]
                    observations.append({
                        "width": camera["dimensions"]["width"]["actual_readback"],
                        "height": camera["dimensions"]["height"]["actual_readback"],
                        "horizontal_fov_degrees": camera["horizontal_fov_degrees"]["actual_readback"],
                        "effective_vertical_fov_degrees": camera[
                            "effective_vertical_fov_degrees"]["actual_readback"],
                        "aspect_ratio": camera["aspect_ratio"]["actual_readback"],
                        "capture_pre_exposure": capture_readbacks[
                            "capture_pre_exposure"]["actual"],
                        "capture_exposure_scale": capture_readbacks[
                            "capture_exposure_scale"]["actual"],
                    })
        if not observations or any(item != observations[0] for item in observations[1:]):
            raise ValidationError("top-level camera runtime evidence differs across frames or conditions")
        self.manifest["camera"]["runtime_readback"] = {
            "state": "observed",
            "evidence": observations[0] | {"observation_count": len(observations)},
        }

    def run(self):
        self.preflight()
        root = self.output_dir
        if os.path.lexists(root) and not os.path.isdir(root):
            raise ValidationError("collection root exists but is not a directory")
        # Creating a directory is unavoidable in order to acquire the
        # cooperative lock.  No marker or collection product is written yet.
        os.makedirs(root, mode=0o700, exist_ok=True)
        with CollectionRootLock(root):
            dataset_config_relative = "inputs/auxiliary_dataset_config.json"
            self._load_attempt_ledger()
            self._load_or_initialize_manifest(dataset_config_relative)
            # Reopen and independently validate all asserted completion before
            # any generated config, owner marker, or manifest is replaced.
            for environment in self.manifest["environments"]:
                for condition in environment["conditions"]:
                    if (condition["state"] == "complete"
                            or condition["verification_state"] == "verified"):
                        self._condition_is_verified(condition)
            initialize_collection_root(root)
            make_dataset_config(root, self.plan)
            if self.acceptance_record is not None:
                acceptance_copy = os.path.join(
                    root, "inputs", "packaged_raw_acceptance.json")
                # The authority binds bytes, not a parsed JSON value. Preserve
                # those exact bytes so the manifest path and authority digest
                # name one and the same immutable representation.
                atomic_write_bytes(acceptance_copy, self.acceptance_record_bytes)
                self.acceptance_record_path = acceptance_copy
            if not os.path.exists(self._attempt_authority_path()):
                self._write_attempt_ledger()
            self._write_manifest()
            if self.dry_run:
                for environment in self.manifest["environments"]:
                    for condition in environment["conditions"]:
                        print(json.dumps(condition["argv"]))
                return self.manifest
            self.manifest["state"] = "running"
            if self.production_raw:
                self.manifest["production_raw_backend_verified"] = False
            self._write_manifest()
            for environment in self.manifest["environments"]:
                for condition in environment["conditions"]:
                    if self._condition_is_verified(condition):
                        continue
                    if condition["state"] == "complete":
                        condition["state"] = "planned"
                        condition["verification_state"] = "invalid"
                        condition["retry_attempt_count"] = 0
                        condition["tamper_recovery_count"] += 1
                        condition["observed_pose_hashes"] = []
                        condition["runtime_readback"] = {"state": "pending", "evidence": None}
                        condition["diagnostics"].append("resume verification failed; condition scheduled for retry")
                    while (not self._condition_is_verified(condition)
                           and condition["retry_attempt_count"] < self.max_attempts):
                        planned = next(
                            item for item in self.plan["environments"]
                            if item["environment_id"] == environment["environment_id"])
                        nonce = secrets.token_hex(32)
                        condition["attempt_nonce"] = nonce
                        receipt_key = self._receipt_key(
                            environment["environment_id"], condition["condition_id"])
                        self.attempt_ledger["receipts"][receipt_key] = {
                            "nonce": nonce, "state": "issued",
                            "metadata_sha256": None, "artifacts_sha256": None,
                        }
                        self._write_attempt_ledger()
                        condition["argv"] = build_replay_argv(
                            self.plan, planned, condition["condition_id"],
                            self.inputs[environment["environment_id"]]["path"],
                            resolve_output(
                                self.output_dir, condition["output_path"],
                                "condition.output_path"),
                            self.plan_digest, condition["input_digest"],
                            self.inputs[environment["environment_id"]]["config"]
                            or resolve_output(
                                self.output_dir, dataset_config_relative,
                                "generated_dataset_config"),
                            attempt_nonce=nonce,
                            production_raw=self.production_raw)
                        condition["state"] = "running"
                        condition["attempt_count"] += 1
                        condition["retry_attempt_count"] += 1
                        condition["started_at"] = self.now()
                        condition["finished_at"] = None
                        self._write_manifest()
                        try:
                            result = self.executor(list(condition["argv"]))
                            code = self._result_code(result)
                            if code != 0:
                                raise CollectionError(f"executor exited with status {code}")
                            verified, diagnostic = self._verify_completed_attempt(condition, result)
                            if not verified:
                                raise CollectionError(diagnostic)
                            condition["state"] = "complete"
                            condition["verification_state"] = "verified"
                        except (KeyboardInterrupt, SystemExit):
                            condition["state"] = "interrupted"
                            condition["verification_state"] = "pending"
                            condition["diagnostics"].append("executor interrupted")
                            condition["finished_at"] = self.now()
                            self._write_manifest()
                            raise
                        except Exception as exc:
                            condition["state"] = "failed"
                            condition["verification_state"] = "failed"
                            condition["observed_pose_hashes"] = []
                            condition["runtime_readback"] = {"state": "pending", "evidence": None}
                            condition["diagnostics"].append(str(exc))
                        condition["finished_at"] = self.now()
                        self._update_environment_state(environment)
                        self._write_manifest()
                    if not self._condition_is_verified(condition):
                        condition["state"] = "failed"
                        condition["verification_state"] = "failed"
                        if not condition["diagnostics"] or condition["diagnostics"][-1] != "maximum attempts exhausted":
                            condition["diagnostics"].append("maximum attempts exhausted")
                        self._write_manifest()
                self._update_environment_state(environment)
                self._write_manifest()
            if all(environment["state"] == "complete" for environment in self.manifest["environments"]):
                self.manifest["state"] = "complete"
                self.manifest["completed_at"] = self.now()
                if self.production_raw:
                    self._finalize_camera_runtime_evidence()
                acceptance_verified = bool(
                    self.production_raw and self._verify_packaged_acceptance_authority())
                if acceptance_verified:
                    acceptance_digest = sha256_file(self.acceptance_record_path)
                    self.manifest["external_packaged_acceptance"] = {
                        "state": "verified",
                        "path": "inputs/packaged_raw_acceptance.json",
                        "sha256": acceptance_digest,
                        "authority_path": os.path.basename(self.packaged_acceptance_authority),
                        "authority_sha256": sha256_file(self.packaged_acceptance_authority),
                        "verifier_identity": self.acceptance_record[
                            "verifier_identity"]["identity"],
                    }
                self.manifest["production_raw_backend_verified"] = acceptance_verified
            else:
                self.manifest["state"] = "failed"
            self._write_manifest()
            return self.manifest


def audit_existing_collection(collection_root, plan_file=None):
    """Read-only canonical validation of an existing production collection.

    This deliberately reuses the resume validators, accepted-attempt authority,
    artifact/sidecar verification, and packaged acceptance authority checks.
    No collection files or authority records are created or replaced.
    """
    root = validate_collection_root(collection_root)
    manifest_path = os.path.join(root, MANIFEST_FILE)
    if (not os.path.isfile(manifest_path) or os.path.islink(manifest_path)
            or _has_symlink_component(manifest_path)):
        raise ValidationError("sequence manifest must be a regular, non-symlink file")
    with open(manifest_path, "r", encoding="utf-8") as stream:
        untrusted_manifest = json.load(stream)
    if not isinstance(untrusted_manifest, dict):
        raise ValidationError("manifest must be an object")
    declared_plan_path = _portable_relative_path(
        untrusted_manifest.get("plan_path"), "manifest.plan_path")
    if plan_file is None:
        plan_file = resolve_input(
            os.path.dirname(root), declared_plan_path, "manifest.plan_path")
    executor = CollectionExecutor(
        plan_file, root, production_raw=True)
    executor.preflight()
    if executor.plan_path != declared_plan_path:
        raise ValidationError("supplied plan basename does not match manifest.plan_path")
    executor._load_attempt_ledger()
    executor._load_or_initialize_manifest(None)
    conditions_verified = all(
        executor._condition_is_verified(condition)
        for environment in executor.manifest["environments"]
        for condition in environment["conditions"])
    if not conditions_verified:
        raise ValidationError("one or more collection conditions failed canonical evidence validation")
    if executor.manifest["state"] != "complete" or not all(
            environment["state"] == "complete"
            for environment in executor.manifest["environments"]):
        raise ValidationError("collection manifest is not canonically complete")
    acceptance = executor.manifest["external_packaged_acceptance"]
    acceptance_verified = bool(
        executor.manifest["production_raw_backend_verified"]
        and acceptance["state"] == "verified"
        and executor.acceptance_record is not None)
    orientation_observed = bool(
        acceptance_verified
        and executor.acceptance_record["gates"]["asymmetric_chart_orientation"]["accepted"]
        and executor.acceptance_record["gates"]["asymmetric_chart_orientation"]["artifacts"])
    return {
        "manifest": executor.manifest,
        "canonical_evidence_verified": True,
        "external_acceptance_verified": acceptance_verified,
        "orientation_observed": orientation_observed,
        "acceptance_verifier_identity": acceptance.get("verifier_identity"),
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--production-raw", action="store_true")
    parser.add_argument("--packaged-acceptance-record")
    parser.add_argument("--packaged-acceptance-authority")
    parser.add_argument("--packaged-acceptance-sha256")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        manifest = CollectionExecutor(
            args.plan, args.output_dir, dry_run=args.dry_run,
            max_attempts=args.max_attempts, production_raw=args.production_raw,
            packaged_acceptance_record=args.packaged_acceptance_record,
            packaged_acceptance_authority=args.packaged_acceptance_authority,
            packaged_acceptance_sha256=args.packaged_acceptance_sha256).run()
    except (OSError, ValueError, CollectionError) as exc:
        print(f"spear collect: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        return 0
    if manifest["state"] != "complete":
        print("spear collect: collection did not complete", file=sys.stderr)
        return 1
    if args.production_raw and not manifest.get("production_raw_backend_verified", False):
        print(
            "spear collect: production raw output is not accepted: backend verification "
            "and external packaged acceptance must both pass",
            file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
