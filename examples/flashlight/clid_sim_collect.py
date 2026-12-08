#!/usr/bin/env python3
"""Config-driven, resumable CLID simulation capture with Luna visual QA.

The full synthetic RAW sweep is audited deterministically.  Luna only judges
the fixed 4 ms / 50% side-by-side stereo preview and cannot certify physical
sensor or beacon calibration.  W&B receives previews and metadata, never RAW.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping

import cv2
import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for path in (HERE, REPO):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import clid_sim_capture as capture
import clid_sim_dataset as dataset
import clid_path_collection as path_collection


FORMAT = "spear.clid_sim_collection.v1"
ASSESSMENT_FORMAT = "spear.clid_sim_visual_assessment.v1"
PROMPT_VERSION = "2.0.0"
MAX_CONSECUTIVE_RUNTIME_FAILURES = 5
SCHEMA_PATH = HERE / "clid_sim_assessment.schema.json"
DEFAULT_CONFIG = HERE / "configs/clid_sim_all_environments_10.yaml"
STATE_NAME = "collection_state.json"
EVENTS_NAME = "collection_events.jsonl"
PENDING_WANDB_NAME = "wandb_pending.jsonl"
LOCK_NAME = ".collection.lock"


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)


def _append_jsonl(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(_canonical(value) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


@dataclasses.dataclass(frozen=True)
class CollectionConfig:
    source: Path
    value: dict[str, Any]
    collection_id: str
    output_root: Path
    run_root: Path
    environments: dict[str, int]

    @classmethod
    def load(cls, path: Path) -> "CollectionConfig":
        path = path.expanduser().resolve()
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("schema_version") != FORMAT:
            raise ValueError(f"config must use {FORMAT}")
        collection_id = str(raw.get("collection_id", "")).strip()
        if not collection_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in collection_id):
            raise ValueError("collection_id must contain only letters, digits, '-' and '_'")
        envs = raw.get("environments")
        if not isinstance(envs, dict) or not envs:
            raise ValueError("environments must be a non-empty mapping")
        unknown = sorted(set(envs) - set(dataset.ENVIRONMENTS))
        if unknown:
            raise ValueError(f"unknown environments: {unknown}")
        envs = {str(name): int(count) for name, count in envs.items()}
        if any(count < 1 for count in envs.values()):
            raise ValueError("every environment count must be positive")
        pose_source = raw.get("pose_source", {"mode": "random"})
        if not isinstance(pose_source, dict) or pose_source.get("mode", "random") not in ("random", "recorded_paths"):
            raise ValueError("pose_source.mode must be random or recorded_paths")
        if pose_source.get("mode") == "recorded_paths":
            paths = pose_source.get("paths")
            if not isinstance(paths, dict):
                raise ValueError("recorded_paths mode requires pose_source.paths")
            missing = sorted(set(envs) - set(paths))
            if missing or any(not isinstance(paths[name], list) or not paths[name] for name in envs):
                raise ValueError(f"recorded_paths mode requires non-empty path arrays; missing={missing}")
            triggers, selection = pose_source.get("candidate_triggers", {}), pose_source.get("selection", {})
            if float(triggers.get("distance_m", 0)) <= 0 or float(triggers.get("heading_degrees", 0)) <= 0:
                raise ValueError("recorded path distance and heading triggers must be positive")
            if selection.get("method") not in ("stratified_farthest_point", "fixed_path_order"):
                raise ValueError("pose_source.selection.method must be stratified_farthest_point or fixed_path_order")
            target_spec = selection.get("target_per_environment", 0)
            if isinstance(target_spec, dict):
                if set(target_spec) != set(envs):
                    raise ValueError("target_per_environment mapping must exactly match environments")
                targets = {str(name): int(value) for name, value in target_spec.items()}
                if any(value < 1 for value in targets.values()) or any(envs[name] != targets[name] for name in envs):
                    raise ValueError("target_per_environment mapping must match positive environment counts")
            else:
                target = int(target_spec)
                if target < 1:
                    raise ValueError("target_per_environment must be positive")
                if any(count != target for count in envs.values()):
                    raise ValueError("recorded-path environment counts must exactly match target_per_environment")
            splits = pose_source.get("splits", {})
            if not isinstance(splits, dict):
                raise ValueError("pose_source.splits must be an object")
            if splits.get("default", "train") not in ("train", "validation", "test"):
                raise ValueError("pose_source.splits.default must be train, validation, or test")
            if not isinstance(splits.get("routes", {}), dict):
                raise ValueError("pose_source.splits.routes must be an object")
            capture_config = raw.get("capture", {})
            quality_profile = capture_config.get("quality_profile", "production")
            expected_quality = {"production": (8, 2), "fast_smoke": (2, 1)}
            if quality_profile not in expected_quality:
                raise ValueError("capture.quality_profile must be production or fast_smoke")
            actual_quality = (int(capture_config.get("integration_samples", 0)),
                              int(capture_config.get("render_scale", 0)))
            if actual_quality != expected_quality[quality_profile]:
                raise ValueError(f"{quality_profile} full-quality contract requires integration_samples="
                                 f"{expected_quality[quality_profile][0]} and render_scale="
                                 f"{expected_quality[quality_profile][1]}")
            batch_size = int(capture_config.get("environment_batch_size", 10))
            if not 1 <= batch_size <= 10:
                raise ValueError("capture.environment_batch_size must be within 1..10")
            pose_source["runtime_evidence_required"] = True
        assessment = raw.get("assessment", {})
        assessment["enabled"] = bool(assessment.get("enabled", True))
        if assessment.get("exposure_us") not in dataset.DEFAULT_EXPOSURES_US:
            raise ValueError("assessment exposure must exist in the capture schedule")
        if assessment.get("light_percent") not in dataset.DEFAULT_LIGHT_LEVELS:
            raise ValueError("assessment light level must exist in the capture schedule")
        if int(assessment.get("max_attempts_per_accepted_scene", 0)) < 1:
            raise ValueError("max_attempts_per_accepted_scene must be positive")
        output_root = Path(raw["output_root"]).expanduser().resolve()
        return cls(path, raw, collection_id, output_root,
                   output_root / "runs" / collection_id, envs)

    def redacted(self) -> dict[str, Any]:
        return json.loads(json.dumps(self.value))


def apply_fast_mode(config: CollectionConfig) -> None:
    """Apply the validated bulk-capture profile before run identity is hashed."""
    capture_config = config.value["capture"]
    capture_config.update({"quality_profile": "fast_smoke", "integration_samples": 2,
                           "render_scale": 1})
    config.value["assessment"]["enabled"] = False


def _default_state(config: CollectionConfig) -> dict[str, Any]:
    return {
        "schema_version": FORMAT, "collection_id": config.collection_id,
        "state": "new", "created_at": _now(), "updated_at": _now(),
        "config_sha256": hashlib.sha256(_canonical(config.redacted()).encode()).hexdigest(),
        "targets": config.environments, "accepted": {name: 0 for name in config.environments},
        "attempted": {name: 0 for name in config.environments},
        "rejected": {name: 0 for name in config.environments},
        "assessment_failures": 0, "consecutive_assessment_failures": 0,
        "runtime_recovery_failures": 0, "consecutive_runtime_failures": 0,
        "wandb_run_id": None,
        "path_completed_pose_sha256": [],
        "path_completed_keys": [],
    }


def _load_state(config: CollectionConfig) -> dict[str, Any]:
    path = config.run_root / STATE_NAME
    state = json.loads(path.read_text()) if path.is_file() else _default_state(config)
    expected = _default_state(config)["config_sha256"]
    if state.get("config_sha256") != expected:
        raise RuntimeError("resume config differs from the collection's saved config")
    state.setdefault("path_completed_keys", [])
    state.setdefault("runtime_recovery_failures", 0)
    state.setdefault("consecutive_runtime_failures", 0)
    return state


def _is_recoverable_runtime_failure(exc: BaseException) -> bool:
    """Recognize engine/RPC failures while leaving data/config errors fatal."""
    current: BaseException | None = exc
    seen: set[int] = set()
    markers = ("rpc::timeout", "couldn't connect to rpc server",
               "runtime health probe failed", "unexpected frame state")
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, capture.RuntimeUnhealthyError):
            return True
        if any(marker in str(current).lower() for marker in markers):
            return True
        current = current.__cause__ or current.__context__
    return False


def _save_state(config: CollectionConfig, state: dict[str, Any]) -> None:
    state["updated_at"] = _now()
    _atomic_json(config.run_root / STATE_NAME, state)


@contextlib.contextmanager
def collection_lock(config: CollectionConfig):
    config.run_root.mkdir(parents=True, exist_ok=True)
    stream = (config.run_root / LOCK_NAME).open("a+")
    try:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"collection is already running: {config.collection_id}") from exc
        stream.seek(0); stream.truncate(); stream.write(f"pid={os.getpid()} started={_now()}\n"); stream.flush()
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(stream, fcntl.LOCK_UN)
        stream.close()


def _run_bytes(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*")
               if path.is_file() and not path.is_symlink()) if root.is_dir() else 0


def _guard_storage(config: CollectionConfig) -> dict[str, int]:
    guards = config.value["guards"]
    usage = shutil.disk_usage(config.output_root if config.output_root.exists() else config.output_root.parent)
    used = _run_bytes(config.run_root)
    if usage.free < int(guards["minimum_free_bytes"]):
        raise RuntimeError(f"free-space guard failed: {usage.free} bytes available")
    if used > int(guards["maximum_run_bytes"]):
        raise RuntimeError(f"run-size guard failed: {used} bytes written")
    return {"free_bytes": usage.free, "run_bytes": used,
            "minimum_free_bytes": int(guards["minimum_free_bytes"]),
            "maximum_run_bytes": int(guards["maximum_run_bytes"])}


def _scene_manifest(scene: Path) -> dict[str, Any]:
    return json.loads((scene / dataset.SCENE_MANIFEST_NAME).read_text(encoding="utf-8"))


def _run_spec(run_root: Path) -> dataset.DatasetSpec:
    schedule = json.loads((run_root / dataset.MANIFEST_NAME).read_text(encoding="utf-8"))["schedule"]
    return dataset.DatasetSpec(
        width=int(schedule["width"]), height=int(schedule["height"]),
        exposures_us=tuple(int(value) for value in schedule["exposures_us"]),
        light_levels_percent=tuple(int(value) for value in schedule["light_levels_percent"]),
        gain_db=float(schedule["gain_db"]),
        integration_samples=int(schedule.get("integration_samples", 8)),
        render_scale=int(schedule.get("render_scale", 2)))


def _reconcile_root_manifest(config: CollectionConfig) -> dict[str, Any]:
    """Validate existing pixels once and recover valid orphan scene directories."""
    manifest = config.run_root / dataset.MANIFEST_NAME
    if not manifest.is_file():
        return {"reconciled": False, "scene_count": 0}
    writer = dataset.DatasetWriter(config.run_root, spec=_run_spec(config.run_root), reconcile=False)
    return writer.reconcile_scenes(strict=True)


def _capture_path(record: Mapping[str, Any], eye: str, light: int, exposure: int) -> str:
    for item in record.get("captures", []):
        if (item.get("eye") == eye and int(item.get("power_percent", -1)) == light
                and int(item.get("exposure_us", -1)) == exposure):
            return str(item["path"])
    raise RuntimeError(f"representative capture missing: {eye}, {light}%, {exposure}us")


def _demosaic(raw: np.ndarray) -> np.ndarray:
    rgb16 = cv2.cvtColor(raw, cv2.COLOR_BAYER_RG2RGB)
    return np.clip(rgb16.astype(np.float32) / 65535.0 * 255.0 + 0.5, 0, 255).astype(np.uint8)


def create_preview(scene: Path, *, light: int, exposure: int) -> Path:
    record = _scene_manifest(scene)
    images = []
    for eye in ("left", "right"):
        relative = _capture_path(record, eye, light, exposure)
        raw = np.load(scene / relative, mmap_mode="r", allow_pickle=False)
        images.append(_demosaic(raw))
    separator = np.full((images[0].shape[0], 8, 3), 32, dtype=np.uint8)
    stereo = np.concatenate((images[0], separator, images[1]), axis=1)
    path = scene / f"preview_{light:03d}pct_{exposure:06d}us_stereo.png"
    ok, encoded = cv2.imencode(".png", cv2.cvtColor(stereo, cv2.COLOR_RGB2BGR))
    if not ok:
        raise RuntimeError("OpenCV could not encode representative preview")
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(encoded.tobytes())
    os.replace(temporary, path)
    return path


def _assessment_prompt(record: Mapping[str, Any], light: int, exposure: int) -> str:
    evidence = record.get("interior_evidence", {})
    return f"""You are visually screening a synthetic stereo scene sweep for the Lightning project:
