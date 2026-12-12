#!/usr/bin/env python3
"""Bounded, resumable static CLID-simulation dataset capture.

The command is deliberately an orchestration layer around the existing SPEAR
capture primitives.  It never edits Unreal assets and it never starts the
viewer implicitly.  ``plan`` and ``capture --dry-run`` are safe on machines
without Unreal or the calibrated camera rig.

Examples::

    python examples/flashlight/clid_sim_capture.py plan --pilot
    python examples/flashlight/clid_sim_capture.py preflight --dry-run
    python examples/flashlight/clid_sim_capture.py capture --pilot
    python examples/flashlight/clid_sim_capture.py capture --qa
    python examples/flashlight/clid_sim_capture.py capture --production
    python examples/flashlight/clid_sim_capture.py audit
    python examples/flashlight/clid_sim_capture.py viewer --bind 127.0.0.1
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import hashlib
import json
import math
import os
import re
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Iterable, Mapping

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(REPO) not in sys.path:
    # When invoked as ``python examples/flashlight/clid_sim_capture.py`` the
    # interpreter puts examples/flashlight, not the repository root, on
    # sys.path.  The explicit viewer subcommand imports the repo-local
    # examples.clid_sim_dataset package, so bootstrap that root here.
    sys.path.insert(0, str(REPO))

import clid_sim_dataset as dataset


DEFAULT_ROOT = Path("/mnt/share/local/eph/clid-sim-dataset")
DEFAULT_RIG = Path("/home/yashturkar/Downloads/camera-rig_20260816_145419")
DEFAULT_EDITOR = Path("/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor")
DEFAULT_CURVE = None
DEFAULT_BATCH_SIZE = 10
DEFAULT_MAX_RETRIES = 1
POSE_HEIGHT_ABOVE_FLOOR_CM = 100.0
POSE_MIN_SEPARATION_CM = 75.0
POSE_CLEARANCE_CM = 30.0
# Bounds for the world-bounds fallback's interior acceptance gate.  These are
# deliberately conservative for the three packaged environments: a camera
# must have a colliding ceiling 20--1200 cm above it and at least either a
# corridor-like opposing pair or three horizontal enclosure hits within 12 m.
# A trace with no nearby hit is still valid clearance evidence, but is not
# sufficient to call a point interior.  This rejects roofs/open exterior
# slabs while retaining large rooms and mall corridors.
INTERIOR_EVIDENCE_CONTRACT = "spear.interior_pose_acceptance.v1"
INTERIOR_CEILING_MIN_CM = 20.0
INTERIOR_CEILING_MAX_CM = 1200.0
INTERIOR_HORIZONTAL_RAY_COUNT = 8
INTERIOR_HORIZONTAL_RAY_CM = 1200.0
INTERIOR_MIN_HORIZONTAL_HITS = 2
INTERIOR_MIN_OPPOSING_PAIRS = 1
INTERIOR_MIN_ENCLOSURE_HITS = 3
MIN_PRODUCTION_FREE_BYTES = 350 * 1024**3
PILOT_QUOTAS = {"sewer": 2, "museum": 2, "shopping_mall_scene": 1}
QA_QUOTAS = {"sewer": 17, "museum": 17, "shopping_mall_scene": 16}
PRODUCTION_QUOTAS = {"sewer": 167, "museum": 167, "shopping_mall_scene": 166}
PHASE_PREREQUISITES = {
    "pilot": ("new", "pilot_in_progress", "pilot_complete"),
    "qa": ("pilot_complete", "qa_in_progress", "qa_complete"),
    "production": ("qa_complete", "production_in_progress", "production_complete"),
}


@dataclasses.dataclass(frozen=True)
class CapturePolicy:
    scene_light_scale: float = 0.5
    integration_samples: int = 8
    render_scale: int = 2
    startup_frames: int = 90
    warmup_frames: int = 30
    overscan: float = 1.12
    matched_beacon: bool = True
    beacon_asset: str | None = None
    beacon_power_curve: str | None = DEFAULT_CURVE
    scene_deadline_seconds: float = 30.0 * 60.0
    batch_deadline_seconds: float = 4.0 * 60.0 * 60.0


class RuntimeUnhealthyError(RuntimeError):
    """Signals that the process/session must be replaced before retry."""


class TraceQueryError(RuntimeError):
    """A reflected Unreal collision query could not be completed."""


def runtime_is_healthy(instance: Any, session: Any | None = None) -> bool:
    """Best-effort fail-closed runtime health probe, also injectable in tests."""
    for value in (session, instance):
        if value is None:
            continue
        probe = getattr(value, "is_healthy", None)
        if callable(probe):
            try:
                if probe() is not True:
                    return False
            except Exception:
                return False
    process = getattr(instance, "_process", None) or getattr(instance, "process", None)
    if process is not None:
        try:
            if callable(getattr(process, "poll", None)):
                if process.poll() is not None:
                    return False
            elif callable(getattr(process, "is_running", None)):
                if not process.is_running():
                    return False
                status = process.status() if callable(getattr(process, "status", None)) else None
                if str(status).lower() in ("dead", "zombie", "stopped"):
                    return False
        except Exception:
            return False
    client = getattr(instance, "_client", None)
    # A launched SPEAR instance owns both the editor process and its RPC
    # client.  A live process with a cleared/missing client is a poisoned
    # half-open runtime, not evidence that the editor is usable.
    if process is not None and client is None:
        return False
    if client is not None and callable(getattr(client, "ping", None)):
        try:
            if client.ping() != "ping":
                return False
        except Exception:
            return False
    # SPEAR RPC instances expose no stable public ping in all supported builds;
    # a missing explicit probe is not evidence of poisoning.
    return True


def _json(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, allow_nan=False)


def _envs(names: Iterable[str] | None = None) -> list[dataset.EnvironmentSpec]:
    wanted = list(names) if names is not None else list(dataset.ENVIRONMENTS)
    return [dataset.EnvironmentSpec.from_id(name) for name in wanted]


def _quota_plan(*, pilot: bool, qa: bool = False, production: bool = False, environment: str | None,
                limit: int | None) -> dict[str, int]:
    if sum(bool(value) for value in (pilot, qa, production)) > 1:
        raise ValueError("--pilot, --qa and --production are mutually exclusive")
    if environment is not None and environment not in dataset.ENVIRONMENTS:
        raise ValueError(f"unknown environment: {environment}")
    if (pilot or qa or production) and environment is not None and environment not in PRODUCTION_QUOTAS:
        raise ValueError("legacy phases support sewer, museum, and shopping_mall_scene; "
                         "use a collection config for additional environments")
    if pilot:
        result = dict(PILOT_QUOTAS)
    elif qa:
        result = dict(QA_QUOTAS)
    elif production:
        result = dict(PRODUCTION_QUOTAS)
    elif environment is not None:
        result = {environment: int(limit or 1)}
    else:
        # A bounded default prevents an accidental 500-scene capture.
        result = {name: 1 for name in PRODUCTION_QUOTAS}
    if environment is not None:
        result = {environment: result.get(environment, int(limit or 1))}
    if limit is not None:
        if limit < 1:
            raise ValueError("--limit must be positive")
        remaining = int(limit)
        limited = {}
        for name in result:
            value = min(result[name], remaining)
            if value:
                limited[name] = value
                remaining -= value
            if not remaining:
                break
        result = limited
    return result


def _schedule(policy: CapturePolicy) -> dataset.DatasetSpec:
    return dataset.DatasetSpec(integration_samples=policy.integration_samples,
                               render_scale=policy.render_scale)


def _manifest(root: Path, policy: CapturePolicy, *, calibration: Mapping[str, Any],
              beacon_policy: Mapping[str, Any],
              environment_targets: Mapping[str, int] | None = None) -> dict[str, Any]:
    spec = _schedule(policy)
    targets = PRODUCTION_QUOTAS if environment_targets is None else environment_targets
    environments = [dataclasses.replace(dataset.EnvironmentSpec.from_id(name),
                                        target_scene_count=int(target))
                    for name, target in targets.items()]
    value = dataset.default_manifest(spec=spec, environments=environments)
    value["capture_policy"] = {
        "scene_light_intensity_scale": policy.scene_light_scale,
        "beacon_profile": "beacon_physical_60",
        "matched_beacon": policy.matched_beacon,
        "matched_beacon_asset": policy.beacon_asset,
        "beacon_power_curve": policy.beacon_power_curve,
        "pose_height_above_floor_cm": POSE_HEIGHT_ABOVE_FLOOR_CM,
        "pose_selection": "deterministic_spatial_navmesh_or_world_bounds_interior_gate",
        "world_bounds_interior_evidence": {
            "contract": INTERIOR_EVIDENCE_CONTRACT,
            "ceiling_min_cm": INTERIOR_CEILING_MIN_CM,
            "ceiling_max_cm": INTERIOR_CEILING_MAX_CM,
            "horizontal_ray_count": INTERIOR_HORIZONTAL_RAY_COUNT,
            "horizontal_ray_length_cm": INTERIOR_HORIZONTAL_RAY_CM,
            "minimum_horizontal_hits": INTERIOR_MIN_HORIZONTAL_HITS,
            "minimum_opposing_pairs": INTERIOR_MIN_OPPOSING_PAIRS,
            "minimum_enclosure_hits_without_opposing_pair": INTERIOR_MIN_ENCLOSURE_HITS,
            "minimum_horizontal_clearance_cm": POSE_CLEARANCE_CM,
        },
        "batch_size": DEFAULT_BATCH_SIZE,
        "max_retries_per_scene": DEFAULT_MAX_RETRIES,
        "scene_deadline_seconds": policy.scene_deadline_seconds,
        "batch_deadline_seconds": policy.batch_deadline_seconds,
        "resolved_beacon": dict(beacon_policy),
    }
    value["dataset_root"] = str(root)
    value["calibration"] = dict(calibration)
    value["capture_phase"] = "new"
    value["phase_history"] = []
    return value


def _sanitized_calibration(rig: Path) -> dict[str, Any]:
    """Embed only reproducible stereo calibration, never an absolute source path."""
    path = (rig / "calibration/rig.json").resolve()
    if not path.is_file():
        raise RuntimeError(f"missing calibration: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    cameras = {}
    for name in ("flir_left", "flir_right"):
        item = raw.get("cameras", {}).get(name)
        if not isinstance(item, dict):
            raise RuntimeError(f"calibration missing camera {name}")
        cameras[name] = {key: item[key] for key in
                         ("identity", "image_size", "K", "D", "rms_px", "fit_variant")
                         if key in item}
    transforms = raw.get("root_transforms", {}).get("flir_right")
    if not isinstance(transforms, dict):
        raise RuntimeError("calibration missing flir_left_to_flir_right transform")
    return {"source": "camera-rig/calibration/rig.json",
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "root_camera": raw.get("root_camera"),
            "transform_convention": raw.get("transform_convention"),
            "stereo_rms_px": raw.get("stereo_rms_px", {}).get("flir_left_to_flir_right"),
            "cameras": cameras,
            "R_left_to_right": transforms.get("R"),
            "T_left_to_right_m": transforms.get("T_m")}


def _resolved_beacon_policy(policy: CapturePolicy) -> dict[str, Any]:
    import matched_beacon
    asset = policy.beacon_asset or matched_beacon.ASSET
    path = matched_beacon.asset_file(asset)
    if not path.is_file():
        raise RuntimeError(f"matched beacon asset is missing: {path}")
    return {"matched_beacon": bool(policy.matched_beacon), "asset": asset,
            "asset_path": str(path.relative_to(REPO)),
            "asset_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "profile": "beacon_physical_60", "intensity_units": "Candelas",
            "center_candela_per_percent": 34.0}


def _existing_counts(root: Path) -> dict[str, int]:
    try:
        manifest = json.loads((root / dataset.MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        manifest = {}
    try:
        review = _read_qa_review(root)
        quarantined = {item.get("key") for item in review.get("scenes", [])
                       if item.get("status") == "quarantine"}
    except RuntimeError:
        quarantined = set()
    complete_ids = {name: set() for name in dataset.ENVIRONMENTS}
    for item in manifest.get("scenes", []):
        key = f"{item.get('environment_id')}/{item.get('scene_id')}"
        if (item.get("state") == "complete" and item.get("environment_id") in complete_ids
                and key not in quarantined):
            complete_ids[item["environment_id"]].add(item.get("scene_id"))
    # Reconcile complete final directories even if a process died after the
    # atomic directory rename but before the root manifest update.
    for environment_id in complete_ids:
        env_root = root / environment_id
        if not env_root.is_dir():
            continue
        for scene_root in env_root.iterdir():
            if scene_root.name.startswith(".") or not scene_root.is_dir():
                continue
            try:
                record = json.loads((scene_root / dataset.SCENE_MANIFEST_NAME).read_text())
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            key = f"{environment_id}/{record.get('scene_id', scene_root.name)}"
            if (record.get("state") == "complete" and record.get("environment_id") == environment_id
                    and key not in quarantined):
                complete_ids[environment_id].add(record.get("scene_id", scene_root.name))
    return {name: len(ids) for name, ids in complete_ids.items()}


def _max_known_scene_number(root: Path, environment_id: str) -> int:
    pattern = re.compile(rf"^{re.escape(environment_id)}-scene-(\d+)(?:$|\.)")
    maximum = 0
    manifest_path = root / dataset.MANIFEST_NAME
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text())
        except (OSError, ValueError, json.JSONDecodeError):
            manifest = {}
        names = [item.get("scene_id", "") for item in manifest.get("scenes", [])]
    else:
        names = []
    env_root = root / environment_id
    if env_root.is_dir():
        names.extend(path.name for path in env_root.iterdir())
    rejected_root = root / "_quarantine_luna_rejected" / environment_id
    if rejected_root.is_dir():
        names.extend(path.name for path in rejected_root.iterdir())
    for name in names:
        match = pattern.match(str(name).lstrip("."))
        if match:
            maximum = max(maximum, int(match.group(1)))
    return maximum


def _manifest_phase(root: Path) -> str:
    path = root / dataset.MANIFEST_NAME
    if not path.is_file():
        return "new"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return "new"
    return str(value.get("capture_phase", "new"))


def _phase_gate(root: Path, phase: str, *, quotas: Mapping[str, int]) -> dict[str, Any]:
    current = _manifest_phase(root)
    counts = _existing_counts(root)
    allowed = PHASE_PREREQUISITES[phase]
    if current not in allowed:
        raise RuntimeError(f"{phase} capture is gated: manifest phase is {current!r}; "
                           f"requires one of {allowed}")
    if phase == "qa":
        required = PILOT_QUOTAS
    elif phase == "production":
        required = QA_QUOTAS
    else:
        required = {}
    missing = {name: int(target) - counts.get(name, 0)
               for name, target in required.items()
               if counts.get(name, 0) < int(target)}
    if missing:
        raise RuntimeError(f"{phase} capture is gated: prerequisite scenes are missing: {missing}")
    return {"phase": phase, "current_phase": current, "counts": counts,
            "required_prerequisite_counts": dict(required), "quotas": dict(quotas)}


def _set_manifest_phase(writer: dataset.DatasetWriter, phase: str,
                        audit: Mapping[str, Any] | None = None) -> None:
    writer.manifest["capture_phase"] = phase
    history = writer.manifest.setdefault("phase_history", [])
    entry = {"phase": phase, "updated_at": dataset.utc_now()}
    if audit is not None:
        entry["environment_counts"] = dict(audit.get("environment_counts", {}))
        entry["scene_count"] = int(audit.get("complete_scene_count", 0))
    history.append(entry)
    writer._write_manifest()


def _advance_phase(writer: dataset.DatasetWriter, requested_phase: str,
                   audit: Mapping[str, Any]) -> str:
    counts = audit.get("environment_counts", {})
    if requested_phase == "pilot" and all(counts.get(k, 0) >= v for k, v in PILOT_QUOTAS.items()):
        return "pilot_complete"
    if (requested_phase == "qa"
            and all(counts.get(k, 0) >= v for k, v in QA_QUOTAS.items())
            and _qa_review_is_accepted(writer.root)):
        return "qa_complete"
    if requested_phase == "production" and all(counts.get(k, 0) >= v for k, v in PRODUCTION_QUOTAS.items()):
        return "production_complete"
    return {"pilot": "pilot_in_progress", "qa": "qa_in_progress",
            "production": "production_in_progress"}[requested_phase]


QA_REVIEW_NAME = "qa_review/review_manifest.json"


def _read_qa_review(root: Path) -> dict[str, Any]:
    path = root / QA_REVIEW_NAME
    if not path.is_file():
        return {"schema_version": "1.0.0", "state": "not_started", "scenes": []}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid QA review manifest: {path}: {exc}") from exc
    if not isinstance(value, dict) or not isinstance(value.get("scenes", []), list):
        raise RuntimeError("QA review manifest has invalid shape")
    return value


def _qa_review_is_accepted(root: Path) -> bool:
    review = _read_qa_review(root)
    scenes = review.get("scenes", [])
    return bool(scenes) and all(item.get("status") == "accepted" for item in scenes)


def _atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def generate_qa_review(root: Path) -> dict[str, Any]:
    """Create 50 bounded representative previews and a human review manifest."""
    from examples.clid_sim_dataset.viewer import Dataset
    root = root.expanduser().resolve()
    data = Dataset(root)
    scenes = sorted(data.scenes.values(), key=lambda item: (item["environment_id"], item["scene_id"]))
    scenes = scenes[:sum(QA_QUOTAS.values())]
    existing = {item.get("key"): item for item in _read_qa_review(root).get("scenes", [])}
    review_root = root / "qa_review" / "images"
    review_root.mkdir(parents=True, exist_ok=True)
    records = []
    for scene in scenes:
        key = f"{scene['environment_id']}/{scene['scene_id']}"
        capture = data.capture(key, light=50, exposure=4000)
        filename = f"{scene['environment_id']}__{scene['scene_id']}.png"
        dataset._atomic_bytes(review_root / filename, data.image_png(capture["left"], gain=1.0, saturation=True))
        prior = existing.get(key, {})
        records.append({"key": key, "environment_id": scene["environment_id"],
                        "scene_id": scene["scene_id"], "status": prior.get("status", "pending"),
                        "reason": prior.get("reason", ""), "image": f"images/{filename}",
                        "representative": {"eye": "left", "light_percent": 50, "exposure_us": 4000}})
    manifest = {"schema_version": "1.0.0", "format": "spear.clid_sim_qa_review.v1",
                "state": "complete" if records else "empty", "grid": {"columns": 5, "rows": 10},
                "scene_count": len(records), "scenes": records}
    _atomic_text(root / QA_REVIEW_NAME, _json(manifest) + "\n")
    cards = "".join(f'<figure><img src="{item["image"]}"><figcaption>{item["key"]}<br>{item["status"]}</figcaption></figure>'
                    for item in records)
    html = ("<!doctype html><meta charset='utf-8'><title>CLID simulation QA review</title>"
            "<style>body{font:14px sans-serif;background:#111;color:#eee}.grid{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}"
            "figure{margin:0}img{width:100%;aspect-ratio:16/10;object-fit:contain;background:#000}figcaption{font-size:11px}</style>"
            f"<h1>QA review: {len(records)} scenes</h1><div class='grid'>{cards}</div>")
    _atomic_text(root / "qa_review" / "contact_sheet.html", html)
    return manifest


def update_qa_review(root: Path, scene_key: str, status: str, reason: str = "") -> dict[str, Any]:
    if status not in ("pending", "accepted", "quarantine"):
        raise ValueError("review status must be pending, accepted, or quarantine")
    review = _read_qa_review(root)
    matched = False
    for item in review.get("scenes", []):
        if item.get("key") == scene_key:
            item["status"], item["reason"] = status, str(reason)
            matched = True
            break
    if not matched:
        raise ValueError(f"unknown QA scene: {scene_key}")
    review["state"] = "accepted" if _qa_review_is_accepted_after(review) else "review_required"
    _atomic_text(root / QA_REVIEW_NAME, _json(review) + "\n")
    if review["state"] == "accepted":
        manifest_path = root / dataset.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["capture_phase"] = "qa_complete"
        manifest.setdefault("phase_history", []).append({"phase": "qa_complete", "updated_at": dataset.utc_now()})
        dataset._atomic_json(manifest_path, manifest)
    return review


def _qa_review_is_accepted_after(review: Mapping[str, Any]) -> bool:
    scenes = review.get("scenes", [])
    return bool(scenes) and all(item.get("status") == "accepted" for item in scenes)


def _estimate_bytes(scene_count: int, spec: dataset.DatasetSpec) -> int:
    # NPY payloads are almost exactly uint16 pixels; include a conservative
    # 12% allowance for headers, sidecars and manifests.
    pixels = spec.width * spec.height * 2 * spec.array_count
    return int(scene_count * pixels * 1.12)


def _disk_guard(root: Path, requested: int, spec: dataset.DatasetSpec, production: bool) -> dict[str, Any]:
    usage_root = root
    while not usage_root.exists() and usage_root != usage_root.parent:
        usage_root = usage_root.parent
    usage = shutil.disk_usage(usage_root)
    existing = sum(path.stat().st_size for path in root.rglob("*") if path.is_file()) if root.exists() else 0
    projected_increment = _estimate_bytes(requested, spec)
    safety_bytes = max(8 * 1024**3, int(projected_increment * 0.10))
    projected = existing + projected_increment + safety_bytes
    result = {"free_bytes": usage.free, "existing_bytes": existing,
              "projected_increment_bytes": projected_increment, "safety_bytes": safety_bytes,
              "projected_bytes": projected, "hard_cap_bytes": None,
              "production_free_floor_bytes": MIN_PRODUCTION_FREE_BYTES,
              "free_after_increment_and_safety_bytes": usage.free - projected_increment - safety_bytes}
    if production and usage.free - projected_increment - safety_bytes < MIN_PRODUCTION_FREE_BYTES:
        raise RuntimeError(f"production requires {MIN_PRODUCTION_FREE_BYTES / 2**30:.0f} GiB free "
                           "after projected increment+safety; "
                           f"found {(usage.free - projected_increment - safety_bytes) / 2**30:.1f} GiB")
    return result


def build_plan(root: Path, quotas: Mapping[str, int], policy: CapturePolicy,
               *, production: bool = False) -> dict[str, Any]:
    root = root.expanduser().resolve()
    spec = _schedule(policy)
    existing = _existing_counts(root)
    remaining_quotas = {name: max(0, int(value) - existing.get(name, 0))
                        for name, value in quotas.items()}
    requested = sum(remaining_quotas.values())
    disk = _disk_guard(root, requested, spec, production)
    scenes = []
    for environment_id, count in remaining_quotas.items():
        start = _max_known_scene_number(root, environment_id)
        for offset in range(int(count)):
            number = start + offset + 1
            scenes.append({"environment_id": environment_id,
                           "scene_id": f"{environment_id}-scene-{number:06d}",
                           "candidate_seed": number - 1})
    return {"dataset_root": str(root), "quotas": dict(quotas), "remaining_quotas": remaining_quotas,
            "existing_counts": existing,
            "requested_scene_count": requested, "schedule": spec.to_json(),
            "disk_guard": disk, "scenes": scenes,
            "environments": [dataclasses.asdict(item) for item in _envs(quotas)]}


def _ensure_writer(root: Path, policy: CapturePolicy, rig: Path | None = None, *,
                   environment_targets: Mapping[str, int] | None = None,
                   reconcile: bool = True) -> dataset.DatasetWriter:
    rig = rig or DEFAULT_RIG
    calibration = _sanitized_calibration(rig)
    beacon_policy = _resolved_beacon_policy(policy)
    manifest_path = root / dataset.MANIFEST_NAME
    if manifest_path.exists():
        writer = dataset.DatasetWriter(root, spec=_schedule(policy), reconcile=False)
        if writer.manifest.get("calibration", {}).get("source_sha256") != calibration["source_sha256"]:
            raise RuntimeError("resume calibration SHA256 does not match the current rig")
        expected_manifest = _manifest(root, policy, calibration=calibration,
                                      beacon_policy=beacon_policy,
                                      environment_targets=environment_targets)
        if writer.manifest.get("capture_policy") != expected_manifest.get("capture_policy"):
            raise RuntimeError("resume capture policy (lighting/sampling/deadlines/beacon) does not match the dataset")
        if writer.manifest.get("calibration") != calibration:
            raise RuntimeError("resume embedded calibration does not match the current rig")
        manifest_envs = {item.get("environment_id"):
                         (item.get("map_path"), item.get("target_scene_count"))
                         for item in writer.manifest.get("environments", [])}
        expected_envs = {item["environment_id"]:
                         (item["map_path"], item["target_scene_count"])
                         for item in expected_manifest["environments"]}
        if manifest_envs != expected_envs:
            raise RuntimeError("resume environment identities/maps/targets do not match the dataset plan")
        for environment in writer.manifest.get("environments", []):
            if environment.get("environment_id") in dataset.ENVIRONMENTS and environment.get("map_path") != dataset.ENVIRONMENTS[environment["environment_id"]]["map_path"]:
                raise RuntimeError("resume environment map identity does not match the authoritative map")
        if reconcile:
            writer.reconcile_scenes(strict=True)
        return writer
    return dataset.DatasetWriter(root, spec=_schedule(policy), reconcile=reconcile,
                                 manifest=_manifest(root, policy, calibration=calibration,
                                                   beacon_policy=beacon_policy,
                                                   environment_targets=environment_targets))


def _runtime_args(environment: dataset.EnvironmentSpec, policy: CapturePolicy,
                  rig: Path, editor: Path, curve: str | None) -> list[str]:
    return ["--path-file", os.devnull, "--map-path", environment.map_path,
            "--user-config", str(REPO / "editor/sewer_source_editor_config.yaml"),
            "--width", "1920", "--height", "1200", "--camera-hfov", "63",
            "--square-pixel-preserve-hfov", "--rgb-capture-source", "scene-capture",
            "--enable-render-history", "--disable-auto-exposure", "--live-lighting-mode", "realistic",
            "--enable-flashlight", "--flashlight-profile", "beacon_physical_60",
            "--scene-light-intensity-scale", str(policy.scene_light_scale),
            # render_recorded_path.parse_args intentionally owns only replay
            # flags; matched-beacon and power-curve are attached as explicit
            # runtime controls below after parsing.
            ]


def _make_runtime(environment: dataset.EnvironmentSpec, policy: CapturePolicy,
                  rig: Path, editor: Path):
    import spear
    import render_recorded_path as replay
    argv = _runtime_args(environment, policy, rig, editor, policy.beacon_power_curve)
    controls = replay.parse_args(argv)
    controls.render_scale = policy.render_scale
    controls.matched_beacon = policy.matched_beacon
    controls.matched_beacon_asset = policy.beacon_asset
    controls.beacon_power_curve = policy.beacon_power_curve
    config = replay.build_config(controls, {"map_path": environment.map_path},
                                 1920, 1200, 2000)
    config.defrost()
    config.SPEAR.LAUNCH_MODE = "editor"
    config.SPEAR.INSTANCE.EDITOR_EXECUTABLE = str(editor.resolve())
    config.SPEAR.INSTANCE.EDITOR_UPROJECT = str((REPO / "cpp/unreal_projects/SpearSim/SpearSim.uproject").resolve())
    config.SPEAR.INSTANCE.EDITOR_LAUNCH_MODE = "game"
    config.SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS = max(
        60.0, float(config.SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS))
    config.freeze()
    spear.configure_system(config=config)
    try:
        instance = spear.Instance(config=config)
    except Exception as exc:
        # Treat startup/RPC failures as recoverable runtime failures. Instance
        # owns and reaps any child created before its constructor failed.
        raise RuntimeUnhealthyError(
            f"{environment.environment_id}: Unreal launch or RPC initialization failed") from exc
    game = instance.get_game()
    return instance, game, controls


def _value_get(value: Any, name: str, default: Any = None) -> Any:
    """Read an Unreal reflected property or a test-double attribute."""
    value = getattr(value, name, default)
    if callable(value) and name == "get":
        try:
            return value()
        except TypeError:
            return default
    return value


def _vector_value(value: Any) -> np.ndarray | None:
    if isinstance(value, Mapping):
        lowered = {str(key).lower(): item for key, item in value.items()}
        values = [lowered.get(axis) for axis in ("x", "y", "z")]
    else:
        values = [getattr(value, axis, None) for axis in ("x", "y", "z")]
    try:
        result = np.asarray([float(item) for item in values], dtype=float)
    except (TypeError, ValueError):
        return None
    return result if result.shape == (3,) and np.isfinite(result).all() else None


def _try_build_navigation(game, diagnostics: dict[str, Any]) -> Any | None:
    """Build runtime nav data without changing or saving the source map."""
    try:
        sp_navigation = game.get_unreal_object(uclass="USpNavigationSystemV1")
        navigation_system = sp_navigation.GetNavigationSystem()
        support_rebuilding = navigation_system.bSupportRebuilding.get()
        navigation_system.bSupportRebuilding = True
        try:
            sp_navigation.Build(NavigationSystem=navigation_system)
        finally:
            navigation_system.bSupportRebuilding = support_rebuilding
        diagnostics["transient_navmesh_build"] = "requested"
        # The default-agent query returns a null UObject on maps without a
        # configured runtime agent, which poisons the SPEAR frame when passed
        # through the generic UnrealObject converter.  Re-discover the
        # resulting ARecastNavMesh actor below instead; this also works for
        # maps whose nav data was built from a volume at runtime.
        return None
    except Exception as exc:
        diagnostics["transient_navmesh_build"] = "unavailable"
        diagnostics["transient_navmesh_build_error"] = str(exc)
        return None


def _navigation_data(game, diagnostics: dict[str, Any]) -> Any | None:
    nav = _try_build_navigation(game, diagnostics)
    if nav:
        diagnostics["navigation_data_source"] = "transient_default_agent"
        return nav
    # Do not import render_flythrough here: it parses process argv at import.
    actors = game.unreal_service.find_actors_by_class(uclass="ARecastNavMesh")
    if not actors:
        actors = game.unreal_service.find_actors_by_class(uclass="ANavigationData")
    if actors:
        diagnostics["navigation_data_source"] = (
            "transient_default_agent" if diagnostics.get("transient_navmesh_build") == "requested"
            else "existing_runtime_actor")
        return actors[0]
    return None


def _visibility_trace_channel(game) -> tuple[Any, dict[str, Any]]:
    """Resolve ECC_Visibility through SPEAR's reflected UObject interface.

    ``get_unreal_object`` returns an UnrealObject proxy, so reflected methods
    are called through ``.call`` rather than as Python attributes.  The named
    trace-type fallback is retained only for builds that do not expose this
    conversion UFunction and its use is carried into query evidence.
    """
    try:
        engine_types = game.get_unreal_object(uclass="UEngineTypes")
        channel = engine_types.call(
            "ConvertToTraceType", args={"CollisionChannel": "ECC_Visibility"},
            as_value=True)
        if channel is None:
            raise TraceQueryError("ConvertToTraceType returned no trace channel")
        return channel, {"source": "UEngineTypes.ConvertToTraceType",
                         "collision_channel": "ECC_Visibility"}
    except TraceQueryError:
        raise
    except Exception as exc:
        # TraceTypeQuery1 is Unreal's default visibility trace mapping for the
        # supplied project.  Do not hide the fallback: downstream evidence
        # makes it clear when the reflected conversion was unavailable.
        return "TraceTypeQuery1", {
            "source": "TraceTypeQuery1_fallback",
            "collision_channel": "ECC_Visibility",
            "conversion_error": f"{type(exc).__name__}: {exc}",
        }


def _trace_result(game, function_name: str, args: Mapping[str, Any]) -> dict[str, Any]:
    try:
        library = game.get_unreal_object(uclass="UKismetSystemLibrary")
        result = library.call(function_name, args=dict(args), as_dict=True)
    except Exception as exc:
        raise TraceQueryError(f"{function_name} failed: {type(exc).__name__}: {exc}") from exc
    if not isinstance(result, dict):
        raise TraceQueryError(f"{function_name} returned {type(result).__name__}, expected a mapping")
    if not any(str(key).lower() == "returnvalue" for key in result):
        raise TraceQueryError(f"{function_name} result omitted ReturnValue")
    return result


def _line_trace(game, start: np.ndarray, end: np.ndarray,
                ignored_actors: Iterable[Any] = ()) -> dict[str, Any]:
    """Run a visibility trace; unavailable reflected calls fail closed."""
    channel, provenance = _visibility_trace_channel(game)
    result = _trace_result(game, "LineTraceSingle", {
        "Start": {"X": float(start[0]), "Y": float(start[1]), "Z": float(start[2])},
        "End": {"X": float(end[0]), "Y": float(end[1]), "Z": float(end[2])},
        "TraceChannel": channel, "bTraceComplex": True, "ActorsToIgnore": list(ignored_actors),
        "DrawDebugType": "None", "bIgnoreSelf": True,
        "TraceColor": {"R": 1.0, "G": 0.0, "B": 0.0, "A": 1.0},
        "TraceHitColor": {"R": 0.0, "G": 1.0, "B": 0.0, "A": 1.0},
        "DrawTime": 0.0})
    result["_spear_trace_provenance"] = provenance
    return result


def _sphere_trace(game, start: np.ndarray, end: np.ndarray, radius_cm: float,
                  ignored_actors: Iterable[Any] = ()) -> dict[str, Any]:
    """Sweep a collision sphere through a segment using the engine query."""
    channel, provenance = _visibility_trace_channel(game)
    result = _trace_result(game, "SphereTraceSingle", {
        "Start": {"X": float(start[0]), "Y": float(start[1]), "Z": float(start[2])},
        "End": {"X": float(end[0]), "Y": float(end[1]), "Z": float(end[2])},
        "Radius": float(radius_cm), "TraceChannel": channel, "bTraceComplex": True,
        "ActorsToIgnore": list(ignored_actors), "DrawDebugType": "None", "bIgnoreSelf": True,
        "TraceColor": {"R": 1.0, "G": 0.0, "B": 0.0, "A": 1.0},
        "TraceHitColor": {"R": 0.0, "G": 1.0, "B": 0.0, "A": 1.0},
        "DrawTime": 0.0})
    result["_spear_trace_provenance"] = provenance
    return result


def _hit_point_from_trace(result: Mapping[str, Any]) -> np.ndarray | None:
    normalized = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value
                  for key, value in result.items()}
    if not bool(normalized.get("returnvalue", False)):
        return None
    hit = normalized.get("outhit") or normalized.get("hit") or normalized.get("hitresult")
    if not isinstance(hit, Mapping):
        return None
    fields = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value for key, value in hit.items()}
    return _vector_value(fields.get("impactpoint") or fields.get("location"))


def _hit_normal_from_trace(result: Mapping[str, Any]) -> np.ndarray | None:
    hit = _trace_hit_mapping(result)
    if hit is None:
        return None
    fields = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value for key, value in hit.items()}
    # ImpactNormal describes the contacted surface. Normal can differ for a
    # swept shape, but remains a real runtime normal and is an acceptable
    # fallback when ImpactNormal is unavailable.
    return _vector_value(fields.get("impactnormal") or fields.get("normal"))


def _trace_hit_mapping(result: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """Return the reflected hit object without depending on key spelling."""
    if not isinstance(result, Mapping):
        return None
    normalized = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value
                  for key, value in result.items()}
    if not bool(normalized.get("returnvalue", False)):
        return None
    hit = normalized.get("outhit") or normalized.get("hit") or normalized.get("hitresult")
    return hit if isinstance(hit, Mapping) else None


def _stable_hit_identity(value: Any) -> str | int | float | None:
    """Extract a durable, non-memory-address identity from a reflected value."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        lowered = {str(key).lower(): item for key, item in value.items()}
        for key in ("path_name", "pathname", "object_path", "objectpath", "name",
                    "object_name", "objectname", "asset_name", "assetname"):
            if lowered.get(key) not in (None, ""):
                return str(lowered[key])
        return None
    for method_name in ("get_path_name", "get_name"):
        method = getattr(value, method_name, None)
        if callable(method):
            try:
                result = method()
            except Exception:
                result = None
            if result not in (None, ""):
                return str(result)
    return None


