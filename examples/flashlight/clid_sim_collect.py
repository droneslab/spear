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


FORMAT = "spear.clid_sim_collection.v1"
ASSESSMENT_FORMAT = "spear.clid_sim_visual_assessment.v1"
PROMPT_VERSION = "2.0.0"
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
        assessment = raw.get("assessment", {})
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


def _default_state(config: CollectionConfig) -> dict[str, Any]:
    return {
        "schema_version": FORMAT, "collection_id": config.collection_id,
        "state": "new", "created_at": _now(), "updated_at": _now(),
        "config_sha256": hashlib.sha256(_canonical(config.redacted()).encode()).hexdigest(),
        "targets": config.environments, "accepted": {name: 0 for name in config.environments},
        "attempted": {name: 0 for name in config.environments},
        "rejected": {name: 0 for name in config.environments},
        "assessment_failures": 0, "consecutive_assessment_failures": 0,
        "wandb_run_id": None,
    }


def _load_state(config: CollectionConfig) -> dict[str, Any]:
    path = config.run_root / STATE_NAME
    state = json.loads(path.read_text()) if path.is_file() else _default_state(config)
    expected = _default_state(config)["config_sha256"]
    if state.get("config_sha256") != expected:
        raise RuntimeError("resume config differs from the collection's saved config")
    return state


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
        batch_size=1, startup_frames=int(c["startup_frames"]), warmup_frames=int(c["warmup_frames"]),
        max_retries=int(c["max_capture_retries"]), custom_quotas=None,
        scene_light_scale=float(c["scene_light_intensity_scale"]),
        integration_samples=int(c["integration_samples"]), render_scale=int(c["render_scale"]),
        scene_deadline_seconds=int(g["scene_deadline_seconds"]),
        batch_deadline_seconds=int(g["batch_deadline_seconds"]))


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
    # Luna is only a perceptual gate. The complete sweep contract remains a
    # deterministic prerequisite and is rechecked when resuming after a crash.
    dataset.audit_scene(scene, _run_spec(config.run_root), strict=True)
    state["attempted"][environment] += 1
    attempt = sum(state["attempted"].values())
    try:
        assessment = assess_scene(config, scene)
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
    _append_jsonl(config.run_root / EVENTS_NAME, event)
    if assessment["verdict"] == "accept":
        state["accepted"][environment] += 1
        logger.log(event, preview)
    else:
        state["rejected"][environment] += 1
        preview = compact_rejected(config, scene, assessment, attempt)
        event["scene_path"] = str(preview.parent)
        logger.log(event, preview)
    _save_state(config, state)
    return str(assessment["verdict"])


def plan(config: CollectionConfig) -> dict[str, Any]:
    spec = dataset.DatasetSpec()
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
    }


def preflight(config: CollectionConfig, *, runtime: bool) -> dict[str, Any]:
    if shutil.which("codex") is None:
        raise RuntimeError("codex executable is unavailable")
    json.loads(SCHEMA_PATH.read_text())
    storage = _guard_storage(config)
    checks: dict[str, Any] = {"state": "pass", "storage": storage,
                              "codex": subprocess.run(["codex", "--version"], text=True,
                                                      capture_output=True, check=True).stdout.strip()}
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
            for scene in _pending_scenes(config):
                process_scene(config, state, logger, scene)
            accepted = _accepted_scenes(config)
            state["accepted"] = {name: len(paths) for name, paths in accepted.items()}
            max_factor = int(config.value["assessment"]["max_attempts_per_accepted_scene"])
            for environment, target in config.environments.items():
                while state["accepted"][environment] < target:
                    _guard_storage(config)
                    if state["attempted"][environment] >= target * max_factor:
                        raise RuntimeError(f"{environment}: bounded Luna rejection attempt limit reached")
                    existing_total = capture._existing_counts(config.run_root).get(environment, 0)
                    args = _capture_args(config)
                    started = time.monotonic()
                    result = capture.capture_custom(args, {environment: existing_total + 1})
                    completed = result.get("completed", [])
                    if len(completed) != 1:
                        raise RuntimeError(f"capture did not produce exactly one scene: {completed}")
                    scene = config.run_root / completed[0]
                    process_scene(config, state, logger, scene,
                                  capture_seconds=time.monotonic() - started)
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
    args = parser.parse_args(argv)
    config = CollectionConfig.load(args.config)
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