"Adaptive Illumination Control for Robot Perception."

Project context:
Lightning controls a programmable onboard beacon to improve robot vision in low-light and
high-dynamic-range environments. Illumination is not always beneficial: it can reveal useful
geometry and texture, but can also create specular highlights, saturation, bloom, or poor contrast.

CLID means Co-Located Illumination Decomposition. CLID learns to decompose an observation into:
1. Ambient illumination.
2. The contribution from a light mounted near the cameras.

This allows the same robot observation to be synthesized at alternative beacon intensities.
The simulation dataset being collected here provides fixed-pose stereo sweeps across multiple
exposures and beacon powers for training and evaluating this relighting system.

Beacon and camera context:
- The beacon is mounted approximately co-located with the stereo FLIR cameras.
- Its full beam angle is approximately 60 degrees.
- The measured hardware center illuminance is approximately 3400 lux at 1 metre at 100% power.
- The simulation uses a fitted spatial beam profile and power-response curve, but the physical
  calibration is still being improved.
- The complete sweep contains beacon levels from 0% through 100% and exposures from 1-16 ms.
- The attached preview shows the left and right views side by side at {exposure / 1000:g} ms and {light}% beacon power.
- Darkness, localized illumination, bright reflections, or some saturation can be valid examples
  because CLID must learn both helpful and harmful effects of active illumination.