def _trace_hit_identity(result: Mapping[str, Any] | None, *names: str) -> str | int | float | None:
    hit = _trace_hit_mapping(result)
    if hit is None:
        return None
    normalized = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value
                  for key, value in hit.items()}
    for name in names:
        identity = _stable_hit_identity(normalized.get(re.sub(r"[^a-z0-9]", "", name.lower())))
        if identity not in (None, ""):
            return identity
    return None


def _trace_hit_evidence(result: Mapping[str, Any] | None) -> dict[str, Any]:
    """Bound collision evidence kept in ledgers without serializing UObjects."""
    hit = _trace_hit_mapping(result)
    fields = ({re.sub(r"[^a-z0-9]", "", str(key).lower()): value for key, value in hit.items()}
              if hit is not None else {})
    return {
        "return_value": bool(hit is not None),
        "hit": _trace_blocks(result),
        "blocking_hit": bool(fields.get("bblockinghit", fields.get("blockinghit", False))),
        "start_penetrating": bool(fields.get("bstartpenetrating", fields.get("startpenetrating", False))),
        "distance_cm": fields.get("distance"),
        "actor_identity": _trace_hit_identity(result, "actor", "hitactor"),
        "component_identity": _trace_hit_identity(result, "component", "hitcomponent"),
        "trace": dict(result.get("_spear_trace_provenance", {})) if isinstance(result, Mapping) else {},
    }


