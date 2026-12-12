#!/usr/bin/env python3
"""Core storage and validation for the SPEAR static simulation dataset.

The format deliberately resembles the useful parts of ``clid-capture`` while
being honest about what a simulator can provide.  The pixel files are
renderer-derived synthetic RGGB ``uint16`` arrays; they are not FLIR RAW and
there are no fabricated lidar, ZED, or physical-sensor records in this format.

This module is intentionally independent of Unreal.  A capture runner can use
``DatasetWriter`` after each successful render, while the viewer and the Unreal
orchestration layer remain separate consumers of the manifests.
"""

from __future__ import annotations

import dataclasses
import datetime as _datetime
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import random
import shutil
import tempfile
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np


FORMAT_VERSION = "1.0.0"
FORMAT_ID = "spear.clid_sim_static.v1"
MANIFEST_NAME = "run_manifest.json"
AUDIT_NAME = "sim_audit.json"
SCENE_MANIFEST_NAME = "scene.json"
SUPPORTED_EYES = ("left", "right")
DEFAULT_WIDTH = 1920
DEFAULT_HEIGHT = 1200
DEFAULT_EXPOSURES_US = (1000, 2000, 4000, 8000, 16000)
DEFAULT_LIGHT_LEVELS = tuple(range(0, 101, 10))
DEFAULT_GAIN_DB = 12.0
DEFAULT_ENVIRONMENT_IDS = ("sewer", "museum", "shopping_mall_scene")


# These names and paths are the authoritative local environment identities.
# The maps are licensed/local assets; this module never edits or stages them.
_ENVIRONMENT_DEFAULTS = {
    "sewer": {
        "display_name": "Sewerage",
        "map_path": "/Game/ASewerage/Maps/Sewerage",
        "target_scene_count": 167,
        "usability": "packaged-startup-ready-user-visual-approved-needs-simulation-validation",
    },
    "museum": {
        "display_name": "Museum Demo",
        "map_path": "/Game/Museum/Maps/Demo",
        "target_scene_count": 167,
        "usability": "packaged-startup-ready-user-visual-approved-needs-simulation-validation",
    },
    "shopping_mall_scene": {
        "display_name": "Shopping Mall Scene",
        "map_path": "/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL",
        "target_scene_count": 166,
        "usability": "local-only-licensed-fab-needs-runtime-visual-validation",
    },
    "cyberpunk_market": {
        "display_name": "Cyberpunk Market",
        "map_path": "/Game/CyberMarket/Maps/CiberUndergroundMarket",
        "target_scene_count": 179,
        "usability": "local-only-licensed-needs-runtime-visual-validation",
    },
    "home_interior": {
        "display_name": "Home Interior",
        "map_path": "/Game/Home_Interior/Maps/Home_Interior",
        "target_scene_count": 16,
        "usability": "local-only-licensed-needs-runtime-visual-validation",
    },
}


def _load_environments():
    ledger_path = Path(__file__).resolve().parents[2] / "docs" / "environment_ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    environments = {}
    for item in ledger["environments"]:
        name = item["alias"]
        if name in environments:
            raise ValueError(f"duplicate environment ledger alias: {name}")
        defaults = _ENVIRONMENT_DEFAULTS.get(name, {})
        environments[name] = {
            "display_name": item["display_name"],
            "map_path": item["unreal_map_path"],
            "target_scene_count": defaults.get("target_scene_count", 1),
            "usability": defaults.get("usability", "needs-runtime-collection-validation"),
        }
    missing = set(DEFAULT_ENVIRONMENT_IDS) - set(environments)
    if missing:
        raise ValueError(f"environment ledger is missing legacy maps: {sorted(missing)}")
    return environments


ENVIRONMENTS = _load_environments()


class DatasetValidationError(ValueError):
    """Raised when a dataset or capture record violates the format contract."""


@dataclasses.dataclass(frozen=True)
class EnvironmentSpec:
    environment_id: str
    display_name: str
    map_path: str
    target_scene_count: int
    usability: str

    @classmethod
    def from_id(cls, environment_id: str) -> "EnvironmentSpec":
        try:
            item = ENVIRONMENTS[environment_id]
        except KeyError as exc:
            raise DatasetValidationError(f"unknown environment: {environment_id}") from exc
        return cls(environment_id, **item)