Scene being assessed:
- Identity: {record.get('environment_id')}/{record.get('scene_id')}
- Interior trace evidence: {json.dumps(evidence, sort_keys=True)}

Assessment goal:
Determine whether this pose is useful for training CLID, not whether the single preview is
photographically attractive.

Accept scenes that:
- Show a legitimate indoor robot viewpoint.
- Contain useful geometry, surfaces, depth variation, texture, or reflective interactions.
- May be dark, strongly illuminated, locally saturated, or visually difficult if those effects
  plausibly result from the beacon/environment interaction.
- Are spatially valid even when the representative image is not optimally exposed.

Reject scenes only for:
- Exterior, rooftop, out-of-map, or otherwise invalid placement.
- Camera placement inside or extremely close to geometry.
- Framing dominated by an accidental near-field obstruction with little useful scene content.
- Missing geometry, broken materials, invalid rendering, severe temporal/rendering artifacts,
  or pathological blur.
- Illumination that is clearly a simulation failure rather than a plausible difficult lighting case.

Use "review" when validity cannot be determined confidently from this preview.

Important limitations:
- Do not reject solely because the representative preview is dark or saturated; other exposure
  and beacon settings exist in the complete sweep.
- Do not claim to certify radiometry, hardware calibration, RAW correctness, exposure response,
  stereo calibration, or temporal stability from this single preview.