def _trace_blocks(result: Mapping[str, Any] | None) -> bool:
    """Respect an explicit non-blocking OutHit while supporting older replies."""
    hit = _trace_hit_mapping(result)
    if hit is None:
        return False
    fields = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value for key, value in hit.items()}
    explicit = fields.get("bblockinghit", fields.get("blockinghit"))
    return bool(explicit) if explicit is not None else True


def _interior_evidence(game, floor_point: np.ndarray, floor_normal: np.ndarray,
                       floor_result: Mapping[str, Any], camera_height_cm=None) -> dict[str, Any]:
    """Accept a floor candidate only when bounded ceiling/enclosure evidence exists.

    This is intentionally a runtime-only test.  It samples collision, never
    edits the map, and returns all evidence needed to explain why a pose was
    accepted.  The upward hit is the decisive roof/exterior discriminator;
    horizontal rays provide a second, independent enclosure/clearance check.
    """
    height = POSE_HEIGHT_ABOVE_FLOOR_CM if camera_height_cm is None else float(camera_height_cm)
    camera = np.asarray(floor_point, dtype=float) + np.array([0.0, 0.0, height])
    ceiling_start = camera
    ceiling_end = camera + np.array([0.0, 0.0, INTERIOR_CEILING_MAX_CM])
    ceiling_result = _line_trace(game, ceiling_start, ceiling_end)
    ceiling_point = _hit_point_from_trace(ceiling_result or {})
    ceiling_normal = _hit_normal_from_trace(ceiling_result or {})
    ceiling_distance = None
    ceiling_normal_z = None
    if ceiling_point is not None:
        ceiling_distance = float(np.linalg.norm(ceiling_point - ceiling_start))
    if ceiling_normal is not None:
        ceiling_normal_z = float(ceiling_normal[2])
    ceiling_ok = bool(
        ceiling_point is not None and ceiling_normal is not None
        and INTERIOR_CEILING_MIN_CM <= float(ceiling_distance or -1.0) <= INTERIOR_CEILING_MAX_CM
        and float(ceiling_normal_z or 1.0) <= -0.5
    )

    horizontal = []
    horizontal_hit_count = 0
    horizontal_clearance_ok = True
    for index, angle in enumerate(np.linspace(0.0, 2.0 * math.pi,
                                              INTERIOR_HORIZONTAL_RAY_COUNT, endpoint=False)):
        direction = np.array([math.cos(angle), math.sin(angle), 0.0], dtype=float)
        start = camera
        end = camera + direction * INTERIOR_HORIZONTAL_RAY_CM
        result = _line_trace(game, start, end)
        hit_point = _hit_point_from_trace(result or {})
        distance = None if hit_point is None else float(np.linalg.norm(hit_point - start))
        hit_present = hit_point is not None and distance is not None
        if hit_present:
            horizontal_hit_count += 1
            if distance < POSE_CLEARANCE_CM:
                horizontal_clearance_ok = False
        horizontal.append({
            "index": index,
            "azimuth_degrees": round(math.degrees(angle), 3),
            "hit": bool(hit_present),
            "distance_cm": None if distance is None else round(distance, 3),
            "actor_identity": _trace_hit_identity(result, "actor", "hitactor"),
            "component_identity": _trace_hit_identity(result, "component", "hitcomponent"),
        })
    opposing_pairs = sum(
        1 for index in range(INTERIOR_HORIZONTAL_RAY_COUNT // 2)
        if horizontal[index]["hit"] and horizontal[index + INTERIOR_HORIZONTAL_RAY_COUNT // 2]["hit"]
    )
    enclosure_ok = bool(
        horizontal_hit_count >= INTERIOR_MIN_HORIZONTAL_HITS
        and (opposing_pairs >= INTERIOR_MIN_OPPOSING_PAIRS
             or horizontal_hit_count >= INTERIOR_MIN_ENCLOSURE_HITS)
    )
    floor_hit = _trace_hit_mapping(floor_result)
    floor_normal = np.asarray(floor_normal, dtype=float)
    evidence = {
        "contract": INTERIOR_EVIDENCE_CONTRACT,
        "accepted": bool(ceiling_ok and horizontal_clearance_ok and enclosure_ok),
        "thresholds": {
            "ceiling_min_cm": INTERIOR_CEILING_MIN_CM,
            "ceiling_max_cm": INTERIOR_CEILING_MAX_CM,
            "horizontal_ray_count": INTERIOR_HORIZONTAL_RAY_COUNT,
            "horizontal_ray_length_cm": INTERIOR_HORIZONTAL_RAY_CM,
            "minimum_horizontal_hits": INTERIOR_MIN_HORIZONTAL_HITS,
            "minimum_opposing_pairs": INTERIOR_MIN_OPPOSING_PAIRS,
            "minimum_enclosure_hits_without_opposing_pair": INTERIOR_MIN_ENCLOSURE_HITS,
            "minimum_horizontal_clearance_cm": POSE_CLEARANCE_CM,
        },
        "floor": {
            "point_cm": [round(float(value), 3) for value in floor_point],
            "normal": [round(float(value), 6) for value in floor_normal],
            "normal_z": round(float(floor_normal[2]), 6),
            "actor_identity": _trace_hit_identity(floor_result, "actor", "hitactor"),
            "component_identity": _trace_hit_identity(floor_result, "component", "hitcomponent"),
            "physical_material_identity": _trace_hit_identity(
                floor_result, "physicalmaterial", "physmaterial", "material"),
            "hit_fields_available": sorted(str(key) for key in (floor_hit or {}).keys()),
        },
        "ceiling": {
            "hit": bool(ceiling_point is not None),
            "distance_cm": None if ceiling_distance is None else round(ceiling_distance, 3),
            "normal_z": None if ceiling_normal_z is None else round(ceiling_normal_z, 6),
            "actor_identity": _trace_hit_identity(ceiling_result, "actor", "hitactor"),
            "component_identity": _trace_hit_identity(ceiling_result, "component", "hitcomponent"),
            "physical_material_identity": _trace_hit_identity(
                ceiling_result, "physicalmaterial", "physmaterial", "material"),
            "accepted": ceiling_ok,
        },
        "horizontal": {
            "ray_count": INTERIOR_HORIZONTAL_RAY_COUNT,
            "hit_count": horizontal_hit_count,
            "coverage_percent": round(100.0 * horizontal_hit_count / INTERIOR_HORIZONTAL_RAY_COUNT, 3),
            "opposing_pairs": opposing_pairs,
            "clearance_ok": horizontal_clearance_ok,
            "enclosure_ok": enclosure_ok,
            "rays": horizontal,
        },
    }
    return evidence


def _has_camera_clearance(game, location: np.ndarray) -> bool:
    """Reject points with a nearby horizontal collision at camera height."""
    for angle in np.linspace(0.0, 2.0 * math.pi, 8, endpoint=False):
        direction = np.array([math.cos(angle), math.sin(angle), 0.0], dtype=float)
        result = _line_trace(game, location, location + direction * POSE_CLEARANCE_CM)
        if result is not None and bool(result.get("ReturnValue", result.get("returnvalue", False))):
            return False
    return True


class RecordedPathRuntimeEvidence:
    """Read-only collision-ray probe and descriptor extractor for recorded poses."""

    def __init__(self, game, *, units_per_meter: float = 100.0,
                 calibration: Mapping[str, Any] | None = None):
        self.game = game
        self.units_per_meter = float(units_per_meter)
        self.calibration = calibration

    @staticmethod
    def _location(candidate: Mapping[str, Any]) -> np.ndarray:
        value = candidate["pose"]["location"]
        return np.array([value[axis] for axis in ("x", "y", "z")], dtype=float)

    @staticmethod
    def _forward(candidate: Mapping[str, Any], yaw_offset: float = 0.0) -> np.ndarray:
        rotation = candidate["pose"]["rotation"]
        yaw = math.radians(float(rotation["yaw"]) + yaw_offset)
        pitch = math.radians(float(rotation["pitch"]))
        return np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw),
                         math.sin(pitch)], dtype=float)

    def _trace_distance(self, start: np.ndarray, direction: np.ndarray,
                        maximum_cm: float) -> tuple[float | None, Mapping[str, Any] | None]:
        result = _line_trace(self.game, start, start + direction * maximum_cm)
        if result is None:
            raise RuntimeError("visibility line trace API unavailable")
        point = _hit_point_from_trace(result)
        return (None if point is None else float(np.linalg.norm(point - start))), result

    @staticmethod
    def _pose_axes(pose: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        from spear.utils import math_utils
        rotation = math_utils.to_numpy_matrix_from_spear_rotator(pose["rotation"])
        # The matrix maps camera-local Unreal axes into world space: +X is
        # forward, +Y is right, and +Z is up.
        return tuple(np.asarray(rotation[:, axis], dtype=float) for axis in range(3))

    def _eye_near_plane_rays(self, candidate: Mapping[str, Any], eye: str,
                             distance_cm: float) -> list[tuple[np.ndarray, np.ndarray]]:
        """Return eye-origin to distortion-aware axial near-plane segments."""
        if self.calibration is None:
            raise RuntimeError("calibrated stereo extrinsics unavailable")
        import sewer_stereo_raw as stereo
        eye_pose = stereo.stereo_eye_poses(candidate["pose"], self.calibration)[eye]
        origin = np.array([eye_pose["location"][axis] for axis in "xyz"], dtype=float)
        forward, right, up = self._pose_axes(eye_pose)
        camera = self.calibration["cameras"][f"flir_{eye}"]
        k = np.asarray(camera["K"], dtype=float)
        d_values = np.asarray(camera.get("D", ()), dtype=float)
        d = d_values if d_values.size else None
        width, height = map(int, camera["image_size"])
        # These are the same destination distorted pixel centers consumed by
        # sewer_stereo_raw.lens_warp.  undistortPoints yields the ideal
        # normalized pinhole coordinates sampled from the overscan render.
        pixels = np.asarray(((k[0, 2], k[1, 2]),
                             (0., 0.), (width - 1., 0.),
                             (0., height - 1.), (width - 1., height - 1.)),
                            dtype=np.float64).reshape(-1, 1, 2)
        ideal = cv2.undistortPoints(pixels, k, d).reshape(-1, 2)
        rays = []
        for x, y in ideal:
            # Do not normalize: the forward coefficient stays exactly one,
            # so multiplying by distance_cm lands at that optical-axis depth
            # instead of shortening corner probes to a Euclidean radius.
            endpoint = origin + distance_cm * (forward + right * x - up * y)
            rays.append((origin, endpoint))
        return rays

    def _beacon_rays(self, candidate: Mapping[str, Any], thresholds: Mapping[str, float]) \
            -> list[tuple[np.ndarray, np.ndarray]]:
        pose = candidate["pose"]
        origin = self._location(candidate)
        if self.calibration is not None:
            import sewer_stereo_raw as stereo
            light = stereo.stereo_eye_poses(pose, self.calibration)["light"]
            origin = np.array([light["location"][axis] for axis in "xyz"], dtype=float)
        forward, right, up = self._pose_axes(pose)
        count = max(4, int(thresholds.get("beacon_footprint_ray_count", 8)))
        half_angle = math.radians(float(thresholds.get("beacon_footprint_half_angle_degrees", 30.0)))
        rays = [(origin, forward)]
        radius = math.tan(half_angle)
        for angle in np.linspace(0.0, 2.0 * math.pi, count, endpoint=False):
            direction = forward + radius * (right * math.cos(angle) + up * math.sin(angle))
            rays.append((origin, direction / np.linalg.norm(direction)))
        return rays

    def _floor(self, location: np.ndarray) -> tuple[np.ndarray, np.ndarray, Mapping[str, Any]]:
        result = _line_trace(self.game, location + np.array([0., 0., 25.]),
                             location - np.array([0., 0., 250.]))
        if result is None:
            raise RuntimeError("floor trace unavailable")
        point = _hit_point_from_trace(result)
        normal = _hit_normal_from_trace(result)
        if point is None:
            raise RuntimeError("floor support unavailable")
        if normal is None:
            raise RuntimeError("floor support normal unavailable")
        return point, normal, result

    def _rig_clearance(self, candidate: Mapping[str, Any],
                       thresholds: Mapping[str, float]) -> tuple[bool, Mapping[str, Any]]:
        """Conservatively clear the calibrated rig as a chain of swept spheres."""
        if self.calibration is None:
            raise RuntimeError("calibrated stereo rig extents unavailable")
        import sewer_stereo_raw as stereo
        poses = stereo.stereo_eye_poses(candidate["pose"], self.calibration)
        anchors = {
            name: np.array([poses[name]["location"][axis] for axis in "xyz"], dtype=float)
            for name in ("left", "right", "light")
        }
        clearance = float(thresholds.get("rig_minimum_clearance_cm", POSE_CLEARANCE_CM))
        if not math.isfinite(clearance) or clearance <= 0:
            raise ValueError("rig_minimum_clearance_cm must be positive")
        baseline = float(np.linalg.norm(anchors["right"] - anchors["left"]))
        # Each engine sphere sweep covers the complete capsule between its
        # anchors, including obstacles off any finite set of radial rays and
        # obstacles between sampled baseline points. The three calibrated
        # edges conservatively cover the camera/light mounting triangle.
        segments = (("left_to_right", anchors["left"], anchors["right"]),
                    ("left_to_light", anchors["left"], anchors["light"]),
                    ("light_to_right", anchors["light"], anchors["right"]))
        sweeps = []
        collision = False
        for name, start, end in segments:
            result = _sphere_trace(self.game, start, end, clearance)
            hit = _trace_blocks(result)
            collision = collision or hit
            sweeps.append({"segment": name, "start_cm": start.tolist(), "end_cm": end.tolist(),
                           **_trace_hit_evidence(result)})
        return not collision, {
            "model": "calibrated_anchor_capsule_sweeps",
            "minimum_clearance_cm": clearance,
            "calibrated_baseline_cm": baseline,
            "anchors_cm": {name: point.tolist() for name, point in anchors.items()},
            "shape_query": "UKismetSystemLibrary.SphereTraceSingle",
            "sweep_count": len(sweeps),
            "sweeps": sweeps,
        }

    def check(self, name: str, candidate: Mapping[str, Any],
              thresholds: Mapping[str, float]) -> tuple[bool, Mapping[str, Any]]:
        location = self._location(candidate)
        if name in ("floor_support", "expected_camera_height", "ceiling_enclosure"):
            point, normal, result = self._floor(location)
            height = float(location[2] - point[2])
            if name == "floor_support":
                return bool(normal[2] >= float(thresholds.get("floor_normal_z", .7))), {
                    "floor_point_cm": point.tolist(), "floor_normal": normal.tolist()}
            if name == "expected_camera_height":
                tolerance = float(thresholds.get("camera_height_tolerance_cm", 15.0))
                requested_height = float(thresholds.get("camera_height_cm", POSE_HEIGHT_ABOVE_FLOOR_CM))
                return abs(height - requested_height) <= tolerance, {
                    "observed_height_cm": height, "requested_height_cm": requested_height,
                    "tolerance_cm": tolerance}
            interior = _interior_evidence(self.game, point, normal, result,
                                          camera_height_cm=thresholds.get("camera_height_cm"))
            return bool(interior["accepted"]), interior
        if name == "rig_collision_clearance":
            return self._rig_clearance(candidate, thresholds)
        if name in ("left_near_plane", "right_near_plane"):
            maximum = float(thresholds.get("near_plane_probe_cm", 30.0))
            eye = "left" if name.startswith("left") else "right"
            distances = []
            for start, end in self._eye_near_plane_rays(candidate, eye, maximum):
                result = _line_trace(self.game, start, end)
                if result is None:
                    raise RuntimeError("visibility line trace API unavailable")
                point = _hit_point_from_trace(result)
                distances.append(None if point is None else float(np.linalg.norm(point - start)))
            hits = [value for value in distances if value is not None]
            return not hits, {"nearest_hit_cm": min(hits) if hits else None,
                              "ray_count": len(distances), "eye": eye,
                              "calibrated_extrinsics": True,
                              "distortion_aware": True,
                              "optical_axis_depth_cm": maximum}
        if name == "beacon_footprint_clearance":
            maximum = float(thresholds.get("beacon_min_distance_cm", 30.0))
            distances = [self._trace_distance(start, direction, maximum)[0]
                         for start, direction in self._beacon_rays(candidate, thresholds)]
            hits = [value for value in distances if value is not None]
            return not hits, {"nearest_hit_cm": min(hits) if hits else None,
                              "ray_count": len(distances),
                              "half_angle_degrees": float(thresholds.get(
                                  "beacon_footprint_half_angle_degrees", 30.0))}
        if name == "segment_wall_intersection":
            predecessor = candidate.get("segment_predecessor_pose")
            if predecessor is None:
                return True, {"route_start": True}
            previous = np.array([predecessor["location"][axis] for axis in "xyz"], dtype=float)
            delta = location - previous
            length = float(np.linalg.norm(delta))
            distance, _ = self._trace_distance(previous, delta / length, length) if length else (None, None)
            accepted = distance is None or distance + 1.0 >= length
            return accepted, {"segment_length_cm": length, "first_hit_cm": distance}
        raise RuntimeError(f"unknown recorded-path gate: {name}")

    def extract(self, candidate: Mapping[str, Any]) -> dict[str, Any]:
        location = self._location(candidate)
        rays = []
        identities = []
        hit_normals = []
        maximum_cm = 1000.0
        for yaw in range(-80, 81, 20):
            distance, trace = self._trace_distance(location, self._forward(candidate, yaw), maximum_cm)
            rays.append(maximum_cm if distance is None else distance)
            identities.append(_trace_hit_identity(trace, "physicalmaterial", "material"))
            normal_value = _hit_normal_from_trace(trace) if trace is not None else None
            if normal_value is not None:
                normal = np.asarray(normal_value, dtype=float)
                length = float(np.linalg.norm(normal))
                if length > 1e-9 and np.all(np.isfinite(normal)):
                    hit_normals.append(normal / length)
        values = np.asarray(rays, dtype=float) / self.units_per_meter
        near = float(np.mean(values <= 1.0))
        material_count = len({value for value in identities if value is not None})
        depth_variation = float(np.mean(np.abs(np.diff(values))) / max(float(np.mean(values)), 1e-6))
        normal_variation = None
        if len(hit_normals) >= 2:
            angles = [math.acos(float(np.clip(np.dot(left, right), -1.0, 1.0))) / math.pi
                      for left, right in zip(hit_normals, hit_normals[1:])]
            normal_variation = float(np.mean(angles))
        provenance = {"method": "runtime_collision_ray_bundle", "ray_count": len(rays),
                      "maximum_distance_cm": maximum_cm}
        def measured(value: Any) -> dict[str, Any]:
            return {"value": value, "provenance": provenance}
        return {
            "center_ray_distance_m": measured(float(values[len(values) // 2])),
            "depth_near_m": measured(float(np.min(values))),
            "depth_median_m": measured(float(np.median(values))),
            "depth_far_m": measured(float(np.max(values))),
            "geometry_within_1m_fraction": measured(near),
            "geometry_within_2m_fraction": measured(float(np.mean(values <= 2.0))),
            "geometry_within_5m_fraction": measured(float(np.mean(values <= 5.0))),
            "geometry_beyond_5m_fraction": measured(float(np.mean(values > 5.0))),
            "enclosure_score": measured(float(np.mean(values < maximum_cm / self.units_per_meter))),
            "depth_asymmetry_left_right": measured(float(abs(np.mean(values[:4]) - np.mean(values[-4:])))),
            "surface_normal_variation": ({"value": normal_variation,
                                            "provenance": {**provenance,
                                                           "method": "runtime_hit_normal_angular_variation",
                                                           "hit_normal_count": len(hit_normals)}}
                                           if normal_variation is not None else
                                           {"value": None,
                                            "unavailable_reason": "fewer than two runtime hit normals"}),
            "geometric_edge_density": measured(float(np.mean(np.abs(np.diff(values)) > .5))),
            "material_categories": measured(sorted(str(value) for value in set(identities) if value is not None)),
            "fine_texture_score": measured(min(1.0, material_count / max(1, len(rays)) + depth_variation)),
            "predicted_saturation_risk": measured(min(1.0, near + depth_variation * .25)),
            "semantic_configuration": {
                "value": None,
                "unavailable_reason": "runtime collision geometry has no supported semantic classifier"},
            "_orientation_opportunities": {
                "left": float(min(1.0, abs(np.mean(values[:4]) - np.mean(values[4:])) /
                                  max(float(np.mean(values)), 1e-6))),
                "right": float(min(1.0, abs(np.mean(values[-4:]) - np.mean(values[:-4])) /
                                   max(float(np.mean(values)), 1e-6))),
                "target": {"available": False,
                           "unavailable_reason": "collision rays provide no reliable target identity"},
            },
        }


def _world_actor_bounds(game, diagnostics: dict[str, Any]) -> list[tuple[np.ndarray, np.ndarray]]:
    """Collect colliding mesh bounds for the runtime-only floor sampler."""
    try:
        actors = game.unreal_service.find_actors_by_class(
            uclass="AStaticMeshActor", as_unreal_object=True)
    except TypeError:
        actors = game.unreal_service.find_actors_by_class(uclass="AStaticMeshActor")
    actors = list(actors or [])
    actor_source = "AStaticMeshActor"
    if not actors:
        # Sewer and some Fab maps place geometry in Blueprint actors or
        # landscape actors rather than AStaticMeshActor. GetActorBounds is
        # still collision-aware for those actors, so broaden only when the
        # cheap class query returned nothing.
        try:
            actors = list(game.unreal_service.find_actors_by_class(
                uclass="AActor", as_unreal_object=True) or [])
            actor_source = "AActor"
        except Exception:
            actors = []
    bounds = []
    for actor in actors:
        try:
            result = actor.call("GetActorBounds", args={
                "bOnlyCollidingComponents": True, "bIncludeFromChildActors": True}, as_dict=True)
        except Exception:
            continue
        if not isinstance(result, Mapping):
            continue
        fields = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value for key, value in result.items()}
        origin = _vector_value(fields.get("origin"))
        extent = _vector_value(fields.get("boxextent"))
        if origin is None or extent is None or np.any(extent[:2] <= 1.0):
            continue
        bounds.append((origin, extent))
    diagnostics["world_bounds_actor_source"] = actor_source
    diagnostics["world_bounds_actor_count"] = len(bounds)
    return bounds


def _world_bounds_poses(game, environment_id: str, count: int, seed: int,
                        existing: list[dict[str, Any]] | None = None,
                        diagnostics: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Sample actor bounds, trace down to a floor, and lift by exactly 100 cm."""
    local: dict[str, Any] = {}
    bounds = _world_actor_bounds(game, local)
    if not bounds:
        raise RuntimeError(f"{environment_id}: no colliding static-mesh bounds for floor sampling")
    rng = np.random.default_rng(int(seed))
    accepted = list(existing or [])
    attempts = max(200, count * 200)
    trace_attempts = 0
    floor_hits = 0
    interior_rejections = 0
    accepted_evidence: list[dict[str, Any]] = []
    for _ in range(attempts):
        origin, extent = bounds[int(rng.integers(0, len(bounds)))]
        xy = origin[:2] + rng.uniform(-extent[:2], extent[:2])
        start = np.array([xy[0], xy[1], origin[2] + extent[2] + 500.0], dtype=float)
        end = np.array([xy[0], xy[1], origin[2] - extent[2] - 500.0], dtype=float)
        trace_attempts += 1
        floor_result = _line_trace(game, start, end) or {}
        point = _hit_point_from_trace(floor_result)
        normal = _hit_normal_from_trace(floor_result)
        if point is None or normal is None or float(normal[2]) < 0.7:
            continue
        floor_hits += 1
        interior_evidence = _interior_evidence(game, point, normal, floor_result)
        if not interior_evidence["accepted"]:
            interior_rejections += 1
            continue
        candidate = {"location": {"x": float(point[0]), "y": float(point[1]),
                                   "z": float(point[2] + POSE_HEIGHT_ABOVE_FLOOR_CM)},
                     "rotation": {"pitch": 0.0, "yaw": float(rng.uniform(-180, 180)), "roll": 0.0}}
        if any(math.dist((candidate["location"]["x"], candidate["location"]["y"]),
                         (other["location"]["x"], other["location"]["y"])) < POSE_MIN_SEPARATION_CM
               for other in accepted):
            continue
        candidate["interior_evidence"] = interior_evidence
        accepted.append(candidate)
        accepted_evidence.append(interior_evidence)
        if len(accepted) >= count:
            break
    if len(accepted) < count:
        local.update({"pose_source": "world_bounds_downward_floor_trace",
                      "requested": count, "accepted": len(accepted),
                      "trace_attempts": trace_attempts, "floor_hits": floor_hits,
                      "interior_rejections": interior_rejections,
                      "interior_evidence_contract": INTERIOR_EVIDENCE_CONTRACT,
                      "accepted_pose_evidence": accepted_evidence,
                      "accepted_interior_evidence_count": len(accepted_evidence),
                      "minimum_separation_cm": POSE_MIN_SEPARATION_CM,
                      "pose_height_above_floor_cm": POSE_HEIGHT_ABOVE_FLOOR_CM,
                      "yaw_variant_fallback": 0})
        if diagnostics is not None:
            diagnostics.update(local)
        raise RuntimeError(f"{environment_id}: floor sampler found {len(accepted)} of {count} "
                           f"spatially separated poses (trace attempts={trace_attempts}, "
                           f"floor hits={floor_hits})")
    local.update({"pose_source": "world_bounds_downward_floor_trace",
                  "requested": count, "accepted": len(accepted),
                  "trace_attempts": trace_attempts, "floor_hits": floor_hits,
                  "interior_rejections": interior_rejections,
                  "interior_evidence_contract": INTERIOR_EVIDENCE_CONTRACT,
                  "accepted_pose_evidence": accepted_evidence,
                  "interior_evidence_thresholds": accepted_evidence[0]["thresholds"] if accepted_evidence else {
                      "ceiling_min_cm": INTERIOR_CEILING_MIN_CM,
                      "ceiling_max_cm": INTERIOR_CEILING_MAX_CM,
                      "horizontal_ray_count": INTERIOR_HORIZONTAL_RAY_COUNT,
                      "horizontal_ray_length_cm": INTERIOR_HORIZONTAL_RAY_CM,
                      "minimum_horizontal_hits": INTERIOR_MIN_HORIZONTAL_HITS,
                      "minimum_opposing_pairs": INTERIOR_MIN_OPPOSING_PAIRS,
                      "minimum_enclosure_hits_without_opposing_pair": INTERIOR_MIN_ENCLOSURE_HITS,
                      "minimum_horizontal_clearance_cm": POSE_CLEARANCE_CM,
                  },
                  "accepted_interior_evidence_count": len(accepted_evidence),
                  "minimum_separation_cm": POSE_MIN_SEPARATION_CM,
                  "pose_height_above_floor_cm": POSE_HEIGHT_ABOVE_FLOOR_CM,
                  "yaw_variant_fallback": 0})
    if diagnostics is not None:
        diagnostics.update(local)
    return accepted[:count]


def _navmesh_poses(game, environment_id: str, count: int, seed: int,
                   diagnostics: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Return spatially separated floor-backed poses; never duplicate by yaw."""
    if count < 1:
        raise ValueError("pose count must be positive")
    info: dict[str, Any] = {"requested": count, "minimum_separation_cm": POSE_MIN_SEPARATION_CM,
                            "pose_height_above_floor_cm": POSE_HEIGHT_ABOVE_FLOOR_CM,
                            "yaw_variant_fallback": 0}
    nav = _navigation_data(game, info)
    rng = np.random.default_rng(int(seed))
    points = []
    returned = 0
    if nav is not None:
        rounds = 8
        points_per_round = max(count * 16, 128)
        for _ in range(rounds):
            raw = np.asarray(game.navigation_service.get_random_points(
                navigation_data=nav, num_points=points_per_round), dtype=float)
            if raw.ndim == 2 and raw.shape[1] == 3:
                returned += len(raw)
                points.append(raw)
        if points:
            points = np.concatenate(points, axis=0)
            points = points[np.isfinite(points).all(axis=1)]
        else:
            points = np.empty((0, 3), dtype=float)
    else:
        points = np.empty((0, 3), dtype=float)
    unique = {}
    for point in points:
        key = tuple(np.round(point, 2))
        unique.setdefault(key, point)
    unique_points = np.asarray(list(unique.values()), dtype=float).reshape((-1, 3))
    info.update({"returned": returned, "unique": len(unique_points), "rounds": 8,
                 "points_per_round": max(count * 16, 128)})
    # A stream of identical origin points is the characteristic response of a
    # missing/unbuilt navmesh in this runtime. It is never a valid production
    # pose source, including for a one-scene batch.
    if len(unique_points) == 1 and float(np.linalg.norm(unique_points[0])) < 1.0e-6:
        unique_points = np.empty((0, 3), dtype=float)
        info["degenerate_navmesh_output"] = "identical_origin_points"
    accepted: list[dict[str, Any]] = []
    for index in rng.permutation(len(unique_points)):
        point = unique_points[index]
        candidate = {"location": {"x": float(point[0]), "y": float(point[1]),
                                   "z": float(point[2] + POSE_HEIGHT_ABOVE_FLOOR_CM)},
                     "rotation": {"pitch": 0.0, "yaw": float(rng.uniform(-180, 180)), "roll": 0.0}}
        if any(math.dist((candidate["location"]["x"], candidate["location"]["y"]),
                         (other["location"]["x"], other["location"]["y"])) < POSE_MIN_SEPARATION_CM
               for other in accepted):
            continue
        accepted.append(candidate)
        if len(accepted) == count:
            break
    # A repeated origin or a compact/invalid navmesh is not a usable pose
    # source. Supplementing with traced world bounds retains valid points but
    # never manufactures a scene by changing yaw at one location.
    if len(accepted) < count:
        info["navmesh_spatially_accepted"] = len(accepted)
        if diagnostics is not None:
            diagnostics.update(info)
        accepted = _world_bounds_poses(game, environment_id, count, seed,
                                       existing=accepted, diagnostics=info)
        info["pose_source"] = "navmesh_plus_world_bounds_downward_floor_trace"
    else:
        info["pose_source"] = "runtime_navmesh_random_point_plus_100cm"
        info["spatially_accepted"] = len(accepted)
    result = [{"location": p["location"], "rotation": p["rotation"],
               "id": f"{environment_id}-candidate-{i:06d}",
               **({"interior_evidence": p["interior_evidence"]}
                  if "interior_evidence" in p else {})}
              for i, p in enumerate(accepted)]
    info["accepted"] = len(result)
    if diagnostics is not None:
        diagnostics.update(info)
    print(f"[clid_sim_capture] spatial pose sampling {environment_id}: {info}",
          file=sys.stderr, flush=True)
    return result


def _navmesh_poses_in_frame(instance, game, environment_id: str, count: int,
                            seed: int,
                            diagnostics: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Query navmesh data in one caller-owned SPEAR frame transaction.

    ``_navmesh_poses`` performs Unreal game-thread calls and therefore must not
    be invoked between frame transactions.  Keep the transaction wrapper here
    so capture and preflight cannot accidentally diverge or nest frame scopes.
    """
    with instance.begin_frame():
        poses = _navmesh_poses(game, environment_id, count, seed, diagnostics)
    with instance.end_frame(single_step=True):
        pass
    return poses


def _visual_quality(linear: Mapping[str, np.ndarray]) -> dict[str, Any]:
    metrics = {}
    accepted = True
    for eye, value in linear.items():
        image = np.asarray(value, dtype=np.float32)[..., :3]
        finite = bool(np.isfinite(image).all())
        luminance = image.mean(axis=2)
        p01, p50, p999 = (float(np.percentile(luminance, q)) for q in (1, 50, 99.9))
        dynamic = float(p999 - p01)
        eye_ok = finite and dynamic > 1.0e-6 and p999 > 1.0e-6
        accepted = accepted and eye_ok
        metrics[eye] = {"finite": finite, "p01": p01, "p50": p50, "p999": p999,
                        "dynamic_range": dynamic, "accepted": eye_ok}
    return {"accepted": accepted, "eyes": metrics,
            "rejection_policy": "finite-nonempty-scene-linear-image"}


def _write_pair(scene_writer: dataset.SceneWriter, linear: Mapping[str, np.ndarray],
                record: Mapping[str, Any], power: int, exposure: int,
                policy: CapturePolicy, sampling: Mapping[str, Any], gain_db=None,
                parent_checkpoint=None, gain_response_model=None) -> None:
    import clid_sensor_response as response
    transaction = record.get("transaction_identity")
    for eye in ("left", "right"):
        if scene_writer.has_capture(power_percent=power, exposure_us=exposure, eye=eye, gain_db=gain_db):
            continue
        raw = response.rggb_from_linear(linear[eye], exposure, gain_db)
        parent = None if parent_checkpoint is None else dict(
            parent_checkpoint, eye_parent_sha256=parent_checkpoint["eye_parent_sha256"][eye])
        scene_writer.write_array(power_percent=power, exposure_us=exposure, eye=eye, gain_db=gain_db,
                                 array=raw, transaction_identity=transaction,
                                 metadata={"runtime": {"transaction_identity": transaction,
                                                        "actual_intensity_cd": record.get("actual_intensity_cd"),
                                                        "actual_intensity_units": record.get("actual_intensity_units"),
                                                        "matched_beacon": record.get("matched_beacon"),
                                                        "power_response": record.get("power_response")},
                                           "scene_light_intensity_scale": policy.scene_light_scale,
                                           "integration_samples": policy.integration_samples,
                                           "render_scale": policy.render_scale,
                                           "parent_checkpoint": parent,
                                           "gain_response_model": gain_response_model,
                                           "raw_code_statistics": response.code_statistics(raw),
                                           "sampling": {"contract": sampling.get("contract"),
                                                        "samples": sampling.get("samples"),
                                                        "records": sampling.get("records"),
                                                        "constituent_array_sha256": sampling.get("constituent_array_sha256"),
                                                        "constituents_retained": sampling.get("constituents_retained")}})


def _parent_checkpoint_identity(writer, scene, policy, provenance, gain_response_model, temporal_qa=False):
    import clid_parent_checkpoint as parents
    sources = {}
    for name in ("clid_sim_capture.py", "sequence_sampling.py", "clid_sensor_response.py",
                 "clid_parent_checkpoint.py", "clid_encoding_pipeline.py"):
        source = Path(__file__).with_name(name)
        sources[name] = parents.sha256_file(source)
    identity = {
        "scene_id": scene.record["scene_id"],
        "environment_id": scene.record["environment_id"],
        "map_path": scene.record["map_path"],
        "pose_sha256": scene.record["pose_sha256"],
        "schedule": writer.spec.to_json(),
        "calibration": writer.manifest.get("calibration"),
        "run_capture_policy": writer.manifest.get("capture_policy"),
        "capture_policy": dataclasses.asdict(policy),
        "pose_provenance": dict(provenance or {}),
        "gain_response_model": gain_response_model,
        "implementation_sha256": sources,
    }
    if temporal_qa:
        identity['temporal_qa'] = parents.temporal_protocol(policy.integration_samples)
    return json.loads(parents.canonical_json(identity))


def _require_same_scene_state(reference, record):
    import clid_parent_checkpoint as parents
    parents.require_same_scene_state(reference,record)


def _capture_temporal_qa(session, scene, writer, store, identity, pose, scene_id, policy,
                         deadline_check=None, resource_check=None):
    import clid_parent_checkpoint as parents
    from sequence_sampling import capture_mean
    start = store.load(0)
    if start is None:
        raise parents.ParentCheckpointError('Temporal QA requires the canonical beacon-off parent')
    parents.require_beacon_off(start[1])
    protocol = identity['temporal_qa']
    qa_store = parents.temporal_store(scene.path,identity,writer.spec)
    probe = qa_store.load(0)
    if probe is None:
        settling = []
        for _ in range(protocol['settle_stereo_captures']):
            if deadline_check is not None:
                deadline_check()
            if resource_check is not None:
                resource_check(power_percent=0,exposure_us=None)
            unused_linear,record,unused_original = session.capture(dict(pose,id=scene_id),0)
            parents.require_beacon_off(record)
            _require_same_scene_state(start[1],record)
            settling.append(record)
        if deadline_check is not None:
            deadline_check()
        linear,record,unused_mean,sampling = capture_mean(
            session,dict(pose,id=scene_id),0,policy.integration_samples)
        parents.require_beacon_off(record)
        _require_same_scene_state(start[1],record)
        sampling = dict(sampling,temporal_settle_records=settling,
                        temporal_settle_pixels_retained=False,temporal_protocol=protocol)
        probe = qa_store.commit(0,linear,record,sampling)
    _require_same_scene_state(start[1],probe[1])
    result = {'protocol':protocol,'start_checkpoint':start[3],'end_checkpoint':probe[3],
              'drift':parents.temporal_drift(start[0],probe[0]),
              'assessment_status':'diagnostic_pending_native_threshold_review'}
    scene.update_metadata(temporal_qa=result)
    return result


def _encode_power(scene, spec, linear, record, power, policy, sampling, checkpoint, gain_response_model,
                  deadline_check=None, resource_check=None, stage_timings=None, pipeline_check=None):
    for exposure in spec.exposures_us:
        for gain in spec.gain_values:
            if pipeline_check is not None:
                pipeline_check()
            gain_argument = gain if spec.gains_db is not None else None
            if all(scene.has_capture(power_percent=power, exposure_us=exposure, eye=eye,
                                     gain_db=gain_argument) for eye in ("left", "right")):
                continue
            if deadline_check is not None:
                deadline_check()
            if resource_check is not None:
                resource_check(power_percent=power, exposure_us=exposure)
            timer = stage_timings.measure("encode_write") if stage_timings else contextlib.nullcontext()
            with timer:
                _write_pair(scene, linear, record, power, exposure, policy, sampling,
                            gain_db=gain_argument, parent_checkpoint=checkpoint,
                            gain_response_model=gain_response_model)


def _capture_one_scene(session, writer: dataset.DatasetWriter, environment: dataset.EnvironmentSpec,
                       scene_id: str, pose: Mapping[str, Any], policy: CapturePolicy,
                       deadline_check=None, resource_check=None, pose_source: str | None = None,
                       interior_evidence: Mapping[str, Any] | None = None,
                       provenance: Mapping[str, Any] | None = None,
                       stage_timings: Any | None = None, temporal_qa=False, overlap_encoding=False,
                       encoding_worker_limits=None) -> Path:
    """Keep GPU calls on the caller and optionally spawn one CPU writer.

    Caller callbacks remain on the GPU owner's thread. The spawned process
    enforces its own explicit deadline/free-space limits. Scene-record writes
    remain solely on that process until it is joined and reloaded before QA.
    """
    import clid_parent_checkpoint as parents
    import clid_sensor_response as response
    from sequence_sampling import capture_mean
    scene = writer.begin_scene(environment_id=environment.environment_id, scene_id=scene_id,
                               pose=pose, map_path=environment.map_path,
                               interior_evidence=interior_evidence)
    encoding = None
    try:
        gain_response_model = response.response_model(writer.spec.gains_db is not None)
        identity = _parent_checkpoint_identity(writer, scene, policy, provenance, gain_response_model,temporal_qa)
        if scene.record.get("parent_checkpoint_contract"):
            if (scene.record.get("parent_checkpoint_contract") != parents.CONTRACT
                    or scene.record.get("parent_checkpoint_identity") != identity
                    or scene.record.get("gain_response_model") != gain_response_model):
                raise parents.ParentCheckpointError("Resume parent identity, response or implementation changed")
        elif scene.record.get("captures"):
            raise parents.ParentCheckpointError(
                "Legacy partial scene has no committed parents; preserve it and restart with a fresh scene ID")
        else:
            scene.update_metadata(parent_checkpoint_contract=parents.CONTRACT,
                                  parent_checkpoint_identity=identity,
                                  gain_response_model=gain_response_model)
        store = parents.ParentCheckpoint(scene.path, identity, writer.spec.width, writer.spec.height)
        resume_capture_powers = { int(item["power_percent"]) for item in scene.record.get("captures", []) }
        if overlap_encoding:
            import clid_encoding_pipeline as pipeline
            limits = {'deadline_monotonic':time.monotonic() + policy.scene_deadline_seconds}
            limits.update(encoding_worker_limits or {})
            parameters = json.loads(parents.canonical_json({
                'dataset_root':str(writer.root.resolve()),'scene_path':str(scene.path.resolve()),
                'environment_id':environment.environment_id,'scene_id':scene_id,'pose':pose,
                'map_path':environment.map_path,'interior_evidence':interior_evidence,
                'schedule':writer.spec.to_json(),'policy':dataclasses.asdict(policy),
                'identity':identity,'identity_sha256':store.identity_sha256,
                'gain_response_model':gain_response_model,'limits':limits,
            }))
            def encoded_timing(values):
                if stage_timings is not None:
                    for name,value in values.items():
                        stage_timings.values[name] = stage_timings.values.get(name,0.0) + float(value)
            timer = stage_timings.measure('encoding_process_startup') if stage_timings else contextlib.nullcontext()
            with timer:
                encoding = pipeline.ProcessPowerEncodingPipeline(parameters,timing_callback=encoded_timing)
        sampling_records = {}
        checkpoints = {}
        reference_record = None
        quality_power = 50 if 50 in writer.spec.light_levels_percent else max(writer.spec.light_levels_percent)
        quality = None
        for power in writer.spec.light_levels_percent:
            if encoding:
                timer = stage_timings.measure('encoding_backpressure') if stage_timings else contextlib.nullcontext()
                with timer:
                    reservation = encoding.reserve(deadline_check)
            else:
                reservation = contextlib.nullcontext()
            with reservation as slot:
                if deadline_check is not None:
                    deadline_check()
                if resource_check is not None:
                    resource_check(power_percent=power, exposure_us=None)
                timer = stage_timings.measure("parent_load") if stage_timings else contextlib.nullcontext()
                with timer:
                    loaded = store.load(power)
                if loaded is None:
                    if power in resume_capture_powers:
                        raise parents.ParentCheckpointError(f"RAW captures exist without committed parents at power {power}")
                    timer = stage_timings.measure("render_readback") if stage_timings else contextlib.nullcontext()
                    with timer:
                        linear, record, _mean, sampling = capture_mean(
                            session, dict(pose, id=scene_id), power, policy.integration_samples)
                    del _mean
                    if reference_record is not None:
                        _require_same_scene_state(reference_record, record)
                    timer = stage_timings.measure("parent_commit") if stage_timings else contextlib.nullcontext()
                    with timer:
                        loaded = store.commit(power, linear, record, sampling)
                linear, record, sampling, checkpoint = loaded
                if reference_record is None:
                    reference_record = record
                else:
                    _require_same_scene_state(reference_record, record)
                checkpoints[str(power)] = checkpoint
                sampling_records[str(power)] = {
                    "contract": sampling.get("contract"), "samples": sampling.get("samples"),
                    "records": sampling.get("records"),
                    "constituent_array_sha256": sampling.get("constituent_array_sha256"),
                    "constituents_retained": sampling.get("constituents_retained"),
                }
                if power == quality_power:
                    quality = _visual_quality(linear)
                    if not quality["accepted"]:
                        raise RuntimeError(f"{scene_id}: empty/nonfinite rendered view at {power}% beacon: {quality}")
                if encoding:
                    slot.submit(power)
                    del linear,loaded
                else:
                    _encode_power(scene,writer.spec,linear,record,power,policy,sampling,checkpoint,gain_response_model,
                                  deadline_check,resource_check,stage_timings)
        if encoding:
            timer = stage_timings.measure('encoding_drain') if stage_timings else contextlib.nullcontext()
            with timer:
                encoding.finish()
            scene = writer.begin_scene(environment_id=environment.environment_id,scene_id=scene_id,
                                       pose=pose,map_path=environment.map_path,
                                       interior_evidence=interior_evidence)
        if temporal_qa:
            timer = stage_timings.measure('temporal_qa') if stage_timings else contextlib.nullcontext()
            with timer:
                _capture_temporal_qa(session,scene,writer,store,identity,pose,scene_id,policy,
                                     deadline_check=deadline_check,resource_check=resource_check)
        parent_errors = parents.audit_parent_checkpoints(scene.path, scene.record, writer.spec)
        if parent_errors:
            raise parents.ParentCheckpointError("; ".join(parent_errors))
        code_statistics = {}
        for item in scene.record["captures"]:
            sidecar = json.loads((scene.path/item["sidecar"]).read_text())
            code_statistics[item["path"]] = sidecar["metadata"]["raw_code_statistics"]
        # Keep the quality and sampling contract visible to the viewer/auditor.
        scene.update_metadata(
            capture_policy={"scene_light_intensity_scale": policy.scene_light_scale,
                            "integration_samples": policy.integration_samples,
                            "render_scale": policy.render_scale,
                            "sampling_contract": "spear.sequence_fixed_pose_mean.v1"},
            visual_quality=quality, sampling=sampling_records,
            parent_checkpoints=checkpoints,
            sweep_quality={"array_count": len(code_statistics), "code_statistics": code_statistics,
                           "assessment_status": "deterministic_checks_only_visual_review_pending",
                           "limitation": "Finite/nonempty render and file/parent checks do not certify visual or physical acceptance."},
            pose_source=pose_source or "runtime_spatial_floor_backed_sampler",
            pose_provenance=dict(provenance or {}),
            stage_timings=stage_timings.json() if stage_timings else {})
        timer = stage_timings.measure("audit") if stage_timings else contextlib.nullcontext()
        with timer:
            return scene.complete()
    except BaseException:
        if encoding:
            encoding.finish(abort=True)
        # Leave the atomic .in_progress directory for the next invocation. It
        # contains enough manifest state to resume; callers can audit it.
        raise


def _notify_scene_completed(args: argparse.Namespace, writer: dataset.DatasetWriter,
                            final: Path, elapsed: float) -> None:
    """Run QA notification while keeping the live manifest compaction-safe."""
    callback = getattr(args, "scene_completed_callback", None)
    if callback is None:
        return
    try:
        callback(final, elapsed)
    finally:
        if getattr(args, "incremental_audit", False):
            # The callback may compact/reject a scene and update the disk index,
            # including before raising. Preserve that update without rehashing
            # all completed arrays or discarding live timing metadata.
            manifest = dataset.validate_manifest(json.loads(writer.manifest_path.read_text()))
            writer.manifest["scenes"] = manifest["scenes"]
        else:
            writer.reconcile_scenes()


def _prepared_path_identity(prepared: Mapping[str, Any]) -> dict[str, Any]:
    """Freeze the route inputs and exact ordered qualified selection pool."""
    return {"map_path": prepared["map_path"], "routes": prepared["routes"],
            "selected_qualified_identities": prepared["selection_identity"]}


def _prepare_recorded_path_in_frame(instance, game, environment_id, prepare, count):
    """Finish healthy transactions before raising an expected planning failure.

    If frame completion itself fails, retain the preparation error as primary
    and chain the RPC/frame failure for runtime recovery. Cancellation continues
    through the normal owner cleanup path without being converted or retried.
    """
    prepared = None
    preparation_error = None
    try:
        with instance.begin_frame():
            try:
                prepared = prepare(instance, game, environment_id, count=count)
            except Exception as exc:
                preparation_error = exc
        with instance.end_frame(single_step=True):
            pass
    except Exception as exc:
        if preparation_error is not None:
            raise preparation_error from exc
        raise
    if preparation_error is not None:
        raise preparation_error
    return prepared


def capture(args: argparse.Namespace) -> dict[str, Any]:
    import clid_path_collection as path_collection
    root = args.output.expanduser().resolve()
    policy = CapturePolicy(
        scene_light_scale=float(getattr(args, "scene_light_scale", 0.5)),
        integration_samples=int(getattr(args, "integration_samples", 8)),
        render_scale=int(getattr(args, "render_scale", 2)),
        beacon_asset=args.matched_beacon_asset,
        beacon_power_curve=args.beacon_power_curve,
        startup_frames=args.startup_frames,
        warmup_frames=args.warmup_frames,
        scene_deadline_seconds=float(getattr(args, "scene_deadline_seconds", 30.0 * 60.0)),
        batch_deadline_seconds=float(getattr(args, "batch_deadline_seconds", 4.0 * 60.0 * 60.0)))
    custom_quotas = getattr(args, "custom_quotas", None)
    phase = ("collection" if custom_quotas is not None else
             "pilot" if args.pilot else "qa" if args.qa else
             "production" if args.production else None)
    if phase is None:
        raise ValueError("capture requires a bounded phase or custom quotas")
    if custom_quotas is not None:
        quotas = {str(name): int(value) for name, value in custom_quotas.items()}
        unknown = sorted(set(quotas) - set(dataset.ENVIRONMENTS))
        if unknown or not quotas or any(value < 1 for value in quotas.values()):
            raise ValueError(f"invalid custom capture quotas; unknown={unknown}, quotas={quotas}")
        gate = {"phase": phase, "current_phase": _manifest_phase(root),
                "counts": _existing_counts(root), "quotas": dict(quotas)}
    else:
        quotas = _quota_plan(pilot=args.pilot, qa=args.qa, production=args.production,
                             environment=args.environment, limit=args.limit)
        gate = _phase_gate(root, phase, quotas=quotas)
    plan = build_plan(root, quotas, policy, production=args.production)
    predetermined = getattr(args, "predetermined_poses", None)
    predetermined_provider = getattr(args, "recorded_pose_preparer", None)
    predetermined_by_scene: dict[str, Mapping[str, Any]] = {}
    if predetermined is not None and predetermined_provider is None:
        for environment_id, values in predetermined.items():
            if environment_id not in quotas:
                raise ValueError(f"predetermined pose environment not requested: {environment_id}")
            offset = plan["existing_counts"].get(environment_id, 0)
            environment_scenes = [item for item in plan["scenes"]
                                  if item["environment_id"] == environment_id]
            if len(values) < offset + len(environment_scenes):
                raise ValueError(f"{environment_id}: predetermined poses cannot satisfy cumulative quota")
            for item, pose_record in zip(environment_scenes, values[offset:]):
                if not isinstance(pose_record, Mapping) or "pose" not in pose_record:
                    raise ValueError("predetermined pose record requires pose and provenance")
                predetermined_by_scene[item["scene_id"]] = pose_record
    if args.dry_run:
        return {"mode": "dry_run", "phase_gate": gate, "plan": plan,
                "runtime_commands": [_runtime_args(dataset.EnvironmentSpec.from_id(e), policy,
                                                    args.rig, args.editor, policy.beacon_power_curve)
                                      for e in quotas]}
    writer = _ensure_writer(
        root, policy, args.rig,
        environment_targets=getattr(args, "environment_targets", None),
        reconcile=not getattr(args, "incremental_audit", False))
    if predetermined is not None or predetermined_provider is not None:
        identities = getattr(args, "path_collection_manifest", {})
        previous = writer.manifest.get("path_collection")
        if previous is not None:
            for key in ("selector_version", "pose_source_config"):
                if previous.get(key) != identities.get(key):
                    raise RuntimeError("resume path identities or selection config differ from run manifest")
        writer.manifest["pose_source"] = "recorded_paths"
        writer.manifest["path_collection"] = previous or identities
        preparation_timing = getattr(args, "pose_preparation_stage_seconds", None)
        if preparation_timing:
            writer.manifest.setdefault("timing", {}).setdefault(
                "pose_preparation_runs", []).append({"stage_seconds": preparation_timing,
                                                      "recorded_at": dataset.utc_now()})
        writer._write_manifest()
    if phase != "collection":
        _set_manifest_phase(writer, {"pilot": "pilot_in_progress", "qa": "qa_in_progress",
                                     "production": "production_in_progress"}[phase])
    results = []
    pending = [item for item in plan["scenes"]
               if f"{item['environment_id']}/{item['scene_id']}" not in dataset.index_scenes(root)]
    for batch_start in range(0, len(pending), args.batch_size):
        batch_started = time.monotonic()
        batch = pending[batch_start:batch_start + args.batch_size]
        by_env: dict[str, list[dict[str, Any]]] = {}
        for item in batch:
            by_env.setdefault(item["environment_id"], []).append(item)
        for environment_id, items in by_env.items():
            environment = dataset.EnvironmentSpec.from_id(environment_id)
            instance = game = session = settings = None
            batch_timing = path_collection.StageTimings()
            try:
                with batch_timing.measure("launch_setup"):
                    instance, game, controls = _make_runtime(environment, policy, args.rig, args.editor)
                import render_recorded_path as replay
                from stereo_capture_session import StereoCaptureSession
                from static_render_settings import StaticRenderSettings
                import sewer_stereo_raw as stereo
                with batch_timing.measure("launch_setup"), instance.begin_frame():
                    pc = replay.flashlight_live.get_player_controller(game)
                    replay.flashlight_live.apply_live_runtime_render_config(game, pc, controls)
                    scaled, skipped = replay.flashlight_live.scale_scene_light_intensities(
                        game, policy.scene_light_scale)
                    if int(scaled) < 1:
                        raise RuntimeError(f"{environment_id}: runtime found no scene light components to scale")
                    writer.manifest.setdefault("runtime_policy_checks", []).append({
                        "environment_id": environment_id,
                        "map_path": environment.map_path,
                        "scene_light_intensity_scale": policy.scene_light_scale,
                        "scaled_components": int(scaled), "skipped_components": int(skipped),
                        "beacon_created_after_scene_scaling": True,
                    })
                    writer._write_manifest()
                with batch_timing.measure("launch_setup"), instance.end_frame(single_step=True):
                    pass
                with batch_timing.measure("launch_setup"):
                    if policy.render_scale == 2:
                        settings = StaticRenderSettings(instance, game, {"r.Shadow.Virtual.MaxPhysicalPages": 8192})
                        settings.apply()
                    calibration = stereo.load_calibration(str(args.rig))
                    session = StereoCaptureSession(instance, game, calibration, controls, policy.overscan)
                pose_diagnostics: dict[str, Any] = {}
                if predetermined is None and predetermined_provider is None:
                    with batch_timing.measure("pose_generation_validation"):
                        poses = _navmesh_poses_in_frame(instance, game, environment_id,
                                                        len(items), items[0]["candidate_seed"],
                                                        diagnostics=pose_diagnostics)
                    pose_records = [{"pose": pose} for pose in poses]
                else:
                    if predetermined_provider is not None:
                        prepared = _prepare_recorded_path_in_frame(
                            instance, game, environment_id, predetermined_provider, len(items))
                        pose_records = list(prepared["selected"])
                        if len(pose_records) != len(items):
                            raise RuntimeError(f"{environment_id}: runtime preparation returned "
                                               f"{len(pose_records)} poses for {len(items)} requested scenes")
                        for item, record in zip(items, pose_records):
                            predetermined_by_scene[item["scene_id"]] = record
                        identities = dict(writer.manifest.get("path_collection") or
                                          getattr(args, "path_collection_manifest", {}))
                        identity = _prepared_path_identity(prepared)
                        previous_identity = writer.manifest.get("path_collection", {}).get(
                            "environments", {}).get(environment_id)
                        if previous_identity is not None and previous_identity != identity:
                            raise RuntimeError("resume route freeze or selected pose identities differ")
                        identities.setdefault("environments", {})[environment_id] = identity
                        writer.manifest["path_collection"] = identities
                        writer.manifest["path_collection"].setdefault(
                            "submitted_batches", []).append({
                                "environment_id": environment_id,
                                "completion_keys": [record["completion_key"] for record in pose_records],
                                "pose_load_generation_validation_seconds": prepared.get(
                                    "pose_load_generation_validation_seconds"),
                                "recorded_at": dataset.utc_now()})
                        preparation_seconds = prepared.get("pose_load_generation_validation_seconds")
                        if preparation_seconds is not None:
                            writer.manifest.setdefault("timing", {}).setdefault(
                                "pose_preparation_runs", []).append({
                                    "environment_id": environment_id,
                                    "stage_seconds": {"pose_load_generation_validation": preparation_seconds},
                                    "recorded_at": dataset.utc_now()})
                        writer._write_manifest()
                    else:
                        pose_records = [predetermined_by_scene[item["scene_id"]] for item in items]
                    poses = [record["pose"] for record in pose_records]
                    pose_diagnostics["pose_source"] = "recorded_paths_deterministic_selection"
                with batch_timing.measure("launch_setup"):
                    session.open(poses[0])
                    with batch_timing.measure("warmup"):
                        session.warmup(poses[0], policy.startup_frames)
                    session.set_paused(True)
                for item, pose, pose_record in zip(items, poses, pose_records):
                    scene_timing = path_collection.StageTimings()
                    before_scene = getattr(args, "before_scene_callback", None)
                    if before_scene is not None:
                        before_scene(item)
                    with scene_timing.measure("warmup"):
                        session.warmup(pose, policy.warmup_frames)
                    last_error = None
                    scene_started = time.monotonic()
                    for attempt in range(args.max_retries + 1):
                        def deadline_check():
                            if time.monotonic() - scene_started > policy.scene_deadline_seconds:
                                raise TimeoutError(f"{item['scene_id']}: 30-minute scene deadline exceeded")
                            if time.monotonic() - batch_started > policy.batch_deadline_seconds:
                                raise TimeoutError(f"batch: 4-hour deadline exceeded")
                        try:
                            final = _capture_one_scene(session, writer, environment,
                                                       item["scene_id"], pose, policy,
                                                       deadline_check=deadline_check,
                                                       resource_check=getattr(args, "resource_check", None),
                                                       pose_source=pose_diagnostics.get("pose_source"),
                                                       interior_evidence=(pose_record.get("interior_evidence") or
                                                                          pose.get("interior_evidence")),
                                                       provenance={key: value for key, value in pose_record.items()
                                                                   if key != "pose"},
                                                       stage_timings=scene_timing)
                            # scene.complete performs the strict scene audit. Persist
                            # the final timing record only after that stage exits.
                            final_record = json.loads((final / dataset.SCENE_MANIFEST_NAME).read_text())
                            final_record["stage_timings"] = scene_timing.json()
                            dataset._atomic_json(final / dataset.SCENE_MANIFEST_NAME, final_record)
                            results.append(str(final.relative_to(root)))
                            elapsed = time.monotonic() - scene_started
                            timing = writer.manifest.setdefault("timing", {"scenes": [], "eta_seconds": None})
                            timing.setdefault("scenes", [])
                            timing.setdefault("eta_seconds", None)
                            timing["scenes"] = [entry for entry in timing["scenes"]
                                                if entry.get("scene_id") != item["scene_id"]]
                            timing["scenes"].append({"scene_id": item["scene_id"],
                                                     "environment_id": environment_id,
                                                     "duration_seconds": elapsed,
                                                     "stage_seconds": scene_timing.json(),
                                                     "completed_at": dataset.utc_now()})
                            durations = [float(entry["duration_seconds"]) for entry in timing["scenes"]]
                            remaining_after = max(0, len(pending) - len(results))
                            timing["mean_scene_seconds"] = sum(durations) / len(durations)
                            timing["eta_seconds"] = remaining_after * timing["mean_scene_seconds"]
                            timing["scene_deadline_seconds"] = policy.scene_deadline_seconds
                            timing["batch_deadline_seconds"] = policy.batch_deadline_seconds
                            writer._write_manifest()
                            last_error = None
                            break
                        except Exception as exc:
                            last_error = exc
                            health_probe = getattr(args, "runtime_health_check", runtime_is_healthy)
                            if not health_probe(instance, session):
                                raise RuntimeUnhealthyError(
                                    f"{item['scene_id']}: runtime health probe failed after capture error") from exc
                            if attempt >= args.max_retries:
                                raise
                            print(f"Retrying {item['scene_id']} after bounded failure: {exc}",
                                  file=sys.stderr, flush=True)
                    if last_error is not None:
                        raise last_error
                    # QA/logging failures happen after atomic scene completion
                    # and must never cause the completed pixels to be retried.
                    _notify_scene_completed(args, writer, final, elapsed)
                    progress = getattr(args, "progress_callback", None)
                    if progress is not None:
                        progress({"environment_id": environment_id,
                                  "scene_id": item["scene_id"],
                                  "completed": len(results), "total": len(pending)})
            finally:
                # Cleanup must never replace the capture exception (for
                # example, a failed pose query can already poison the engine
                # frame state). If there was no primary exception, surface the
                # first cleanup failure after attempting every owned resource.
                primary_active = sys.exc_info()[0] is not None
                cleanup_errors = []
                if session is not None:
                    try:
                        session.close()
                    except BaseException as exc:
                        cleanup_errors.append(exc)
                if settings is not None:
                    try:
                        settings.restore()
                    except BaseException as exc:
                        cleanup_errors.append(exc)
                if instance is not None:
                    try:
                        with batch_timing.measure("shutdown"):
                            instance.close()
                    except BaseException as exc:
                        cleanup_errors.append(exc)
                timing = writer.manifest.setdefault("timing", {"scenes": [], "eta_seconds": None})
                timing.setdefault("batches", []).append({
                    "environment_id": environment_id, "scene_ids": [item["scene_id"] for item in items],
                    "state": "failed" if primary_active or cleanup_errors else "complete",
                    "stage_seconds": batch_timing.json(), "recorded_at": dataset.utc_now()})
                writer._write_manifest()
                if cleanup_errors and not primary_active:
                    raise cleanup_errors[0]
    if getattr(args, "incremental_audit", False):
        # SceneWriter.complete() strictly audits every new scene before its
        # atomic rename and manifest insertion. The collection coordinator
        # performs one full reconciliation on resume and a strict dataset
        # audit at finalization, avoiding quadratic re-hashing between them.
        audit = {"state": "complete", "mode": "incremental",
                 "new_scene_count": len(results)}
    else:
        audit = writer.audit(strict=False)
    if audit.get("state") == "complete" and phase != "collection":
        if phase == "qa":
            generate_qa_review(root)
        _set_manifest_phase(writer, _advance_phase(writer, phase, audit), audit)
    if args.production and audit.get("state") == "complete" and _manifest_phase(root) == "production_complete":
        writer.finalize_dataset()
    return {"mode": "capture", "completed": results, "audit": audit}


def capture_custom(args: argparse.Namespace, quotas: Mapping[str, int]) -> dict[str, Any]:
    """Capture arbitrary cumulative quotas without changing legacy phase gates.

    This is the supported entry point for config-driven collection.  Quotas
    are cumulative accepted candidates present in the dataset root, allowing a
    coordinator to request exactly one additional scene at a time.
    """
    args.custom_quotas = dict(quotas)
    return capture(args)


def capture_pose_batch(args: argparse.Namespace, environment_id: str,
                       pose_records: Iterable[Mapping[str, Any]], *,
                       path_collection_manifest: Mapping[str, Any],
                       recorded_pose_preparer=None,
                       expected_count: int | None = None) -> dict[str, Any]:
    """Supported persistent-batch entry point for predetermined poses.

    Records are consumed as lightweight pose/provenance mappings. Pixel arrays
    remain scoped to ``_capture_one_scene`` and are never accumulated here.
    The cumulative quota preserves the existing writer's resume semantics.
    """
    if environment_id not in dataset.ENVIRONMENTS:
        raise ValueError(f"unknown environment: {environment_id}")
    quality_profile = str(getattr(args, "quality_profile", "production"))
    expected_quality = {"production": (8, 2), "fast_smoke": (2, 1)}
    actual_quality = (int(getattr(args, "integration_samples", 8)),
                      int(getattr(args, "render_scale", 2)))
    if quality_profile not in expected_quality or actual_quality != expected_quality[quality_profile]:
        raise ValueError(f"recorded-path {quality_profile} full-quality contract mismatch")
    records = list(pose_records)
    if recorded_pose_preparer is not None:
        if records:
            raise ValueError("provide records or a runtime pose preparer, not both")
        count = int(expected_count or 0)
        if not 1 <= count <= 10:
            raise ValueError("recorded-path batch expected_count must be within 1..10")
    else:
        count = len(records)
    if not records:
        if recorded_pose_preparer is None:
            return {"mode": "capture", "completed": [], "audit": None}
    initial_existing = _existing_counts(args.output.expanduser().resolve()).get(environment_id, 0)
    target_total = initial_existing + count
    # Placeholder entries align the cumulative writer quota; capture() skips
    # them and visits only the supplied incomplete records.
    if recorded_pose_preparer is not None:
        args.recorded_pose_preparer = recorded_pose_preparer
        args.predetermined_poses = None
    else:
        placeholders = [{"pose": records[0]["pose"]} for _ in range(initial_existing)]
        args.predetermined_poses = {environment_id: placeholders + records}
    args.path_collection_manifest = dict(path_collection_manifest)
    args.batch_size = min(int(getattr(args, "batch_size", count)), count)
    restarts = 0
    while True:
        try:
            result = capture_custom(args, {environment_id: target_total})
            result["runtime_restarts"] = restarts
            return result
        except RuntimeUnhealthyError:
            if restarts >= int(getattr(args, "max_retries", 1)):
                raise
            restarts += 1
            time.sleep(min(5.0 * restarts, 15.0))


def preflight(args: argparse.Namespace) -> dict[str, Any]:
    if args.pose_count < 1:
        raise ValueError("--pose-count must be positive")
    policy = CapturePolicy(
        scene_light_scale=float(getattr(args, "scene_light_scale", 0.5)),
        integration_samples=int(getattr(args, "integration_samples", 8)),
        render_scale=int(getattr(args, "render_scale", 2)),
        beacon_asset=args.matched_beacon_asset,
        beacon_power_curve=args.beacon_power_curve,
        startup_frames=int(getattr(args, "startup_frames", 90)),
        warmup_frames=int(getattr(args, "warmup_frames", 30)),
        scene_deadline_seconds=float(getattr(args, "scene_deadline_seconds", 30.0 * 60.0)),
        batch_deadline_seconds=float(getattr(args, "batch_deadline_seconds", 4.0 * 60.0 * 60.0)))
    quotas = {name: 1 for name in (args.environment,) if name} or dict(PILOT_QUOTAS)
    root = args.output.expanduser().resolve()
    plan = build_plan(root, quotas, policy, production=False)
    checks = {"editor": {"path": str(args.editor), "exists": args.editor.is_file(),
                          "executable": os.access(args.editor, os.X_OK)},
              "uproject": (REPO / "cpp/unreal_projects/SpearSim/SpearSim.uproject").is_file(),
              "rig": (args.rig / "calibration/rig.json").is_file(),
              "calibration": _sanitized_calibration(args.rig),
              "matched_beacon": _resolved_beacon_policy(policy),
              "maps": {name: dataset.ENVIRONMENTS[name]["map_path"] for name in quotas},
              "plan": plan}
    if not args.dry_run:
        for name in quotas:
            environment = dataset.EnvironmentSpec.from_id(name)
            instance = None
            session = None
            try:
                instance, game, controls = _make_runtime(environment, policy, args.rig, args.editor)
                import render_recorded_path as replay
                with instance.begin_frame():
                    pc = replay.flashlight_live.get_player_controller(game)
                    replay.flashlight_live.apply_live_runtime_render_config(game, pc, controls)
                    scaled, skipped = replay.flashlight_live.scale_scene_light_intensities(game, policy.scene_light_scale)
                    if int(scaled) < 1:
                        raise RuntimeError(f"{name}: runtime found no scene light components to scale")
                with instance.end_frame(single_step=True):
                    pass
                pose_diagnostics: dict[str, Any] = {}
                poses = _navmesh_poses_in_frame(instance, game, name, args.pose_count, 0,
                                                diagnostics=pose_diagnostics)
                checks.setdefault("runtime", {})[name] = {
                    "map": environment.map_path,
                    "navmesh": pose_diagnostics.get("navigation_data_source", "unavailable"),
                    "navmesh_pose_count": len(poses),
                    "pose_only": True, "pose_diagnostics": pose_diagnostics,
                    "scene_light_scale": policy.scene_light_scale,
                    "render_scale": policy.render_scale, "scaled_components": int(scaled),
                    "skipped_components": int(skipped),
                }
            finally:
                try:
                    if session is not None:
                        session.close()
                finally:
                    if instance is not None:
                        instance.close()
    checks["state"] = ("pass" if not args.dry_run else "dry_run_ready") if (
        checks["editor"]["exists"] and checks["uproject"] and checks["rig"]) else "blocked"
    return checks


def audit(args: argparse.Namespace) -> dict[str, Any]:
    result = dataset.audit_dataset(args.output, strict=False, require_targets=args.production)
    if args.output.is_dir():
        (args.output / dataset.AUDIT_NAME).write_text(_json(result) + "\n", encoding="utf-8")
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--editor", type=Path, default=DEFAULT_EDITOR)
    parser.add_argument("--rig", type=Path, default=DEFAULT_RIG)
    parser.add_argument("--matched-beacon-asset", default=None)
    parser.add_argument("--beacon-power-curve", default=DEFAULT_CURVE)
    sub = parser.add_subparsers(dest="command", required=True)

    def io_overrides(command):
        # Accept the operational options both before and after the subcommand;
        # argparse's ``SUPPRESS`` keeps a subcommand omission from overwriting
        # a value supplied in the global position.
        command.add_argument("--output", type=Path, default=argparse.SUPPRESS)
        command.add_argument("--editor", type=Path, default=argparse.SUPPRESS)
        command.add_argument("--rig", type=Path, default=argparse.SUPPRESS)
        command.add_argument("--matched-beacon-asset", default=argparse.SUPPRESS)
        command.add_argument("--beacon-power-curve", default=argparse.SUPPRESS)

    def common(command):
        io_overrides(command)
        command.add_argument("--pilot", action="store_true")
        command.add_argument("--qa", action="store_true", help="run the bounded 50-scene QA stage")
        command.add_argument("--production", action="store_true")
        command.add_argument("--environment", choices=sorted(dataset.ENVIRONMENTS))
        command.add_argument("--limit", type=int)
        command.add_argument("--dry-run", action="store_true")

    plan_parser = sub.add_parser("plan", help="print a bounded capture plan")
    common(plan_parser)
    pre_parser = sub.add_parser("preflight", help="validate maps, rig, disk and navmesh")
    io_overrides(pre_parser)
    pre_parser.add_argument("--environment", choices=sorted(dataset.ENVIRONMENTS))
    pre_parser.add_argument("--pose-count", type=int, default=5,
                            help="spatial candidates per map; preflight never captures pixels")
    pre_parser.add_argument("--dry-run", action="store_true")
    cap_parser = sub.add_parser("capture", help="capture pilot or production scenes")
    common(cap_parser)
    cap_parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    cap_parser.add_argument("--startup-frames", type=int, default=90)
    cap_parser.add_argument("--warmup-frames", type=int, default=30)
    cap_parser.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    aud_parser = sub.add_parser("audit", help="audit completed and partial scenes")
    io_overrides(aud_parser)
    aud_parser.add_argument("--production", action="store_true")
    review_parser = sub.add_parser("qa-review", help="build the bounded 5x10 QA contact sheet")
    io_overrides(review_parser)
    review_set_parser = sub.add_parser("qa-review-set", help="set one QA review status")
    io_overrides(review_set_parser)
    review_set_parser.add_argument("scene_key")
    review_set_parser.add_argument("--status", choices=("pending", "accepted", "quarantine"), required=True)
    review_set_parser.add_argument("--reason", default="")
    view_parser = sub.add_parser("viewer", help="serve the read-only dataset viewer")
    io_overrides(view_parser)
    view_parser.add_argument("--bind", default="127.0.0.1")
    view_parser.add_argument("--port", type=int, default=8778)
    view_parser.add_argument("--cache-size", type=int, default=32)
    args = parser.parse_args(argv)
    if args.command == "plan":
        quotas = _quota_plan(pilot=args.pilot, qa=args.qa, production=args.production,
                             environment=args.environment, limit=args.limit)
        phase = "pilot" if args.pilot else "qa" if args.qa else "production" if args.production else "pilot"
        gate = _phase_gate(args.output.expanduser().resolve(), phase, quotas=quotas)
        print(_json({"phase_gate": gate,
                     "plan": build_plan(args.output, quotas, CapturePolicy(), production=args.production)}))
    elif args.command == "preflight":
        print(_json(preflight(args)))
    elif args.command == "capture":
        if args.batch_size < 1 or args.batch_size > DEFAULT_BATCH_SIZE:
            parser.error("--batch-size must be between 1 and 10")
        if args.max_retries < 0 or args.max_retries > DEFAULT_MAX_RETRIES:
            parser.error("--max-retries must be 0 or 1")
        print(_json(capture(args)))
    elif args.command == "audit":
        print(_json(audit(args)))
    elif args.command == "qa-review":
        print(_json(generate_qa_review(args.output)))
    elif args.command == "qa-review-set":
        print(_json(update_qa_review(args.output.expanduser().resolve(), args.scene_key,
                                     args.status, args.reason)))
    elif args.command == "viewer":
        from examples.clid_sim_dataset.viewer import Dataset, make_server
        server = make_server(Dataset(args.output, args.cache_size), args.bind, args.port)
        print(f"CLID simulation viewer: http://{args.bind}:{args.port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