@dataclasses.dataclass(frozen=True)
class DatasetSpec:
    """Immutable schedule and image contract shared by writer and auditor."""

    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT
    exposures_us: tuple[int, ...] = DEFAULT_EXPOSURES_US
    light_levels_percent: tuple[int, ...] = DEFAULT_LIGHT_LEVELS
    gain_db: float = DEFAULT_GAIN_DB
    integration_samples: int = 8
    render_scale: int = 2
    gains_db: tuple | None = None

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0 or self.width % 2 or self.height % 2:
            raise DatasetValidationError("synthetic Bayer dimensions must be positive and even")
        if not self.exposures_us or tuple(sorted(set(self.exposures_us))) != self.exposures_us:
            raise DatasetValidationError("exposures_us must be sorted and unique")
        if any(int(value) != value or value <= 0 for value in self.exposures_us):
            raise DatasetValidationError("exposures_us must contain positive integers")
        if not self.light_levels_percent or tuple(sorted(set(self.light_levels_percent))) != self.light_levels_percent:
            raise DatasetValidationError("light_levels_percent must be sorted and unique")
        if any(int(value) != value or not 0 <= value <= 100 for value in self.light_levels_percent):
            raise DatasetValidationError("light levels must be integer percentages in [0, 100]")
        if not math.isfinite(float(self.gain_db)) or self.gain_db < 0:
            raise DatasetValidationError("gain_db must be finite and non-negative")
        if self.gains_db is not None:
            try:
                gains = tuple(float(value) for value in self.gains_db)
            except (TypeError, ValueError) as exc:
                raise DatasetValidationError("gains_db must contain finite non-negative numbers") from exc
            if (not gains or gains != tuple(sorted(set(gains)))
                    or any(not math.isfinite(value) or value < 0 for value in gains)):
                raise DatasetValidationError("gains_db must be sorted, unique, finite and non-negative")
            object.__setattr__(self, "gains_db", gains)
        if self.integration_samples < 1 or self.render_scale not in (1, 2):
            raise DatasetValidationError("integration_samples must be positive and render_scale must be 1 or 2")

    @property
    def gain_values(self):
        return self.gains_db if self.gains_db is not None else (float(self.gain_db),)

    def capture_key(self, power_percent, exposure_us, eye, gain_db=None):
        try:
            gain = float(self.gain_db if gain_db is None else gain_db)
        except (TypeError, ValueError, OverflowError) as exc:
            raise DatasetValidationError("gain_db must be a declared finite number") from exc
        if gain not in self.gain_values:
            raise DatasetValidationError("gain_db is outside the declared schedule")
        if self.gains_db is None:
            return (int(power_percent), int(exposure_us), eye)
        else:
            return (int(power_percent), int(exposure_us), gain, eye)

    @property
    def pair_count(self) -> int:
        return len(self.exposures_us)*len(self.light_levels_percent)*len(self.gain_values)

    @property
    def array_count(self) -> int:
        return self.pair_count * len(SUPPORTED_EYES)

    def to_json(self) -> dict[str, Any]:
        schedule = {
            "width": self.width,
            "height": self.height,
            "dtype": "uint16",
            "encoding": "synthetic_rggb16le",
            "cfa_pattern": "RGGB",
            "cfa_origin": "top_left_R",
            "byte_order": "little_endian",
            "exposures_us": list(self.exposures_us),
            "light_levels_percent": list(self.light_levels_percent),
            "gain_db": float(self.gain_db),
            "integration_samples": self.integration_samples,
            "render_scale": self.render_scale,
            "pairs_per_scene": self.pair_count,
            "arrays_per_scene": self.array_count,
        }
        if self.gains_db is not None:
            schedule["gains_db"] = list(self.gains_db)
        return schedule


def spec_from_schedule(schedule):
    return DatasetSpec(
        width=int(schedule["width"]), height=int(schedule["height"]),
        exposures_us=tuple(schedule["exposures_us"]),
        light_levels_percent=tuple(schedule["light_levels_percent"]),
        gain_db=float(schedule["gain_db"]),
        integration_samples=int(schedule.get("integration_samples", 8)),
        render_scale=int(schedule.get("render_scale", 2)),
        gains_db=tuple(schedule["gains_db"]) if "gains_db" in schedule else None)


def _record_capture_key(spec, item):
    if spec.gains_db is not None and item.get("gain_db") is None:
        raise DatasetValidationError("capture record is missing scheduled gain_db")
    return spec.capture_key(item["power_percent"], item["exposure_us"], item["eye"], item.get("gain_db"))


def utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: os.PathLike[str] | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pose_sha256(pose: Mapping[str, Any]) -> str:
    """Hash a canonical pose, making ordering and float spelling deterministic."""
    return sha256_bytes(canonical_json(canonical_pose(pose)))