- Base the verdict on dataset usefulness and visible evidence.
- Return only the requested structured assessment and keep the summary concise."""


def assess_scene(config: CollectionConfig, scene: Path) -> dict[str, Any]:
    settings = config.value["assessment"]
    record = _scene_manifest(scene)
    preview = create_preview(scene, light=int(settings["light_percent"]),
                             exposure=int(settings["exposure_us"]))
    existing_path = scene / "assessment.json"
    if existing_path.is_file():
        existing = json.loads(existing_path.read_text(encoding="utf-8"))
        if (existing.get("schema_version") == ASSESSMENT_FORMAT
                and existing.get("preview_sha256") == dataset.sha256_file(preview)
                and existing.get("verdict") in ("accept", "reject", "review")):
            return existing
    fd, output_name = tempfile.mkstemp(prefix="clid-luna-", suffix=".json")
    os.close(fd)
    output = Path(output_name)
    command = ["codex", "exec", "--ephemeral", "--sandbox", "read-only",
               "--skip-git-repo-check",
               "--model", str(settings["model"]),
               "--config", f'model_reasoning_effort="{settings["reasoning_effort"]}"',
               "--image", str(preview), "--output-schema", str(SCHEMA_PATH),
               "--output-last-message", str(output), "--cd", str(scene),
               _assessment_prompt(record, int(settings["light_percent"]), int(settings["exposure_us"]))]
    last_error: BaseException | None = None
    try:
        for attempt in range(int(settings.get("command_retries", 1)) + 1):
            try:
                completed = subprocess.run(command, text=True, capture_output=True,
                                           timeout=int(settings["timeout_seconds"]), check=False)
                if completed.returncode:
                    raise RuntimeError(f"codex exec exited {completed.returncode}: {completed.stderr[-1000:]}")
                value = json.loads(output.read_text(encoding="utf-8"))
                if value.get("verdict") not in ("accept", "reject", "review"):
                    raise RuntimeError("Luna assessment has an invalid verdict")
                value.update({
                    "schema_version": ASSESSMENT_FORMAT, "prompt_version": PROMPT_VERSION,
                    "model": settings["model"], "reasoning_effort": settings["reasoning_effort"],
                    "scene_id": record["scene_id"], "environment_id": record["environment_id"],
                    "created_at": _now(), "preview": preview.name,
                    "preview_sha256": dataset.sha256_file(preview),
                    "representative": {"eyes": ["left", "right"],
                                       "light_percent": int(settings["light_percent"]),
                                       "exposure_us": int(settings["exposure_us"])},
                })
                _atomic_json(scene / "assessment.json", value)
                return value
            except (OSError, ValueError, subprocess.TimeoutExpired, RuntimeError) as exc:
                last_error = exc
                if attempt >= int(settings.get("command_retries", 1)):
                    raise RuntimeError(f"Luna assessment failed after bounded retries: {exc}") from exc
    finally:
        output.unlink(missing_ok=True)
    raise RuntimeError(str(last_error))


def _update_scene_assessment(scene: Path, assessment: Mapping[str, Any]) -> None:
    record = _scene_manifest(scene)
    record["quality_assessment"] = {
        key: assessment[key] for key in ("schema_version", "verdict", "confidence", "summary",
                                         "model", "prompt_version", "preview_sha256", "created_at")
    }
    _atomic_json(scene / dataset.SCENE_MANIFEST_NAME, record)


def _remove_root_index(run_root: Path, environment: str, scene_id: str) -> None:
    path = run_root / dataset.MANIFEST_NAME
    manifest = json.loads(path.read_text())
    manifest["scenes"] = [item for item in manifest.get("scenes", [])
                          if not (item.get("environment_id") == environment and item.get("scene_id") == scene_id)]
    _atomic_json(path, manifest)


def compact_rejected(config: CollectionConfig, scene: Path, assessment: Mapping[str, Any],
                     attempt_index: int) -> Path:
    record = _scene_manifest(scene)
    environment, scene_id = record["environment_id"], record["scene_id"]
    target = (config.run_root / "_quarantine_luna_rejected" / environment /
              f"{scene_id}.rejected-{attempt_index:06d}")
    target.mkdir(parents=True, exist_ok=False)
    preview = scene / str(assessment["preview"])
    shutil.copy2(preview, target / preview.name)
    shutil.copy2(scene / "assessment.json", target / "assessment.json")
    evidence = {
        "schema_version": FORMAT, "state": "rejected_compacted", "compacted_at": _now(),
        "scene": {key: record.get(key) for key in ("environment_id", "scene_id", "map_path", "pose", "pose_sha256")},
        "assessment": dict(assessment),
        "removed_array_count": len(record.get("captures", [])),
        "removed_bytes": sum(int(item.get("size_bytes", 0)) for item in record.get("captures", [])),
        "array_checksums": [{"path": item.get("path"), "sha256": item.get("sha256")}
                            for item in record.get("captures", [])],
    }
    _atomic_json(target / "rejection.json", evidence)
    _remove_root_index(config.run_root, environment, scene_id)
    shutil.rmtree(scene)
    return target / preview.name


class WandbLogger:
    def __init__(self, config: CollectionConfig, state: dict[str, Any], *, required: bool):
        self.config, self.state, self.run = config, state, None
        settings = config.value["wandb"]
        self.mode = settings.get("mode", "online")
        self.wandb = None
        if self.mode in ("disabled", "offline"):
            return
        try:
            import wandb
            api = wandb.Api(timeout=15)
            if not api.api_key:
                raise RuntimeError("W&B is not authenticated; run `wandb login`")
            self.wandb = wandb
            self.run = wandb.init(project=settings["project"], entity=settings.get("entity"),
                                  mode=settings.get("mode", "online"), id=state.get("wandb_run_id"),
                                  resume="allow", name=config.collection_id,
                                  config=config.redacted(), job_type="simulation-collection")
            state["wandb_run_id"] = self.run.id
            _save_state(config, state)
        except Exception:
            if required:
                raise
            self.wandb = None

    def log(self, event: Mapping[str, Any], preview: Path, *, spool_on_failure: bool = True) -> bool:
        payload = dict(event)
        payload["preview_path"] = str(preview)
        if self.run is None:
            if getattr(self, "mode", "online") == "disabled":
                return False
            if spool_on_failure:
                _append_jsonl(self.config.run_root / PENDING_WANDB_NAME, payload)
            return False
        try:
            logged = {key: value for key, value in event.items() if key not in ("issues", "checks")}
            logged["preview"] = self.wandb.Image(str(preview), caption=str(event["luna_comment"]))
            logged["issue_codes"] = ",".join(item["code"] for item in event.get("issues", []))
            self.run.log(logged, step=int(event["attempt_index"]))
            return True
        except Exception:
            if spool_on_failure:
                _append_jsonl(self.config.run_root / PENDING_WANDB_NAME, payload)
            return False

    def finish(self) -> None:
        if self.run is not None:
            self.run.finish()


def _capture_args(config: CollectionConfig) -> argparse.Namespace:
    c, g = config.value["capture"], config.value["guards"]
    return argparse.Namespace(
        output=config.run_root, rig=Path(c["rig"]), editor=Path(c["editor"]),
        matched_beacon_asset=None, beacon_power_curve=None,
        pilot=False, qa=False, production=False, environment=None, limit=None, dry_run=False,
        batch_size=int(c.get("environment_batch_size", 10)),
        startup_frames=int(c["startup_frames"]), warmup_frames=int(c["warmup_frames"]),
        max_retries=int(c["max_capture_retries"]), custom_quotas=None,
        scene_light_scale=float(c["scene_light_intensity_scale"]),
        integration_samples=int(c["integration_samples"]), render_scale=int(c["render_scale"]),
        quality_profile=str(c.get("quality_profile", "production")),
        incremental_audit=True,
        environment_targets=dict(config.environments),
        scene_deadline_seconds=int(g["scene_deadline_seconds"]),
        batch_deadline_seconds=int(g["batch_deadline_seconds"]))


def prepare_recorded_poses(config: CollectionConfig, *, environment_id: str | None = None,
                           game: Any | None = None) -> dict[str, Any]:
    source = config.value.get("pose_source", {"mode": "random"})
    if source.get("mode", "random") != "recorded_paths":
        return {}
    prepared = {}
    selection_root = config.run_root / "pose_selection"
    names = [environment_id] if environment_id is not None else list(config.environments)
    if source.get("runtime_evidence_required") and game is None:
        raise RuntimeError("recorded-path preparation must run inside the live environment")
    for name in names:
        spec = dataset.EnvironmentSpec.from_id(name)
        paths = [Path(value).expanduser() for value in source["paths"][name]]
        paths = [path if path.is_absolute() else config.source.parent / path for path in paths]
        if game is not None:
            import sewer_stereo_raw as stereo
            calibration = stereo.load_calibration(str(config.value["capture"]["rig"]))
            evidence = capture.RecordedPathRuntimeEvidence(
                game, units_per_meter=float(source.get("location_units_per_meter", 100.0)),
                calibration=calibration)
        else:
            evidence = None
        if evidence is None:
            gates = ()
        elif "runtime_gate_names" in source:
            gates = path_collection.runtime_clearance_gates(
                {}, evidence, source.get("runtime_thresholds", {}),
                names=source["runtime_gate_names"])
        else:
            gates = path_collection.runtime_clearance_gates(
                {}, evidence, source.get("runtime_thresholds", {}))
        prepared[name] = path_collection.prepare_environment(
            name, spec.map_path, paths, source, selection_root,
            extractor=evidence, extra_gates=gates)
    return prepared


def _reconcile_path_completions(config: CollectionConfig, state: dict[str, Any]) -> None:
    """Recover the assessment-to-state crash window from authoritative scenes."""
    keys: set[str] = set()
    manifest = config.run_root / dataset.MANIFEST_NAME
    if manifest.is_file():
        for entry in json.loads(manifest.read_text()).get("scenes", []):
            scene = config.run_root / entry["path"]
            try:
                record = _scene_manifest(scene)
                provenance = record.get("pose_provenance", {})
                key = provenance.get("completion_key")
                expected_map = dataset.EnvironmentSpec.from_id(record["environment_id"]).map_path
                expected_key = path_collection.completion_key(
                    record["environment_id"], expected_map, provenance["route_id"], record["pose"])
                if (record.get("quality_assessment", {}).get("verdict") == "accept" and
                        key == expected_key and
                        record.get("map_path") == expected_map and
                        provenance.get("environment_id") == record.get("environment_id") and
                        provenance.get("map_path") == expected_map):
                    keys.add(key)
            except (OSError, ValueError, KeyError):
                continue
    state["path_completed_keys"] = sorted(keys)
    _save_state(config, state)


def _accepted_scenes(config: CollectionConfig) -> dict[str, list[Path]]:
    result = {name: [] for name in config.environments}
    manifest_path = config.run_root / dataset.MANIFEST_NAME
    if not manifest_path.is_file():
        return result
    for item in json.loads(manifest_path.read_text()).get("scenes", []):
        scene = config.run_root / item["path"]
        try:
            if _scene_manifest(scene).get("quality_assessment", {}).get("verdict") == "accept":
                result[item["environment_id"]].append(scene)
        except (OSError, ValueError):
            pass
    return result


def _pending_scenes(config: CollectionConfig) -> list[Path]:
    path = config.run_root / dataset.MANIFEST_NAME
    if not path.is_file():
        return []
    pending = []
    for item in json.loads(path.read_text()).get("scenes", []):
        scene = config.run_root / item["path"]
        try:
            verdict = _scene_manifest(scene).get("quality_assessment", {}).get("verdict")
        except (OSError, ValueError):
            verdict = None
        if verdict != "accept":
            pending.append(scene)
    return pending


def _event(assessment: Mapping[str, Any], scene: Path, attempt: int,
           capture_seconds: float | None) -> dict[str, Any]:
    return {
        "logged_at": _now(), "attempt_index": attempt,
        "environment_id": assessment["environment_id"], "scene_id": assessment["scene_id"],
        "verdict": assessment["verdict"], "confidence": assessment["confidence"],
        "luna_comment": assessment["summary"], "issues": assessment["issues"],
        "checks": assessment["checks"], "model": assessment["model"],
        "prompt_version": assessment["prompt_version"], "preview_sha256": assessment["preview_sha256"],
        "capture_seconds": capture_seconds, "scene_path": str(scene),
    }


def process_scene(config: CollectionConfig, state: dict[str, Any], logger: WandbLogger,
                  scene: Path, *, capture_seconds: float | None = None) -> str:
    environment = _scene_manifest(scene)["environment_id"]
    timings = path_collection.StageTimings()
    # Luna is only a perceptual gate. The complete sweep contract remains a
    # deterministic prerequisite and is rechecked when resuming after a crash.
    with timings.measure("audit"):
        dataset.audit_scene(scene, _run_spec(config.run_root), strict=True)
    state["attempted"][environment] += 1
    attempt = sum(state["attempted"].values())
    try:
        if config.value["assessment"].get("enabled", True):
            with timings.measure("luna"):
                assessment = assess_scene(config, scene)
        else:
            settings = config.value["assessment"]
            record = _scene_manifest(scene)
            preview = create_preview(scene, light=int(settings["light_percent"]),
                                     exposure=int(settings["exposure_us"]))
            assessment = {
                "schema_version": ASSESSMENT_FORMAT, "verdict": "accept", "confidence": 1.0,
                "summary": "Assessment deferred for offline review.", "issues": [], "checks": {},
                "model": "deferred", "prompt_version": PROMPT_VERSION,
                "scene_id": record["scene_id"], "environment_id": record["environment_id"],
                "created_at": _now(), "preview": preview.name,
                "preview_sha256": dataset.sha256_file(preview),
                "representative": {"eyes": ["left", "right"],
                                   "light_percent": int(settings["light_percent"]),
                                   "exposure_us": int(settings["exposure_us"])},
            }
            _atomic_json(scene / "assessment.json", assessment)
    except Exception:
        state["assessment_failures"] += 1
        state["consecutive_assessment_failures"] += 1
        _save_state(config, state)
        if state["consecutive_assessment_failures"] >= int(config.value["assessment"]["max_consecutive_failures"]):
            state["state"] = "blocked_assessment"
            _save_state(config, state)
        raise
    state["consecutive_assessment_failures"] = 0
    _update_scene_assessment(scene, assessment)
    preview = scene / assessment["preview"]
    event = _event(assessment, scene, attempt, capture_seconds)
    event["pose_load_generation_validation_seconds"] = _scene_manifest(scene).get(
        "pose_provenance", {}).get("pose_load_generation_validation_seconds")
    if assessment["verdict"] == "accept":
        state["accepted"][environment] += 1
        with timings.measure("wandb"):
            logger.log(event, preview)
    else:
        state["rejected"][environment] += 1
        preview = compact_rejected(config, scene, assessment, attempt)
        event["scene_path"] = str(preview.parent)
        with timings.measure("wandb"):
            logger.log(event, preview)
    event["stage_seconds"] = timings.json()
    _append_jsonl(config.run_root / EVENTS_NAME, event)
    _save_state(config, state)
    return str(assessment["verdict"])


def plan(config: CollectionConfig) -> dict[str, Any]:
    capture_config = config.value["capture"]
    spec = dataset.DatasetSpec(integration_samples=int(capture_config["integration_samples"]),
                               render_scale=int(capture_config["render_scale"]))
    accepted_bytes = capture._estimate_bytes(sum(config.environments.values()), spec)
    attempts = sum(config.environments.values()) * int(config.value["assessment"]["max_attempts_per_accepted_scene"])
    return {
        "schema_version": FORMAT, "collection_id": config.collection_id,
        "run_root": str(config.run_root), "environments": config.environments,
        "schedule": spec.to_json(), "representative": {
            "exposure_us": config.value["assessment"]["exposure_us"],
            "light_percent": config.value["assessment"]["light_percent"], "eyes": ["left", "right"]},
        "maximum_attempts": attempts, "estimated_accepted_bytes": accepted_bytes,
        "maximum_run_bytes": config.value["guards"]["maximum_run_bytes"],
        "wandb": config.value["wandb"],
        "pose_source": config.value.get("pose_source", {"mode": "random"}),
    }


def preflight(config: CollectionConfig, *, runtime: bool) -> dict[str, Any]:
    if config.value["assessment"].get("enabled", True) and shutil.which("codex") is None:
        raise RuntimeError("codex executable is unavailable")
    json.loads(SCHEMA_PATH.read_text())
    storage = _guard_storage(config)
    checks: dict[str, Any] = {"state": "pass", "storage": storage,
                              "codex": (subprocess.run(["codex", "--version"], text=True,
                                                       capture_output=True, check=True).stdout.strip()
                                        if config.value["assessment"].get("enabled", True)
                                        else "assessment-deferred")}
    wandb_mode = config.value["wandb"].get("mode", "online")
    if wandb_mode in ("disabled", "offline"):
        checks["wandb"] = {"mode": wandb_mode, "authentication_required": False,
                           "project": config.value["wandb"]["project"]}
    else:
        try:
            import wandb
            checks["wandb"] = {"installed": True, "authenticated": False,
                               "project": config.value["wandb"]["project"]}
            api = wandb.Api(timeout=15)
            if not api.api_key:
                raise RuntimeError("not authenticated")
            checks["wandb"]["authenticated"] = True
        except Exception as exc:
            checks["state"] = "blocked"
            checks.setdefault("wandb", {"installed": False, "authenticated": False,
                                        "project": config.value["wandb"]["project"]})
            checks["wandb"].update({"error": str(exc), "action": "run `wandb login`"})
    if runtime:
        runtime_checks = {}
        source = config.value.get("pose_source", {"mode": "random"})
        if source.get("mode") == "recorded_paths":
            # This is deliberately a no-pixel, one-runtime-per-map gate.  It
            # is the only supported way to certify route candidates before a
            # full 110-array scene sweep is allowed to start.
            policy_args = _capture_args(config)
            policy = capture.CapturePolicy(
                scene_light_scale=policy_args.scene_light_scale,
                integration_samples=policy_args.integration_samples,
                render_scale=policy_args.render_scale,
                startup_frames=policy_args.startup_frames,
                warmup_frames=policy_args.warmup_frames,
                scene_deadline_seconds=policy_args.scene_deadline_seconds,
                batch_deadline_seconds=policy_args.batch_deadline_seconds)
            for environment_id, target in config.environments.items():
                environment = dataset.EnvironmentSpec.from_id(environment_id)
                instance = None
                try:
                    instance, game, _controls = capture._make_runtime(
                        environment, policy, policy_args.rig, policy_args.editor)
                    with instance.begin_frame():
                        prepared = prepare_recorded_poses(
                            config, environment_id=environment_id, game=game)[environment_id]
                    with instance.end_frame(single_step=True):
                        pass
                    runtime_checks[environment_id] = {
                        "state": "pass", "map_path": environment.map_path,
                        "target": target,
                        "candidate_count": prepared["candidate_count"],
                        "accepted_count": prepared["accepted_count"],
                        "selected_count": len(prepared["selected"]),
                        "replacement_count": len(prepared.get("replacement_candidates", [])),
                        "outputs": prepared["outputs"],
                    }
                except Exception as exc:
                    runtime_checks[environment_id] = {
                        "state": "blocked", "map_path": environment.map_path,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                    checks["state"] = "blocked"
                finally:
                    if instance is not None:
                        with contextlib.suppress(Exception):
                            instance.close()
        else:
            for environment in config.environments:
                args = _capture_args(config)
                args.environment, args.pose_count, args.dry_run = environment, 3, False
                runtime_checks[environment] = capture.preflight(args)
        checks["runtime"] = runtime_checks
    return checks


def sync_wandb(config: CollectionConfig) -> dict[str, Any]:
    """Retry locally spooled W&B events without touching RAW scene data."""
    path = config.run_root / PENDING_WANDB_NAME
    if not path.is_file():
        return {"state": "complete", "uploaded": 0, "remaining": 0}
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    state = _load_state(config)
    logger = WandbLogger(config, state, required=True)
    remaining = []
    uploaded = 0
    try:
        for event in events:
            preview = Path(event.pop("preview_path"))
            if preview.is_file() and logger.log(event, preview, spool_on_failure=False):
                uploaded += 1
            else:
                event["preview_path"] = str(preview)
                remaining.append(event)
    finally:
        logger.finish()
    if remaining:
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_text("".join(_canonical(item) + "\n" for item in remaining), encoding="utf-8")
        os.replace(temporary, path)
    else:
        path.unlink(missing_ok=True)
    return {"state": "complete" if not remaining else "partial",
            "uploaded": uploaded, "remaining": len(remaining)}


def run(config: CollectionConfig) -> dict[str, Any]:
    with collection_lock(config):
        config.run_root.mkdir(parents=True, exist_ok=True)
        config_copy = config.run_root / "collection_config.yaml"
        if not config_copy.exists():
            config_copy.write_text(config.source.read_text(encoding="utf-8"), encoding="utf-8")
        state = _load_state(config)
        logger = WandbLogger(config, state, required=True)
        try:
            state["state"] = "running"; _save_state(config, state)
            # Recover the atomic-final-directory-rename/root-index crash
            # window before pending, accepted, and replacement accounting.
            _reconcile_root_manifest(config)
            for scene in _pending_scenes(config):
                process_scene(config, state, logger, scene)
            accepted = _accepted_scenes(config)
            state["accepted"] = {name: len(paths) for name, paths in accepted.items()}
            if config.value.get("pose_source", {}).get("mode") == "recorded_paths":
                _reconcile_path_completions(config, state)
                collection_manifest = {
                    "selector_version": path_collection.SELECTOR_VERSION,
                    "pose_source_config": config.value["pose_source"],
                }
                max_factor = int(config.value["assessment"]["max_attempts_per_accepted_scene"])
                for environment, target in config.environments.items():
                    submitted_keys: set[str] = set()
                    while state["accepted"][environment] < target:
                        if state["attempted"][environment] >= target * max_factor:
                            raise RuntimeError(f"{environment}: bounded recorded-path replacement limit reached")
                        remaining = target - state["accepted"][environment]
                        def prepare_runtime(_instance, game, current_environment, *, count):
                            pose_timer = path_collection.StageTimings()
                            with pose_timer.measure("pose_load_generation_validation"):
                                record = prepare_recorded_poses(
                                    config, environment_id=current_environment, game=game)[current_environment]
                            completed_keys = set(state.get("path_completed_keys", []))
                            pool = record["selected"] + record.get("replacement_candidates", [])
                            pending = [item for item in pool if item["completion_key"] not in completed_keys
                                       and item["completion_key"] not in submitted_keys]
                            if len(pending) < count:
                                raise RuntimeError(f"{current_environment}: only {len(pending)} safe replacement "
                                                   f"poses remain for {count} required accepted scenes")
                            selected = pending[:count]
                            seconds = pose_timer.json()["pose_load_generation_validation"]
                            selected = [{**item,
                                         "pose_load_generation_validation_seconds": seconds}
                                        for item in selected]
                            return {**record, "selected": selected,
                                    "pose_load_generation_validation_seconds": seconds}

                        args = _capture_args(config)
                        batch_count = min(remaining, int(args.batch_size))

                        def completed(scene: Path, elapsed: float):
                            manifest = _scene_manifest(scene)
                            provenance = manifest.get("pose_provenance", {})
                            key = provenance.get("completion_key")
                            if key:
                                submitted_keys.add(key)
                            verdict = process_scene(config, state, logger, scene, capture_seconds=elapsed)
                            if verdict == "accept" and key and key not in state["path_completed_keys"]:
                                state["path_completed_keys"].append(key)
                                _save_state(config, state)

                        args.scene_completed_callback = completed
                        args.before_scene_callback = lambda item: _guard_storage(config)
                        args.resource_check = lambda **_unused: _guard_storage(config)
                        try:
                            result = capture.capture_pose_batch(
                                args, environment, [], path_collection_manifest=collection_manifest,
                                recorded_pose_preparer=prepare_runtime, expected_count=batch_count)
                        except Exception as exc:
                            if not _is_recoverable_runtime_failure(exc):
                                raise
                            state["runtime_recovery_failures"] += 1
                            state["consecutive_runtime_failures"] += 1
                            failures = state["consecutive_runtime_failures"]
                            _append_jsonl(config.run_root / EVENTS_NAME, {
                                "event": "runtime_recovery", "environment_id": environment,
                                "consecutive_failure": failures,
                                "total_runtime_failures": state["runtime_recovery_failures"],
                                "error": f"{type(exc).__name__}: {exc}", "logged_at": _now()})
                            _save_state(config, state)
                            if failures >= MAX_CONSECUTIVE_RUNTIME_FAILURES:
                                raise RuntimeError(
                                    f"{environment}: {failures} consecutive Unreal/RPC failures; "
                                    "manual intervention required") from exc
                            delay = min(15 * (2 ** (failures - 1)), 120)
                            print(f"Recovering {environment} after Unreal/RPC failure "
                                  f"{failures}/{MAX_CONSECUTIVE_RUNTIME_FAILURES}; retrying in {delay}s: {exc}",
                                  file=sys.stderr, flush=True)
                            time.sleep(delay)
                            continue
                        state["consecutive_runtime_failures"] = 0
                        _save_state(config, state)
                        if result.get("audit", {}).get("state") != "complete":
                            raise RuntimeError(f"{environment}: dataset audit failed after recorded-path batch")
                audit = dataset.audit_dataset(config.run_root, strict=True)
                actual = audit.get("environment_counts", {})
                if any(actual.get(name) != target for name, target in config.environments.items()):
                    raise RuntimeError(f"recorded-path accepted target mismatch: {actual}")
                writer = dataset.DatasetWriter(config.run_root, spec=_run_spec(config.run_root))
                writer.finalize_dataset()
                state["state"] = "complete"
                state["completed_at"] = _now()
                _save_state(config, state)
                return state
            max_factor = int(config.value["assessment"]["max_attempts_per_accepted_scene"])
            for environment, target in config.environments.items():
                while state["accepted"][environment] < target:
                    _guard_storage(config)
                    if state["attempted"][environment] >= target * max_factor:
                        raise RuntimeError(f"{environment}: bounded Luna rejection attempt limit reached")
                    existing_total = capture._existing_counts(config.run_root).get(environment, 0)
                    args = _capture_args(config)
                    args.resource_check = lambda **_unused: _guard_storage(config)
                    started = time.monotonic()
                    result = capture.capture_custom(args, {environment: existing_total + 1})
                    completed = result.get("completed", [])
                    if len(completed) != 1:
                        raise RuntimeError(f"capture did not produce exactly one scene: {completed}")
                    scene = config.run_root / completed[0]
                    process_scene(config, state, logger, scene,
                                  capture_seconds=time.monotonic() - started)
            writer = dataset.DatasetWriter(config.run_root, spec=_run_spec(config.run_root))
            writer.finalize_dataset()
            state["state"] = "complete"; state["completed_at"] = _now(); _save_state(config, state)
            return state
        except BaseException:
            if state.get("state") != "blocked_assessment":
                state["state"] = "interrupted"; _save_state(config, state)
            raise
        finally:
            logger.finish()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "preflight", "run", "resume", "sync-wandb"))
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--runtime", action="store_true", help="launch each Unreal map during preflight")
    parser.add_argument("--fast", action="store_true",
                        help="use 1x rendering, 2 integration samples, and defer Luna assessment")
    args = parser.parse_args(argv)
    config = CollectionConfig.load(args.config)
    if args.fast:
        apply_fast_mode(config)
    if args.command == "plan":
        value = plan(config)
    elif args.command == "preflight":
        value = preflight(config, runtime=args.runtime)
    elif args.command in ("run", "resume"):
        value = run(config)
    else:
        value = sync_wandb(config)
    print(json.dumps(value, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