def canonical_pose(pose: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    try:
        location = pose["location"]
        rotation = pose["rotation"]
    except (KeyError, TypeError) as exc:
        raise DatasetValidationError("pose requires location and rotation objects") from exc
    def vector(source: Mapping[str, Any], names: Sequence[str], label: str) -> dict[str, float]:
        result = {}
        for name in names:
            if name not in source:
                raise DatasetValidationError(f"pose.{label} missing {name}")
            value = float(source[name])
            if not math.isfinite(value):
                raise DatasetValidationError(f"pose.{label}.{name} must be finite")
            result[name] = round(value, 9)
        return result
    return {"location": vector(location, ("x", "y", "z"), "location"),
            "rotation": vector(rotation, ("pitch", "yaw", "roll"), "rotation")}


def _portable_relative_path(value: str, label: str = "path") -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise DatasetValidationError(f"{label} must be a non-empty portable relative path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in value.split("/")):
        raise DatasetValidationError(f"{label} must not escape its dataset root")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise DatasetValidationError(f"{label} contains a control character")
    return value


def _atomic_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _atomic_json(path: Path, value: Any) -> None:
    _atomic_bytes(path, canonical_json(value) + b"\n")


def _atomic_npy(path: Path, array: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".npy", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            np.save(stream, array, allow_pickle=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _array_contract(array: np.ndarray, spec: DatasetSpec) -> np.ndarray:
    value = np.asarray(array)
    if value.dtype != np.dtype("<u2") or value.shape != (spec.height, spec.width):
        raise DatasetValidationError(
            f"array must be little-endian uint16 with shape {(spec.height, spec.width)}, "
            f"got dtype={value.dtype} shape={value.shape}")
    return np.ascontiguousarray(value)


def _power_folder(power_percent: int) -> str:
    return f"P{int(power_percent) / 100:.2f}"


def _capture_stem(scene_id, power_percent, exposure_us, eye, gain_db=None):
    prefix = f"{scene_id}_{_power_folder(power_percent)}_E{int(exposure_us):06d}"
    if gain_db is None:
        return f"{prefix}_{eye}"
    else:
        gain = float(gain_db)
        token = f"{gain:05.2f}" if gain == round(gain, 2) else str(gain)
        return f"{prefix}_G{token}_R001_{eye}"


def default_manifest(*, dataset_id: str = "clid-sim-static-v1", spec: DatasetSpec | None = None,
                     environments: Iterable[EnvironmentSpec] | None = None,
                     calibration: Mapping[str, Any] | None = None) -> dict[str, Any]:
    spec = spec or DatasetSpec()
    envs = list(environments or (EnvironmentSpec.from_id(name) for name in DEFAULT_ENVIRONMENT_IDS))
    now = utc_now()
    return {
        "schema_version": FORMAT_VERSION,
        "format": FORMAT_ID,
        "document_type": "clid_sim_static_dataset",
        "dataset_id": dataset_id,
        "state": "in_progress",
        "capture_phase": "new",
        "phase_history": [],
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
        "schedule": spec.to_json(),
        "provenance": {
            "pixel_provenance": "renderer_scene_color_hdr_then_rggb_sample",
            "native_sensor_raw": False,
            "official_clid_format": False,
            "statement": "Renderer-derived synthetic Bayer; not native camera RAW or an official CLID format.",
            "auxiliary_sensors": [],
        },
        "calibration": dict(calibration or {"state": "not_embedded", "source": None}),
        "environments": [dataclasses.asdict(item) for item in envs],
        "scenes": [],
    }


def validate_manifest(manifest: Mapping[str, Any]) -> dict[str, Any]:
    required = {"schema_version", "format", "document_type", "dataset_id", "state", "schedule",
                "provenance", "calibration", "environments", "scenes"}
    missing = sorted(required - set(manifest))
    if missing:
        raise DatasetValidationError(f"manifest missing fields: {', '.join(missing)}")
    if manifest["schema_version"] != FORMAT_VERSION or manifest["format"] != FORMAT_ID:
        raise DatasetValidationError("unsupported simulation dataset format")
    if manifest["document_type"] != "clid_sim_static_dataset":
        raise DatasetValidationError("manifest document_type is not clid_sim_static_dataset")
    if manifest["state"] not in ("in_progress", "complete", "failed"):
        raise DatasetValidationError("manifest state is invalid")
    if manifest.get("capture_phase", "new") not in (
            "new", "pilot_in_progress", "pilot_complete", "qa_in_progress",
            "qa_complete", "production_in_progress", "production_complete"):
        raise DatasetValidationError("manifest capture_phase is invalid")
    schedule = manifest["schedule"]
    for field in ("width", "height", "dtype", "encoding", "cfa_pattern", "exposures_us",
                  "light_levels_percent", "gain_db", "pairs_per_scene", "arrays_per_scene"):
        if field not in schedule:
            raise DatasetValidationError(f"schedule missing {field}")
    spec = spec_from_schedule(schedule)
    if (schedule["pairs_per_scene"] != spec.pair_count
            or schedule["arrays_per_scene"] != spec.array_count):
        raise DatasetValidationError("schedule pair/array counts do not match its dimensions")
    if not isinstance(manifest["environments"], list) or not manifest["environments"]:
        raise DatasetValidationError("manifest requires environments")
    env_ids = [item.get("environment_id") for item in manifest["environments"]]
    if len(env_ids) != len(set(env_ids)):
        raise DatasetValidationError("environment ids must be unique")
    scene_ids = [item.get("scene_id") for item in manifest["scenes"]]
    if len(scene_ids) != len(set(scene_ids)):
        raise DatasetValidationError("scene ids must be unique")
    if "native_sensor_raw" not in manifest["provenance"] or manifest["provenance"]["native_sensor_raw"] is not False:
        raise DatasetValidationError("simulation provenance must state native_sensor_raw=false")
    return dict(manifest)


@dataclasses.dataclass(frozen=True)
class PoseBounds:
    min_x: float = -10.0
    max_x: float = 10.0
    min_y: float = -10.0
    max_y: float = 10.0
    z: float = 1.0

    def __post_init__(self):
        if not (self.min_x < self.max_x and self.min_y < self.max_y):
            raise DatasetValidationError("pose bounds must have positive area")


def deterministic_pose_plan(environment_id: str, count: int, *, seed: int = 0,
                            bounds: PoseBounds | None = None,
                            validator: Callable[[Mapping[str, Any]], bool] | None = None,
                            min_separation_m: float = 0.75) -> list[dict[str, Any]]:
    """Generate stable, well-spaced candidate poses for a map.

    The capture runner can pass a validator backed by Unreal floor/clearance
    traces.  Candidate generation itself is deterministic and does not require
    an Unreal process, which makes plans reproducible and testable.
    """
    if not isinstance(count, int) or count < 0:
        raise DatasetValidationError("pose count must be a non-negative integer")
    if min_separation_m < 0 or not math.isfinite(min_separation_m):
        raise DatasetValidationError("min_separation_m must be finite and non-negative")
    bounds = bounds or PoseBounds()
    rng = random.Random(f"{environment_id}:{int(seed)}")
    accepted: list[dict[str, Any]] = []
    attempts = max(100, count * 100)
    for _ in range(attempts):
        if len(accepted) >= count:
            break
        candidate = {
            "location": {
                "x": bounds.min_x + rng.random() * (bounds.max_x - bounds.min_x),
                "y": bounds.min_y + rng.random() * (bounds.max_y - bounds.min_y),
                "z": bounds.z,
            },
            "rotation": {"pitch": 0.0, "yaw": rng.uniform(-180.0, 180.0), "roll": 0.0},
        }
        candidate = canonical_pose(candidate)
        if validator is not None and not validator(candidate):
            continue
        if any(math.dist((candidate["location"]["x"], candidate["location"]["y"]),
                         (other["pose"]["location"]["x"], other["pose"]["location"]["y"])) < min_separation_m
               for other in accepted):
            continue
        index = len(accepted)
        accepted.append({"scene_id": f"scene-{index:06d}", "environment_id": environment_id,
                         "pose": candidate, "pose_sha256": pose_sha256(candidate),
                         "seed": int(seed)})
    if len(accepted) != count:
        raise DatasetValidationError(
            f"could only place {len(accepted)} of {count} poses for {environment_id}; "
            "expand bounds or reduce minimum separation")
    return accepted


class DatasetWriter:
    """Atomic scene writer used by the capture orchestrator."""

    def __init__(self, root: os.PathLike[str] | str, *, spec: DatasetSpec | None = None,
                 manifest: Mapping[str, Any] | None = None, reconcile: bool = True):
        self.root = Path(root)
        self.spec = spec or DatasetSpec()
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root / MANIFEST_NAME
        if self.manifest_path.exists():
            self.manifest = validate_manifest(json.loads(self.manifest_path.read_text()))
            if self.manifest["schedule"] != self.spec.to_json():
                raise DatasetValidationError("existing manifest does not match writer spec")
        else:
            self.manifest = validate_manifest(manifest or default_manifest(spec=self.spec))
            _atomic_json(self.manifest_path, self.manifest)
        if reconcile:
            self.reconcile_scenes()

    def _write_manifest(self) -> None:
        self.manifest["updated_at"] = utc_now()
        _atomic_json(self.manifest_path, self.manifest)

    def reconcile_scenes(self, *, strict=False) -> dict[str, Any]:
        """Make the live index exactly match valid authoritative final directories."""
        previous = {(item.get("environment_id"), item.get("scene_id")): item
                    for item in self.manifest.get("scenes", [])}
        indexed: dict[tuple[Any, Any], dict[str, Any]] = {}
        errors = []
        environments = {item["environment_id"]: item for item in self.manifest["environments"]}
        if strict:
            for key, item in previous.items():
                environment = environments.get(key[0])
                expected_path = f"{key[0]}/{key[1]}"
                if (environment is None or item.get("path") != expected_path
                        or item.get("state") != "complete"
                        or item.get("map_path") != environment.get("map_path")):
                    errors.append(f"{expected_path}: root scene identity/map/state mismatch")
        for environment in self.manifest["environments"]:
            env_id = environment["environment_id"]
            env_root = self.root / env_id
            if not env_root.is_dir() or env_root.is_symlink():
                if strict and env_root.is_symlink():
                    errors.append(f"{env_root}: environment directory is a symlink")
                continue
            for scene_root in sorted(env_root.iterdir()):
                if (not scene_root.is_dir() or scene_root.is_symlink()
                        or scene_root.name.startswith(".")):
                    if strict and scene_root.is_symlink() and not scene_root.name.startswith("."):
                        errors.append(f"{scene_root}: scene directory is a symlink")
                    continue
                manifest_path = scene_root / SCENE_MANIFEST_NAME
                if not manifest_path.is_file():
                    if strict:
                        errors.append(f"{scene_root}: missing {SCENE_MANIFEST_NAME}")
                    continue
                try:
                    record = json.loads(manifest_path.read_text())
                    if not isinstance(record, Mapping):
                        raise DatasetValidationError("scene manifest must be an object")
                    result = audit_scene(scene_root, self.spec, strict=False)
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    if strict:
                        errors.append(f"{scene_root}: {exc}")
                    continue
                key = (record.get("environment_id"), record.get("scene_id"))
                if (key != (env_id, scene_root.name) or record.get("state") != "complete"
                        or record.get("map_path") != environment.get("map_path")
                        or result.get("state") != "complete"):
                    if strict:
                        details = "; ".join(result.get("errors", [])) or "scene identity/map/state mismatch"
                        errors.append(f"{scene_root}: {details}")
                    continue
                entry = {"scene_id": scene_root.name, "environment_id": env_id,
                         "path": f"{env_id}/{scene_root.name}",
                         "map_path": record.get("map_path"),
                         "pose_sha256": record.get("pose_sha256"), "state": "complete",
                         "array_count": self.spec.array_count,
                         "pair_count": self.spec.pair_count}
                indexed[key] = entry
        if strict:
            for env_id, scene_id in sorted(set(previous) - set(indexed)):
                errors.append(f"{env_id}/{scene_id}: indexed completed scene is missing or invalid")
            if errors:
                raise DatasetValidationError("resume validation failed: " + "; ".join(errors))
        changed = indexed != previous
        if changed:
            self.manifest["scenes"] = sorted(indexed.values(),
                                              key=lambda item: (item["environment_id"], item["scene_id"]))
            self._write_manifest()
        return {"reconciled": changed, "scene_count": len(indexed)}

    def scene_path(self, environment_id: str, scene_id: str) -> Path:
        _portable_relative_path(environment_id, "environment_id")
        _portable_relative_path(scene_id, "scene_id")
        return self.root / environment_id / scene_id

    def begin_scene(self, *, environment_id: str, scene_id: str, pose: Mapping[str, Any],
                    map_path: str | None = None,
                    interior_evidence: Mapping[str, Any] | None = None) -> "SceneWriter":
        if not any(item["environment_id"] == environment_id for item in self.manifest["environments"]):
            raise DatasetValidationError(f"environment is not in manifest: {environment_id}")
        final = self.scene_path(environment_id, scene_id)
        if final.exists():
            existing = final / SCENE_MANIFEST_NAME
            if existing.exists() and json.loads(existing.read_text()).get("state") == "complete":
                raise DatasetValidationError(f"scene already complete: {environment_id}/{scene_id}")
            raise DatasetValidationError(f"scene path already exists: {final}")
        temporary = final.with_name(f".{scene_id}.in_progress")
        if temporary.exists():
            return SceneWriter(self, temporary, environment_id, scene_id, pose, map_path,
                               resume=True, interior_evidence=interior_evidence)
        temporary.mkdir(parents=True)
        record = {
            "schema_version": FORMAT_VERSION, "format": FORMAT_ID,
            "document_type": "clid_sim_scene", "state": "in_progress",
            "environment_id": environment_id, "map_path": map_path,
            "scene_id": scene_id, "created_at": utc_now(), "completed_at": None,
            "pose": canonical_pose(pose), "pose_sha256": pose_sha256(pose),
            # This marker is opt-in so existing captures remain readable but
            # are visibly legacy/unverified after the interior gate lands.
            "interior_evidence_required": interior_evidence is not None,
            "interior_evidence": dict(interior_evidence) if interior_evidence is not None else None,
            "schedule": self.manifest["schedule"], "captures": [],
        }
        _atomic_json(temporary / SCENE_MANIFEST_NAME, record)
        return SceneWriter(self, temporary, environment_id, scene_id, pose, map_path,
                           resume=False, interior_evidence=interior_evidence)

    def audit(self, *, strict: bool = False) -> dict[str, Any]:
        result = audit_dataset(self.root, strict=strict)
        _atomic_json(self.root / AUDIT_NAME, result)
        return result

    def finalize_dataset(self) -> dict[str, Any]:
        """Mark the dataset complete only after all environment quotas pass."""
        result = audit_dataset(self.root, strict=True, require_targets=True)
        self.manifest["state"] = "complete"
        self.manifest["completed_at"] = utc_now()
        self.manifest["audit"] = result
        self._write_manifest()
        _atomic_json(self.root / AUDIT_NAME, result)
        return result


class SceneWriter:
    def __init__(self, dataset: DatasetWriter, path: Path, environment_id: str, scene_id: str,
                 pose: Mapping[str, Any], map_path: str | None, resume: bool,
                 interior_evidence: Mapping[str, Any] | None = None):
        self.dataset, self.path = dataset, path
        self.environment_id, self.scene_id = environment_id, scene_id
        self.manifest_path = path / SCENE_MANIFEST_NAME
        self.record = json.loads(self.manifest_path.read_text())
        if resume and map_path is None:
            raise DatasetValidationError("resume requires the authoritative map path")
        if (self.record.get("environment_id") != environment_id or
                self.record.get("scene_id") != scene_id or
                map_path is not None and self.record.get("map_path") != map_path or
                self.record.get("schedule") != self.dataset.manifest.get("schedule")):
            raise DatasetValidationError("resume scene environment/identity/map/schedule mismatch")
        if self.record["pose_sha256"] != pose_sha256(pose):
            raise DatasetValidationError("resume pose does not match existing scene")
        if interior_evidence is not None:
            existing_evidence = self.record.get("interior_evidence")
            if self.record.get("interior_evidence_required") is True:
                if existing_evidence != dict(interior_evidence):
                    raise DatasetValidationError("resume interior evidence does not match existing scene")
            elif resume:
                # An interrupted pre-gate scene may be safely upgraded only
                # while it is still in progress and the new runtime sampler
                # supplies fresh evidence for the same pose. Completed legacy
                # scenes are never rewritten or retroactively certified.
                self.record["interior_evidence_required"] = True
                self.record["interior_evidence"] = dict(interior_evidence)
                _atomic_json(self.manifest_path, self.record)
        self._captures = {_record_capture_key(self.dataset.spec, item): item
                          for item in self.record.get("captures", [])}
        if len(self._captures) != len(self.record.get("captures", [])):
            raise DatasetValidationError("resume contains duplicate capture coordinates")

    def has_capture(self, *, power_percent, exposure_us, eye, gain_db=None):
        return self.dataset.spec.capture_key(power_percent, exposure_us, eye, gain_db) in self._captures

    def write_array(self, *, power_percent: int, exposure_us: int, eye: str,
                    array: np.ndarray, metadata: Mapping[str, Any] | None = None,
                    transaction_identity: str | int | None = None, gain_db=None) -> Path:
        if power_percent not in self.dataset.spec.light_levels_percent:
            raise DatasetValidationError("power_percent is outside the declared schedule")
        if exposure_us not in self.dataset.spec.exposures_us:
            raise DatasetValidationError("exposure_us is outside the declared schedule")
        if eye not in SUPPORTED_EYES:
            raise DatasetValidationError("eye must be left or right")
        gain = float(self.dataset.spec.gain_db if gain_db is None else gain_db)
        key = self.dataset.spec.capture_key(power_percent, exposure_us, eye, gain)
        if key in self._captures:
            raise DatasetValidationError(f"duplicate capture coordinate: {key}")
        value = _array_contract(array, self.dataset.spec)
        relative = f"{_power_folder(power_percent)}/{_capture_stem(self.scene_id, power_percent, exposure_us, eye, gain if self.dataset.spec.gains_db is not None else None)}.npy"
        path = self.path / relative
        if path.exists() or path.is_symlink():
            if not path.is_file() or path.is_symlink():
                raise DatasetValidationError(f"unindexed array path is not a regular file: {relative}")
            try:
                orphan = np.load(path, allow_pickle=False)
            except (OSError, ValueError, EOFError) as exc:
                raise DatasetValidationError(f"invalid unindexed array: {relative}") from exc
            if orphan.dtype != value.dtype or orphan.shape != value.shape or not np.array_equal(orphan, value):
                raise DatasetValidationError(f"unindexed array conflicts with requested pixels: {relative}")
        else:
            _atomic_npy(path, value)
        digest = sha256_file(path)
        sidecar = {
            "schema_version": FORMAT_VERSION, "format": FORMAT_ID,
            "document_type": "clid_sim_array", "path": relative,
            "sha256": digest, "size_bytes": path.stat().st_size,
            "shape": [self.dataset.spec.height, self.dataset.spec.width],
            "dtype": "uint16", "cfa_pattern": "RGGB", "cfa_origin": "top_left_R",
            "environment_id": self.environment_id, "scene_id": self.scene_id,
            "eye": eye, "power_percent": int(power_percent), "exposure_us": int(exposure_us),
            "gain_db": gain,
            "transaction_identity": transaction_identity,
            "native_sensor_raw": False,
            "provenance": "renderer_scene_color_hdr_then_rggb_sample",
            "metadata": dict(metadata or {}),
        }
        sidecar_path = Path(f"{path}.json")
        if sidecar_path.exists() or sidecar_path.is_symlink():
            if sidecar_path.is_symlink() or not sidecar_path.is_file():
                raise DatasetValidationError(f"unindexed sidecar is not a regular file: {relative}")
            if canonical_json(json.loads(sidecar_path.read_text())) != canonical_json(sidecar):
                raise DatasetValidationError(f"unindexed sidecar conflicts with requested metadata: {relative}")
        else:
            _atomic_json(sidecar_path, sidecar)
        record = {"eye": eye, "power_percent": int(power_percent), "exposure_us": int(exposure_us),
                  "path": relative, "sidecar": f"{relative}.json", "sha256": digest,
                  "size_bytes": path.stat().st_size,
                  "transaction_identity": transaction_identity}
        if self.dataset.spec.gains_db is not None:
            record["gain_db"] = gain
        self.record["captures"].append(record)
        self._captures[key] = record
        _atomic_json(self.manifest_path, self.record)
        return path

    def complete(self) -> Path:
        expected = self.dataset.spec.array_count
        if len(self._captures) != expected:
            raise DatasetValidationError(f"scene requires {expected} arrays, found {len(self._captures)}")
        final = self.dataset.scene_path(self.environment_id, self.scene_id)
        if final.exists():
            existing_manifest = final / SCENE_MANIFEST_NAME
            if not existing_manifest.is_file():
                raise DatasetValidationError(f"cannot finalize over existing scene: {final}")
            existing = json.loads(existing_manifest.read_text())
            if existing.get("state") != "complete" or audit_scene(final, self.dataset.spec, strict=False).get("state") != "complete":
                raise DatasetValidationError(f"cannot finalize over invalid existing scene: {final}")
            if self.path != final and self.path.exists():
                shutil.rmtree(self.path)
            self.dataset.reconcile_scenes()
            return final
        expected_environment = next((item for item in self.dataset.manifest["environments"]
                                     if item.get("environment_id") == self.environment_id), None)
        if expected_environment is None or self.record.get("map_path") != expected_environment.get("map_path"):
            raise DatasetValidationError("scene map identity does not match the dataset environment")
        result = audit_scene(self.path, self.dataset.spec, strict=True, allow_in_progress=True)
        self.record["state"] = "complete"
        self.record["completed_at"] = utc_now()
        self.record["audit"] = result
        _atomic_json(self.manifest_path, self.record)
        os.replace(self.path, final)
        entry = {"scene_id": self.scene_id, "environment_id": self.environment_id,
                 "path": f"{self.environment_id}/{self.scene_id}",
                 "map_path": self.record.get("map_path"),
                 "pose_sha256": self.record["pose_sha256"], "state": "complete",
                 "array_count": expected, "pair_count": self.dataset.spec.pair_count}
        self.dataset.manifest["scenes"] = [item for item in self.dataset.manifest["scenes"]
                                             if not (item.get("scene_id") == self.scene_id and item.get("environment_id") == self.environment_id)]
        self.dataset.manifest["scenes"].append(entry)
        self.dataset.manifest["scenes"].sort(key=lambda item: (item["environment_id"], item["scene_id"]))
        self.dataset._write_manifest()
        return final

    def update_metadata(self, **fields: Any) -> None:
        """Atomically extend scene metadata while retaining resume safety."""
        self.record.update(fields)
        _atomic_json(self.manifest_path, self.record)


def audit_scene(scene_path: os.PathLike[str] | str, spec: DatasetSpec, *, strict: bool = False,
                allow_in_progress: bool = False) -> dict[str, Any]:
    root = Path(scene_path)
    errors: list[str] = []
    manifest_path = root / SCENE_MANIFEST_NAME
    if not manifest_path.exists():
        errors.append("missing scene.json")
        result = {"state": "failed", "errors": errors, "array_count": 0, "pair_count": 0}
        if strict: raise DatasetValidationError("; ".join(errors))
        return result
    record = json.loads(manifest_path.read_text())
    if record.get("schema_version") != FORMAT_VERSION or record.get("format") != FORMAT_ID:
        errors.append("scene schema/format mismatch")
    if record.get("document_type") != "clid_sim_scene":
        errors.append("scene document_type mismatch")
    path_scene_id = root.name
    if path_scene_id.startswith(".") and path_scene_id.endswith(".in_progress"):
        path_scene_id = path_scene_id[1:-len(".in_progress")]
    if record.get("scene_id") != path_scene_id or record.get("environment_id") != root.parent.name:
        errors.append("scene identity/path mismatch")
    if record.get("schedule") != spec.to_json():
        errors.append("scene schedule mismatch")
    interior_state = "legacy_unverified"
    if record.get("interior_evidence_required") is True:
        interior_state = "required"
        evidence = record.get("interior_evidence")
        if not isinstance(evidence, Mapping):
            errors.append("missing required interior evidence")
        else:
            if evidence.get("contract") != "spear.interior_pose_acceptance.v1":
                errors.append("interior evidence contract mismatch")
            if evidence.get("accepted") is not True:
                errors.append("interior evidence is not accepted")
            ceiling = evidence.get("ceiling")
            horizontal = evidence.get("horizontal")
            floor = evidence.get("floor")
            if (not isinstance(ceiling, Mapping) or ceiling.get("hit") is not True
                    or not isinstance(ceiling.get("distance_cm"), (int, float))
                    or float(ceiling["distance_cm"]) < 20.0
                    or float(ceiling["distance_cm"]) > 1200.0):
                errors.append("interior evidence ceiling check is invalid")
            if (not isinstance(horizontal, Mapping)
                    or horizontal.get("clearance_ok") is not True
                    or horizontal.get("enclosure_ok") is not True
                    or int(horizontal.get("hit_count", 0)) < 2):
                errors.append("interior evidence horizontal enclosure check is invalid")
            if not isinstance(floor, Mapping) or not isinstance(floor.get("normal_z"), (int, float)):
                errors.append("interior evidence floor record is invalid")
    if record.get("pose_source") == "recorded_paths_deterministic_selection":
        provenance = record.get("pose_provenance")
        if (not isinstance(provenance, Mapping) or not provenance.get("completion_key")
                or provenance.get("environment_id") != record.get("environment_id")
                or provenance.get("map_path") != record.get("map_path")
                or not provenance.get("route_id")):
            errors.append("recorded-path qualified pose provenance is missing")
        sampling = record.get("sampling")
        if not isinstance(sampling, Mapping):
            errors.append("recorded-path sampling evidence is missing")
        else:
            for power in spec.light_levels_percent:
                power_record = sampling.get(str(power))
                records = power_record.get("records") if isinstance(power_record, Mapping) else None
                if not isinstance(records, list) or len(records) != spec.integration_samples:
                    errors.append(f"recorded-path sampling records missing at power {power}")
                    continue
                for sample in records:
                    if (not isinstance(sample, Mapping) or not isinstance(sample.get("rig_pose"), Mapping)
                            or not isinstance(sample.get("actual_eye_transforms"), Mapping)
                            or not isinstance(sample.get("actual_light_transform"), Mapping)
                            or not isinstance(sample.get("transform_deltas"), Mapping)
                            or not isinstance(sample.get("light_transform_delta"), Mapping)):
                        errors.append(f"recorded-path requested/observed pose evidence missing at power {power}")
                        break
    captures = record.get("captures", [])
    seen = set()
    for item in captures:
        try:
            key = _record_capture_key(spec, item)
            if key in seen: errors.append(f"duplicate coordinate: {key}")
            seen.add(key)
            relative = _portable_relative_path(item["path"], "capture.path")
            path = root / relative
            if not path.is_file(): errors.append(f"missing array: {relative}"); continue
            if sha256_file(path) != item.get("sha256"): errors.append(f"hash mismatch: {relative}")
            value = np.load(path, mmap_mode="r", allow_pickle=False)
            if value.dtype != np.dtype("<u2") or value.shape != (spec.height, spec.width):
                errors.append(f"array contract mismatch: {relative}")
            sidecar = root / _portable_relative_path(item["sidecar"], "capture.sidecar")
            if not sidecar.is_file(): errors.append(f"missing sidecar: {item['sidecar']}")
            else:
                side = json.loads(sidecar.read_text())
                if side.get("sha256") != item.get("sha256"): errors.append(f"sidecar hash mismatch: {relative}")
                if side.get("native_sensor_raw") is not False: errors.append(f"untruthful provenance: {relative}")
                for field, expected_value in (("schema_version", FORMAT_VERSION), ("format", FORMAT_ID),
                                               ("document_type", "clid_sim_array"),
                                               ("environment_id", record.get("environment_id")),
                                               ("scene_id", record.get("scene_id")),
                                               ("eye", item.get("eye")),
                                               ("power_percent", int(item["power_percent"])),
                                               ("exposure_us", int(item["exposure_us"])),
                                               ("gain_db", float(item.get("gain_db", spec.gain_db)))):
                    if side.get(field) != expected_value:
                        errors.append(f"sidecar {field} mismatch: {relative}")
        except (KeyError, ValueError, OSError, json.JSONDecodeError) as exc:
            errors.append(f"invalid capture record: {exc}")
    expected = spec.array_count
    expected_keys = {spec.capture_key(power, exposure, eye, gain) for power in spec.light_levels_percent
                     for exposure in spec.exposures_us for gain in spec.gain_values for eye in SUPPORTED_EYES}
    missing_keys = sorted(expected_keys - seen)
    if missing_keys:
        errors.append(f"missing schedule coordinates: {missing_keys[:3]}" + (" ..." if len(missing_keys) > 3 else ""))
    if len(captures) != expected: errors.append(f"expected {expected} arrays, found {len(captures)}")
    pairs = set()
    by_pair = {}
    for item in captures:
        try:
            key = _record_capture_key(spec, item)
        except (KeyError, TypeError, ValueError):
            continue
        pair = key[:-1]
        pairs.add(pair)
        if item.get("eye") in SUPPORTED_EYES:
            by_pair.setdefault(pair, {})[item["eye"]] = item
    if len(pairs) != spec.pair_count: errors.append(f"expected {spec.pair_count} stereo pairs, found {len(pairs)}")
    for coordinate, eyes in by_pair.items():
        left_id = eyes.get("left", {}).get("transaction_identity")
        right_id = eyes.get("right", {}).get("transaction_identity")
        if not isinstance(left_id, (str, int)) or left_id in ("", 0):
            errors.append(f"missing left stereo transaction identity: {coordinate}")
        if not isinstance(right_id, (str, int)) or right_id in ("", 0):
            errors.append(f"missing right stereo transaction identity: {coordinate}")
        if left_id != right_id:
            errors.append(f"stereo transaction mismatch: {coordinate}")
    if record.get("parent_checkpoint_contract") is not None:
        from clid_parent_checkpoint import audit_parent_checkpoints
        errors.extend(audit_parent_checkpoints(root, record, spec))
    state_valid = record.get("state") == "complete" or (allow_in_progress and record.get("state") == "in_progress")
    result = {"state": "complete" if not errors and state_valid else "failed",
              "errors": errors, "array_count": len(captures), "pair_count": len(pairs),
              "interior_evidence_state": interior_state,
              "scene_id": record.get("scene_id"), "environment_id": record.get("environment_id")}
    if strict and errors:
        raise DatasetValidationError("; ".join(errors))
    return result


def index_scenes(root: os.PathLike[str] | str, *, include_in_progress: bool = False) -> dict[str, dict[str, Any]]:
    """Return the manifest scene index keyed by ``environment_id/scene_id``."""
    root = Path(root)
    manifest = validate_manifest(json.loads((root / MANIFEST_NAME).read_text()))
    result = {}
    for scene in manifest["scenes"]:
        if include_in_progress or scene.get("state") == "complete":
            key = f"{scene['environment_id']}/{scene['scene_id']}"
            result[key] = dict(scene)
    return result


def discover_in_progress(root: os.PathLike[str] | str) -> list[Path]:
    """List resumable temporary scene directories without following symlinks."""
    root = Path(root)
    if not root.is_dir():
        return []
    return sorted(path for path in root.glob("*/.scene-*.in_progress")
                  if path.is_dir() and not path.is_symlink())


def _quarantine_summary(root: Path) -> list[dict[str, Any]]:
    """Summarize explicitly named root quarantine trees without indexing them."""
    summaries = []
    for quarantine in sorted(root.iterdir() if root.is_dir() else []):
        if not quarantine.is_dir() or quarantine.is_symlink() or not quarantine.name.startswith("_quarantine_"):
            continue
        files = [path for path in quarantine.rglob("*") if path.is_file() and not path.is_symlink()]
        scene_count = sum(1 for path in quarantine.glob("*/*")
                          if path.is_dir() and not path.is_symlink() and "-scene-" in path.name)
        summaries.append({"path": quarantine.name, "scene_count": scene_count,
                          "file_count": len(files),
                          "bytes": sum(path.stat().st_size for path in files)})
    return summaries


def audit_dataset(root: os.PathLike[str] | str, *, strict: bool = False,
                  require_targets: bool = False) -> dict[str, Any]:
    root = Path(root)
    errors: list[str] = []
    try:
        manifest = validate_manifest(json.loads((root / MANIFEST_NAME).read_text()))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"format": FORMAT_ID, "state": "failed", "errors": [str(exc)], "scene_count": 0, "array_count": 0}
        if strict: raise DatasetValidationError(str(exc)) from exc
        return result
    schedule = manifest["schedule"]
    spec = spec_from_schedule(schedule)
    records = []
    legacy_unverified_scene_count = 0
    interior_evidence_scene_count = 0
    for item in manifest["scenes"]:
        if item.get("state") != "complete":
            errors.append(f"root scene is not complete: {item.get('environment_id')}/{item.get('scene_id')}")
        try:
            scene_path_value = _portable_relative_path(item["path"], "scene.path")
        except DatasetValidationError as exc:
            errors.append(str(exc))
            continue
        scene_path = root / scene_path_value
        expected_environment = next((env for env in manifest["environments"]
                                     if env.get("environment_id") == item.get("environment_id")), None)
        if (expected_environment is None or
                scene_path_value != f"{item.get('environment_id')}/{item.get('scene_id')}" or
                item.get("map_path") != expected_environment.get("map_path")):
            errors.append(f"root scene identity/map mismatch: {item.get('environment_id')}/{item.get('scene_id')}")
        result = audit_scene(scene_path, spec)
        try:
            scene_record = json.loads((scene_path / SCENE_MANIFEST_NAME).read_text())
            if scene_record.get("map_path") != expected_environment.get("map_path"):
                errors.append(f"scene map mismatch: {item.get('environment_id')}/{item.get('scene_id')}")
        except (OSError, ValueError, json.JSONDecodeError):
            errors.append(f"scene manifest unreadable: {item.get('environment_id')}/{item.get('scene_id')}")
        records.append(result)
        if result.get("interior_evidence_state") == "legacy_unverified":
            legacy_unverified_scene_count += 1
        elif result.get("interior_evidence_state") == "required":
            interior_evidence_scene_count += 1
        if result["state"] != "complete": errors.extend(f"{item.get('scene_id')}: {error}" for error in result["errors"])
    expected_scene_ids = {(item["environment_id"], item["scene_id"]) for item in manifest["scenes"]}
    actual = {(env.name, scene.name) for env in root.iterdir()
              if env.is_dir() and not env.name.startswith(".")
              and not env.name.startswith("_quarantine_")
              and env.name not in ("pose_selection", "qa_review")
              for scene in env.iterdir() if scene.is_dir() and not scene.name.startswith(".")}
    undeclared = sorted(actual - expected_scene_ids)
    if undeclared: errors.extend(f"undeclared scene: {env}/{scene}" for env, scene in undeclared)
    result = {"schema_version": FORMAT_VERSION, "format": FORMAT_ID,
              "state": "complete" if not errors else "failed", "errors": errors,
              "scene_count": len(records), "complete_scene_count": sum(item["state"] == "complete" for item in records),
              "array_count": sum(item["array_count"] for item in records),
              "pair_count": sum(item["pair_count"] for item in records),
              "interior_evidence_scene_count": interior_evidence_scene_count,
              "legacy_unverified_scene_count": legacy_unverified_scene_count,
              "quarantine": _quarantine_summary(root),
              "environment_counts": {environment["environment_id"]: sum(
                  item["environment_id"] == environment["environment_id"] and item["state"] == "complete"
                  for item in records) for environment in manifest["environments"]},
              "checked_at": utc_now()}
    if require_targets:
        for environment in manifest["environments"]:
            actual_count = result["environment_counts"].get(environment["environment_id"], 0)
            target_count = int(environment["target_scene_count"])
            if actual_count != target_count:
                result["errors"].append(
                    f"{environment['environment_id']}: expected {target_count} complete scenes, found {actual_count}")
        if result["errors"]:
            result["state"] = "failed"
    if strict and errors: raise DatasetValidationError("; ".join(errors))
    if strict and result["errors"]: raise DatasetValidationError("; ".join(result["errors"]))
    return result


__all__ = [
    "AUDIT_NAME", "DatasetSpec", "DatasetValidationError", "DatasetWriter", "ENVIRONMENTS",
    "EnvironmentSpec", "FORMAT_ID", "FORMAT_VERSION", "MANIFEST_NAME", "PoseBounds",
    "audit_dataset", "audit_scene", "canonical_pose", "default_manifest", "deterministic_pose_plan",
    "discover_in_progress", "index_scenes", "pose_sha256", "sha256_file", "spec_from_schedule", "validate_manifest",
]
