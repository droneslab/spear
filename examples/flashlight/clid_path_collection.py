#!/usr/bin/env python3
"""Deterministic recorded-path pose preparation for CLID simulation capture.

This module has no Unreal dependency. Runtime-specific geometry queries are
supplied through small probe interfaces so candidate policy can be tested with
fakes and used while a map is already open.
"""

from __future__ import annotations

import contextlib
import dataclasses
import html
import hashlib
import json
import math
import os
from pathlib import Path
import random
import tempfile
import time
from typing import Any, Callable, Iterable, Mapping, Sequence


PATH_TYPE = "spear.teleop_camera_path"
PATH_SCHEMA_VERSION = "1.0.0"
LEDGER_FORMAT = "spear.clid_sim_candidate_ledger.v1"
SELECTOR_VERSION = "stratified_farthest_point.v1"
DESCRIPTOR_SCHEMA_VERSION = "clid_pose_descriptor.v1"

DESCRIPTOR_FIELDS = (
    "center_ray_distance_m", "depth_near_m", "depth_median_m", "depth_far_m",
    "geometry_within_1m_fraction", "geometry_within_2m_fraction",
    "geometry_within_5m_fraction", "geometry_beyond_5m_fraction",
    "enclosure_score", "depth_asymmetry_left_right", "depth_asymmetry_upper_lower",
    "surface_normal_variation", "geometric_edge_density", "material_categories",
    "fine_texture_score", "dark_coverage", "midtone_coverage", "bright_coverage",
    "reflective_coverage", "emissive_coverage", "beacon_incidence_mean_degrees",
    "beacon_near_intersection_fraction", "predicted_saturation_risk",
    "semantic_configuration",
)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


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


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{label} must be a finite number")
    return result


def _ci(mapping: Mapping[str, Any], name: str, label: str) -> Any:
    values = {str(key).lower(): value for key, value in mapping.items()}
    if name.lower() not in values:
        raise ValueError(f"{label} missing {name}")
    return values[name.lower()]


def _angle(value: float) -> float:
    result = (value + 180.0) % 360.0 - 180.0
    return 180.0 if result == -180.0 else result


def pose_hash(pose: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical({
        "location": {axis: round(float(pose["location"][axis]), 9) for axis in ("x", "y", "z")},
        "rotation": {axis: round(float(pose["rotation"][axis]), 9) for axis in ("pitch", "yaw", "roll")},
    })).hexdigest()


def completion_key(environment_id: str, map_path: str, route_id: str,
                   pose: Mapping[str, Any]) -> str:
    """Environment/map/route-qualified identity used for durable resume."""
    return hashlib.sha256(_canonical({
        "environment_id": str(environment_id), "map_path": str(map_path),
        "route_id": str(route_id), "pose_sha256": pose_hash(pose),
    })).hexdigest()


@dataclasses.dataclass(frozen=True)
class RecordedPath:
    source: Path
    sha256: str
    environment_id: str
    map_path: str
    route_id: str
    samples: tuple[dict[str, Any], ...]
    source_provenance: Mapping[str, Any] = dataclasses.field(default_factory=dict)


def _validate_source_provenance(document: Mapping[str, Any], samples: Sequence[Mapping[str, Any]],
                                source: Path) -> dict[str, Any]:
    """Validate optional immutable-observation provenance carried by a route fixture."""
    provenance = document.get("source_provenance")
    if provenance is None:
        return {}
    if not isinstance(provenance, Mapping):
        raise ValueError(f"{source}: source_provenance must be an object")
    observations = provenance.get("observations")
    if not isinstance(observations, list) or len(observations) != len(samples):
        raise ValueError(f"{source}: source_provenance observations must cover every sample")
    by_index = {item.get("sample_index"): item for item in observations
                if isinstance(item, Mapping)}
    if len(by_index) != len(samples):
        raise ValueError(f"{source}: source_provenance sample indexes must be unique")
    for index, sample in enumerate(samples):
        observation = by_index.get(index)
        if observation is None:
            raise ValueError(f"{source}: source_provenance missing sample {index}")
        for field in ("scene_manifest_sha256", "pose_sha256"):
            value = observation.get(field)
            if not isinstance(value, str) or len(value) != 64 or any(
                    character not in "0123456789abcdef" for character in value):
                raise ValueError(f"{source}: source_provenance sample {index} has invalid {field}")
        if observation["pose_sha256"] != pose_hash(sample["pose"]):
            raise ValueError(f"{source}: source_provenance sample {index} pose hash mismatch")
        if observation.get("audit_state") != "complete":
            raise ValueError(f"{source}: source_provenance sample {index} is not integrity-audited")
        if observation.get("quality_verdict") != "accept":
            raise ValueError(f"{source}: source_provenance sample {index} was not accepted")
    return dict(provenance)


def load_recorded_path(path: Path, *, environment_id: str, expected_map_path: str,
                       location_units_per_meter: float = 100.0) -> RecordedPath:
    """Load and normalize, without modifying, an existing teleop path document."""
    source = path.expanduser().resolve()
    payload = source.read_bytes()
    try:
        document = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed recorded path {source}: {exc}") from exc
    if not isinstance(document, dict) or document.get("type") != PATH_TYPE:
        raise ValueError(f"{source}: type must be {PATH_TYPE}")
    if document.get("schema_version") != PATH_SCHEMA_VERSION:
        raise ValueError(f"{source}: schema_version must be {PATH_SCHEMA_VERSION}")
    actual_map = str(document.get("map_path") or document.get("recording_settings", {}).get("map_path") or "")
    if actual_map != expected_map_path:
        raise ValueError(f"{source}: map identity {actual_map!r} does not match {expected_map_path!r}")
    if not math.isfinite(float(location_units_per_meter)) or location_units_per_meter <= 0:
        raise ValueError("location_units_per_meter must be positive")
    raw_samples = document.get("samples")
    if not isinstance(raw_samples, list) or not raw_samples:
        raise ValueError(f"{source}: samples must be a non-empty array")
    samples = []
    previous_time = -math.inf
    for source_index, sample in enumerate(raw_samples):
        try:
            camera = sample["camera"]
            location = camera["camera_location"]
            rotation = camera["camera_rotation"]
            seconds = _finite(sample.get("time_seconds", source_index), f"samples[{source_index}].time_seconds")
            if seconds < previous_time:
                raise ValueError(f"samples[{source_index}].time_seconds is not monotonic")
            previous_time = seconds
            pose = {
                "location": {axis: _finite(_ci(location, axis, "camera_location"), axis) for axis in ("x", "y", "z")},
                "rotation": {
                    "pitch": _angle(_finite(_ci(rotation, "pitch", "camera_rotation"), "pitch")),
                    "yaw": _angle(_finite(_ci(rotation, "yaw", "camera_rotation"), "yaw")),
                    "roll": _angle(_finite(_ci(rotation, "roll", "camera_rotation"), "roll")),
                },
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{source}: malformed sample {source_index}: {exc}") from exc
        samples.append({"source_index": source_index, "time_seconds": seconds, "pose": pose,
                        "annotations": dict(sample.get("annotations") or {})})
    digest = hashlib.sha256(payload).hexdigest()
    source_provenance = _validate_source_provenance(document, samples, source)
    return RecordedPath(source, digest, environment_id, actual_map,
                        str(document.get("route_id") or f"{source.stem}-{digest[:12]}"),
                        tuple(samples), source_provenance)


def _distance(a: Mapping[str, float], b: Mapping[str, float], units_per_meter: float) -> float:
    return math.sqrt(sum((float(a[k]) - float(b[k])) ** 2 for k in ("x", "y", "z"))) / units_per_meter


def resample_path(route: RecordedPath, *, distance_m: float = 1.5,
                  heading_degrees: float = 25.0, scene_change_enabled: bool = True,
                  heading_enabled: bool = True,
                  location_units_per_meter: float = 100.0) -> list[dict[str, Any]]:
    """Emit keyframes on accumulated arc length or accumulated heading change."""
    if distance_m <= 0 or heading_degrees <= 0:
        raise ValueError("candidate trigger thresholds must be positive")
    result: list[dict[str, Any]] = []
    path_distance = distance_since = heading_since = 0.0

    def emit(sample: Mapping[str, Any], pose: Mapping[str, Any], distance: float,
             triggers: Sequence[str], fraction: float = 1.0) -> None:
        observation = next((item for item in route.source_provenance.get("observations", ())
                            if item.get("sample_index") == sample["source_index"]), None)
        candidate = {
            "environment_id": route.environment_id, "map_path": route.map_path,
            "route_id": route.route_id, "route_sha256": route.sha256,
            "source_path": str(route.source), "source_index": sample["source_index"],
            "source_time_seconds": sample["time_seconds"], "source_segment_fraction": round(fraction, 9),
            "path_distance_m": round(distance, 9), "pose": pose, "pose_sha256": pose_hash(pose),
            "triggers": list(triggers), "annotations": dict(sample.get("annotations", {})),
        }
        if observation is not None and observation.get("pose_sha256") == candidate["pose_sha256"]:
            candidate["source_observation"] = dict(observation)
        source_dataset = route.source_provenance.get("source_dataset", {})
        if isinstance(source_dataset, Mapping) and source_dataset.get("path"):
            candidate["source_dataset_path"] = str(source_dataset["path"])
        candidate["completion_key"] = completion_key(route.environment_id, route.map_path,
                                                        route.route_id, pose)
        result.append(candidate)

    previous = route.samples[0]
    emit(previous, previous["pose"], 0.0, ["route_start"], 0.0)
    for sample in route.samples[1:]:
        start, end = previous["pose"], sample["pose"]
        step = _distance(start["location"], end["location"], location_units_per_meter)
        yaw_delta = _angle(float(end["rotation"]["yaw"]) - float(start["rotation"]["yaw"]))
        heading_step = abs(yaw_delta)
        crossings: dict[float, list[str]] = {}
        if step > 0:
            threshold = distance_m - distance_since
            while threshold <= step + 1e-12:
                crossings.setdefault(round(max(0.0, min(1.0, threshold / step)), 12), []).append("arc_length")
                threshold += distance_m
        if heading_enabled and heading_step > 0:
            threshold = heading_degrees - heading_since
            while threshold <= heading_step + 1e-12:
                crossings.setdefault(round(max(0.0, min(1.0, threshold / heading_step)), 12), []).append("heading")
                threshold += heading_degrees
        if scene_change_enabled and bool(sample["annotations"].get("scene_change")):
            crossings.setdefault(1.0, []).append("scene_change")
        for fraction, triggers in sorted(crossings.items()):
            pose = {"location": {axis: float(start["location"][axis]) + fraction *
                                 (float(end["location"][axis]) - float(start["location"][axis]))
                                 for axis in ("x", "y", "z")},
                    "rotation": {axis: (float(start["rotation"][axis]) + fraction *
                                         (_angle(float(end["rotation"][axis]) - float(start["rotation"][axis]))))
                                 for axis in ("pitch", "yaw", "roll")}}
            pose["rotation"] = {axis: _angle(value) for axis, value in pose["rotation"].items()}
            emit(sample, pose, path_distance + fraction * step, triggers, fraction)
        path_distance += step
        distance_since = (distance_since + step) % distance_m
        heading_since = (heading_since + heading_step) % heading_degrees
        previous = sample
    return result


def _descriptor_probe_candidates(route: RecordedPath, units_per_meter: float) -> list[dict[str, Any]]:
    """Return every recorded keyframe for the runtime descriptor pass."""
    result, distance = [], 0.0
    previous = None
    for sample in route.samples:
        if previous is not None:
            distance += _distance(previous["pose"]["location"], sample["pose"]["location"], units_per_meter)
        pose = sample["pose"]
        item = {"environment_id": route.environment_id, "map_path": route.map_path,
                "route_id": route.route_id, "route_sha256": route.sha256,
                "source_path": str(route.source), "source_index": sample["source_index"],
                "source_time_seconds": sample["time_seconds"], "source_segment_fraction": 1.0,
                "path_distance_m": round(distance, 9), "pose": pose, "pose_sha256": pose_hash(pose),
                "triggers": ["descriptor_probe"]}
        item["completion_key"] = completion_key(route.environment_id, route.map_path,
                                                  route.route_id, pose)
        observation = next((value for value in route.source_provenance.get("observations", ())
                            if value.get("sample_index") == sample["source_index"]), None)
        if observation is not None and observation.get("pose_sha256") == item["pose_sha256"]:
            item["source_observation"] = dict(observation)
        source_dataset = route.source_provenance.get("source_dataset", {})
        if isinstance(source_dataset, Mapping) and source_dataset.get("path"):
            item["source_dataset_path"] = str(source_dataset["path"])
        result.append(item)
        previous = sample
    return result


def _descriptor_scene_changed(previous: Mapping[str, Any], current: Mapping[str, Any],
                              thresholds: Mapping[str, float]) -> bool:
    before = previous.get("descriptor", {}).get("values", {})
    after = current.get("descriptor", {}).get("values", {})
    if before.get("material_categories") != after.get("material_categories"):
        return True
    defaults = {"depth_median_m": 1.0, "enclosure_score": .25,
                "fine_texture_score": .25, "predicted_saturation_risk": .25}
    return any(isinstance(before.get(field), (int, float)) and
               isinstance(after.get(field), (int, float)) and
               abs(float(after[field]) - float(before[field])) >=
               float(thresholds.get(field, limit))
               for field, limit in defaults.items())


@dataclasses.dataclass(frozen=True)
class GateResult:
    accepted: bool
    reason: str
    evidence: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    repaired_pose: Mapping[str, Any] | None = None


class CandidateLedger:
    def __init__(self, environment_id: str):
        self.environment_id = environment_id
        self.accepted: list[dict[str, Any]] = []
        self.rejected: list[dict[str, Any]] = []
        self.repaired: list[dict[str, Any]] = []

    def evaluate(self, candidates: Iterable[Mapping[str, Any]],
                 gates: Sequence[tuple[str, Callable[[Mapping[str, Any]], GateResult]]]) -> list[dict[str, Any]]:
        for original in candidates:
            candidate = dict(original)
            evidence = {}
            rejection = None
            for gate_name, gate in gates:
                outcome = gate(candidate)
                evidence[gate_name] = dict(outcome.evidence)
                if outcome.repaired_pose is not None:
                    before = candidate["pose_sha256"]
                    candidate["pose"] = dict(outcome.repaired_pose)
                    candidate["pose_sha256"] = pose_hash(candidate["pose"])
                    candidate["completion_key"] = completion_key(
                        candidate["environment_id"], candidate["map_path"],
                        candidate["route_id"], candidate["pose"])
                    self.repaired.append({"source_index": candidate["source_index"], "gate": gate_name,
                                          "reason": outcome.reason, "original_pose_sha256": before,
                                          "repaired_pose_sha256": candidate["pose_sha256"]})
                if not outcome.accepted:
                    rejection = {**candidate, "gate": gate_name, "reason": outcome.reason,
                                 "evidence": dict(outcome.evidence)}
                    break
            candidate["gate_evidence"] = evidence
            if rejection:
                rejection["gate_evidence"] = evidence
                self.rejected.append(rejection)
            else:
                self.accepted.append(candidate)
        return self.accepted

    def to_json(self) -> dict[str, Any]:
        rejection_summary: dict[str, int] = {}
        for item in self.rejected:
            key = f"{item.get('gate', 'unknown')}:{item.get('reason', 'unknown')}"
            rejection_summary[key] = rejection_summary.get(key, 0) + 1
        return {"schema_version": LEDGER_FORMAT, "environment_id": self.environment_id,
                "accepted": self.accepted, "rejected": self.rejected, "repaired": self.repaired,
                "rejection_summary": rejection_summary}

    def write(self, path: Path) -> None:
        _atomic_json(path, self.to_json())


def static_validity_gate(candidate: Mapping[str, Any]) -> GateResult:
    try:
        pose_hash(candidate["pose"])
        if not candidate.get("environment_id") or not candidate.get("map_path"):
            raise ValueError("missing environment/map identity")
    except (KeyError, TypeError, ValueError) as exc:
        return GateResult(False, "invalid_pose_or_identity", {"error": str(exc)})
    return GateResult(True, "valid")


def runtime_clearance_gates(candidate: Mapping[str, Any], probe: Any,
                            thresholds: Mapping[str, float],
                            names: Sequence[str] | None = None) -> list[tuple[str, Callable[[Mapping[str, Any]], GateResult]]]:
    """Build explicit floor/interior/rig/stereo/beacon/segment runtime gates.

    ``probe.check(name, candidate, thresholds)`` returns bool or
    ``(bool, evidence)``. Keeping one named call per gate makes unavailable
    engine queries fail closed and preserves a precise rejection reason.
    """
    all_names = ("floor_support", "expected_camera_height", "rig_collision_clearance",
                 "ceiling_enclosure", "left_near_plane", "right_near_plane",
                 "beacon_footprint_clearance", "segment_wall_intersection")
    names = tuple(names) if names is not None else all_names
    unknown = sorted(set(names) - set(all_names))
    if unknown:
        raise ValueError(f"unknown runtime clearance gates: {unknown}")
    def make(name: str):
        def gate(value: Mapping[str, Any]) -> GateResult:
            try:
                outcome = probe.check(name, value, thresholds)
                accepted, evidence = outcome if isinstance(outcome, tuple) else (bool(outcome), {})
            except Exception as exc:
                return GateResult(False, f"{name}_query_unavailable", {"error": str(exc)})
            return GateResult(bool(accepted), "accepted" if accepted else name, dict(evidence))
        return gate
    return [(name, make(name)) for name in names]


def extract_descriptor(candidate: Mapping[str, Any], extractor: Any | None = None) -> dict[str, Any]:
    values: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    unavailable: dict[str, str] = {}
    try:
        produced = extractor.extract(candidate) if extractor is not None else {}
    except Exception as exc:
        produced = {field: {"value": None, "unavailable_reason": f"runtime query failed: {exc}"}
                    for field in DESCRIPTOR_FIELDS}
    produced = produced or {}
    for field in DESCRIPTOR_FIELDS:
        item = produced.get(field)
        if isinstance(item, Mapping) and "value" in item:
            value, source = item["value"], item.get("provenance", "runtime_query")
        else:
            value, source = item, "runtime_query"
        if value is None:
            unavailable[field] = (str(item.get("unavailable_reason")) if isinstance(item, Mapping)
                                  and item.get("unavailable_reason") else "extractor_unavailable")
        else:
            values[field] = value
            provenance[field] = source
    return {"schema_version": DESCRIPTOR_SCHEMA_VERSION, "values": values,
            "provenance": provenance, "unavailable": unavailable,
            "orientation_opportunities": dict(produced.get("_orientation_opportunities", {}))}


def _numeric_vector(candidate: Mapping[str, Any]) -> dict[str, float]:
    values = candidate.get("descriptor", {}).get("values", {})
    result = {}
    for key, value in values.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
            result[key] = float(value)
    return result


def _bins(candidate: Mapping[str, Any]) -> tuple[str, ...]:
    v = candidate.get("descriptor", {}).get("values", {})
    def numeric(name: str) -> float | None:
        value = v.get(name)
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    depth, enclosure = numeric("depth_median_m"), numeric("enclosure_score")
    texture, risk = numeric("fine_texture_score"), numeric("predicted_saturation_risk")
    turn = "turn" if "heading" in candidate.get("triggers", []) else "straight"
    rare = "rare" if (float(v.get("reflective_coverage", 0)) >= .5 or
                      float(v.get("geometry_within_1m_fraction", 0)) >= .5 or
                      v.get("semantic_configuration") in ("junction", "doorway", "transition")) else "common"
    return (("unknown_depth" if depth is None else "near" if depth < 2 else "mid" if depth < 5 else "far"),
            "unknown_enclosure" if enclosure is None else "enclosed" if enclosure >= .5 else "open",
            "unknown_texture" if texture is None else "high_texture" if texture >= .5 else "low_texture",
            "unknown_risk" if risk is None else "high_risk" if risk >= .5 else "low_risk", turn, rare)


def _normalizers(candidates: Sequence[Mapping[str, Any]]) -> dict[str, tuple[float, float]]:
    keys = sorted({key for item in candidates for key in _numeric_vector(item)})
    result = {}
    for key in keys:
        values = [_numeric_vector(item)[key] for item in candidates if key in _numeric_vector(item)]
        result[key] = (min(values), max(values))
    return result


def descriptor_distance(a: Mapping[str, Any], b: Mapping[str, Any],
                        normalizers: Mapping[str, tuple[float, float]] | None = None) -> float:
    av, bv = _numeric_vector(a), _numeric_vector(b)
    common = sorted(set(av) & set(bv))
    if not common:
        # Pose remains a deterministic fallback when every runtime descriptor is unavailable.
        ap, bp = a["pose"], b["pose"]
        return min(1.0, _distance(ap["location"], bp["location"], 100.0) / 5.0 +
                   abs(_angle(ap["rotation"]["yaw"] - bp["rotation"]["yaw"])) / 180.0)
    total = 0.0
    for key in common:
        low, high = (normalizers or {}).get(key, (min(av[key], bv[key]), max(av[key], bv[key])))
        span = high - low
        total += ((av[key] - bv[key]) / span) ** 2 if span > 0 else 0.0
    return math.sqrt(total / len(common))


def select_diverse(candidates: Sequence[Mapping[str, Any]], target: int, *, seed: int = 0,
                   minimum_path_distance_m: float = 1.5,
                   duplicate_distance: float = 0.02) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministic stratified seeding followed by normalized farthest-point sampling."""
    if target < 1 or minimum_path_distance_m < 0 or duplicate_distance < 0:
        raise ValueError("invalid selector thresholds")
    pool = [dict(item) for item in candidates]
    normalizers = _normalizers(pool)
    for item in pool:
        item["normalized_selection_descriptor"] = {
            key: (0.0 if high == low else (value - low) / (high - low))
            for key, value in _numeric_vector(item).items()
            for low, high in (normalizers[key],)
        }
    rng = random.Random(seed)
    tie = {item["pose_sha256"]: rng.random() for item in sorted(pool, key=lambda x: x["pose_sha256"])}
    selected: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    def eligible(item: Mapping[str, Any]) -> tuple[bool, str]:
        for chosen in selected:
            if (item["route_id"] == chosen["route_id"] and
                    abs(float(item["path_distance_m"]) - float(chosen["path_distance_m"])) < minimum_path_distance_m):
                return False, "minimum_route_separation"
            if descriptor_distance(item, chosen, normalizers) < duplicate_distance:
                return False, "near_duplicate"
        return True, ""

    strata: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for item in pool:
        strata.setdefault(_bins(item), []).append(item)
    # Rare strata and smaller bins win deterministic round-robin seeds.
    for key in sorted(strata, key=lambda k: (k[-1] != "rare", len(strata[k]), k)):
        choices = sorted(strata[key], key=lambda x: (tie[x["pose_sha256"]], x["pose_sha256"]))
        for item in choices:
            ok, _ = eligible(item)
            if ok:
                selected.append(item)
                break
        if len(selected) >= min(target, len(pool)):
            break
    while len(selected) < min(target, len(pool)):
        ranked = []
        for item in pool:
            if item in selected:
                continue
            ok, reason = eligible(item)
            if not ok:
                continue
            distance = min(descriptor_distance(item, chosen, normalizers) for chosen in selected) if selected else 1.0
            ranked.append((distance, -tie[item["pose_sha256"]], item["pose_sha256"], item))
        if not ranked:
            break
        selected.append(max(ranked)[-1])
    selected_hashes = {item["pose_sha256"] for item in selected}
    for item in pool:
        if item["pose_sha256"] not in selected_hashes:
            ok, reason = eligible(item)
            rejected.append({**item, "reason": reason or "target_reached",
                             "selection": {"selected": False, "algorithm": SELECTOR_VERSION}})
    for rank, item in enumerate(selected):
        item["selection"] = {"selected": True, "rank": rank, "algorithm": SELECTOR_VERSION,
                             "seed": seed, "minimum_path_distance_m": minimum_path_distance_m,
                             "duplicate_distance": duplicate_distance, "strata": list(_bins(item))}
    return selected, rejected


def augment_orientations(selected: Sequence[Mapping[str, Any]], *, enabled: bool,
                         side_angle_degrees: float = 35.0, diversity_threshold: float = 0.15,
                         gate: Callable[[Mapping[str, Any]], GateResult] | None = None,
                         extractor: Any | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Add side views only when extraction explicitly reports distinct side coverage."""
    output = [dict(item) for item in selected]
    suppressed = []
    if not enabled:
        return output, suppressed
    for source in selected:
        side_scores = source.get("orientation_opportunities",
                                 source.get("descriptor", {}).get("orientation_opportunities", {}))
        for label, sign in (("left", -1.0), ("right", 1.0)):
            score = side_scores.get(label)
            if score is None or float(score) < diversity_threshold:
                suppressed.append({"pose_sha256": source["pose_sha256"], "orientation": label,
                                   "reason": "insufficient_or_unavailable_side_diversity"})
                continue
            item = dict(source)
            item["pose"] = {"location": dict(source["pose"]["location"]),
                            "rotation": dict(source["pose"]["rotation"])}
            item["pose"]["rotation"]["yaw"] = _angle(item["pose"]["rotation"]["yaw"] + sign * side_angle_degrees)
            item["pose_sha256"] = pose_hash(item["pose"])
            item["completion_key"] = completion_key(item["environment_id"], item["map_path"],
                                                       item["route_id"], item["pose"])
            item["orientation_augmentation"] = {"source_pose_sha256": source["pose_sha256"],
                                                 "kind": label, "angle_degrees": sign * side_angle_degrees,
                                                 "diversity_score": float(score)}
            # The inherited image belongs to the source orientation, not this
            # newly synthesized exact pose.
            item.pop("source_observation", None)
            outcome = gate(item) if gate else GateResult(True, "accepted")
            if outcome.accepted:
                item["augmentation_gate_evidence"] = dict(outcome.evidence)
                if "ceiling_enclosure" in outcome.evidence:
                    item["interior_evidence"] = dict(outcome.evidence["ceiling_enclosure"])
                item["descriptor"] = extract_descriptor(item, extractor)
                if any(descriptor_distance(item, prior) < diversity_threshold for prior in output):
                    suppressed.append({"pose_sha256": item["pose_sha256"], "orientation": label,
                                       "reason": "post_augmentation_near_duplicate"})
                else:
                    output.append(item)
            else:
                suppressed.append({"pose_sha256": item["pose_sha256"], "orientation": label,
                                   "reason": outcome.reason})
        target = side_scores.get("target")
        if not isinstance(target, Mapping) or target.get("available") is not True:
            suppressed.append({"pose_sha256": source["pose_sha256"], "orientation": "target_facing",
                               "reason": "reliable_target_descriptor_unavailable"})
        else:
            world = target.get("world_location")
            if not isinstance(world, Mapping) or target.get("provenance") in (None, "", "inferred"):
                suppressed.append({"pose_sha256": source["pose_sha256"], "orientation": "target_facing",
                                   "reason": "unreliable_target_descriptor"})
            else:
                item = dict(source)
                item["pose"] = {"location": dict(source["pose"]["location"]),
                                "rotation": dict(source["pose"]["rotation"])}
                dx = float(world["x"]) - float(item["pose"]["location"]["x"])
                dy = float(world["y"]) - float(item["pose"]["location"]["y"])
                dz = float(world["z"]) - float(item["pose"]["location"]["z"])
                horizontal = math.hypot(dx, dy)
                item["pose"]["rotation"].update(
                    yaw=_angle(math.degrees(math.atan2(dy, dx))),
                    pitch=_angle(math.degrees(math.atan2(dz, horizontal))))
                item["pose_sha256"] = pose_hash(item["pose"])
                item["completion_key"] = completion_key(item["environment_id"], item["map_path"],
                                                           item["route_id"], item["pose"])
                item["orientation_augmentation"] = {
                    "source_pose_sha256": source["pose_sha256"], "kind": "target_facing",
                    "target_provenance": target["provenance"]}
                item.pop("source_observation", None)
                outcome = gate(item) if gate else GateResult(True, "accepted")
                if outcome.accepted:
                    item["augmentation_gate_evidence"] = dict(outcome.evidence)
                    if "ceiling_enclosure" in outcome.evidence:
                        item["interior_evidence"] = dict(outcome.evidence["ceiling_enclosure"])
                    item["descriptor"] = extract_descriptor(item, extractor)
                    if all(descriptor_distance(item, prior) >= diversity_threshold for prior in output):
                        output.append(item)
                    else:
                        suppressed.append({"pose_sha256": item["pose_sha256"],
                                           "orientation": "target_facing",
                                           "reason": "post_augmentation_near_duplicate"})
                else:
                    suppressed.append({"pose_sha256": item["pose_sha256"],
                                       "orientation": "target_facing", "reason": outcome.reason})
    return output, suppressed


def validate_route_splits(assignments: Mapping[str, str], candidates: Sequence[Mapping[str, Any]]) -> None:
    """Fail if one route or source keyframe family crosses dataset splits."""
    seen: dict[tuple[str, Any], str] = {}
    for item in candidates:
        split = assignments.get(item["route_id"])
        if split not in ("train", "validation", "test"):
            raise ValueError(f"route {item['route_id']} has no valid split assignment")
        for key in (("route", item["route_id"]), ("keyframe", item["route_id"], item["source_index"])):
            if key in seen and seen[key] != split:
                raise ValueError(f"split leakage for {key}")
            seen[key] = split
        item_split = item.get("split")
        if item_split is not None and item_split != split:
            raise ValueError(f"split leakage for pose {item['pose_sha256']}")


def split_overlap_report(candidates: Sequence[Mapping[str, Any]], *, units_per_meter: float = 100.0,
                         spatial_threshold_m: float = 0.5,
                         descriptor_threshold: float = 0.02,
                         orientation_threshold_degrees: float = 10.0) -> dict[str, Any]:
    """Report independently attributable cross-split leakage dimensions.

    Approximate orientation is intentionally coupled to a shared spatial cell:
    a common compass heading in two distant rooms is not leakage, while two
    nearly co-located, similarly aimed samples are.
    """
    overlaps = []
    normalizers = _normalizers(candidates)
    cell_size_units = spatial_threshold_m * units_per_meter
    if cell_size_units <= 0 or orientation_threshold_degrees < 0:
        raise ValueError("overlap thresholds must be positive")

    def cell(item: Mapping[str, Any]) -> tuple[int, int, int]:
        location = item["pose"]["location"]
        return tuple(math.floor(float(location[axis]) / cell_size_units) for axis in ("x", "y", "z"))

    for index, left in enumerate(candidates):
        for right in candidates[index + 1:]:
            if left.get("split") == right.get("split"):
                continue
            spatial = _distance(left["pose"]["location"], right["pose"]["location"], units_per_meter)
            pose_same = left["pose_sha256"] == right["pose_sha256"]
            descriptor = descriptor_distance(left, right, normalizers)
            source_path_equal = bool(left.get("source_path") and
                                     left.get("source_path") == right.get("source_path"))
            source_sha256_equal = bool(left.get("route_sha256") and
                                       left.get("route_sha256") == right.get("route_sha256"))
            source_path_same = source_path_equal or source_sha256_equal
            left_cell, right_cell = cell(left), cell(right)
            spatial_cell_same = left_cell == right_cell
            left_rotation, right_rotation = left["pose"]["rotation"], right["pose"]["rotation"]
            orientation_distance = math.sqrt(sum(
                _angle(float(left_rotation[axis]) - float(right_rotation[axis])) ** 2
                for axis in ("pitch", "yaw", "roll")))
            approximate_orientation_same = (
                spatial_cell_same and orientation_distance <= orientation_threshold_degrees)
            dimensions = []
            for label, present in (
                    ("exact_pose", pose_same), ("source_path", source_path_same),
                    ("spatial_distance", spatial < spatial_threshold_m),
                    ("spatial_cell", spatial_cell_same),
                    ("approximate_orientation", approximate_orientation_same),
                    ("descriptor", descriptor < descriptor_threshold)):
                if present:
                    dimensions.append(label)
            if dimensions:
                overlaps.append({"left_completion_key": left.get("completion_key"),
                                 "right_completion_key": right.get("completion_key"),
                                 "left_split": left.get("split"), "right_split": right.get("split"),
                                 "dimensions": dimensions,
                                 "source_path_equal": source_path_equal,
                                 "source_sha256_equal": source_sha256_equal,
                                 "left_spatial_cell": list(left_cell),
                                 "right_spatial_cell": list(right_cell),
                                 "spatial_cell_equal": spatial_cell_same,
                                 "approximate_orientation_equal": approximate_orientation_same,
                                 "orientation_distance_degrees": orientation_distance,
                                 "pose_equal": pose_same, "spatial_distance_m": spatial,
                                 "descriptor_distance": descriptor})
    counts = {name: sum(name in item["dimensions"] for item in overlaps)
              for name in ("exact_pose", "source_path", "spatial_distance", "spatial_cell",
                           "approximate_orientation", "descriptor")}
    return {"state": "pass" if not overlaps else "failed", "overlaps": overlaps,
            "dimension_counts": counts,
            "spatial_threshold_m": spatial_threshold_m,
            "spatial_cell_size_m": spatial_threshold_m,
            "orientation_threshold_degrees": orientation_threshold_degrees,
            "descriptor_threshold": descriptor_threshold}


class StageTimings:
    """Records only stages actually entered; absent measurements stay absent."""
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.values: dict[str, float] = {}

    @contextlib.contextmanager
    def measure(self, stage: str):
        started = self.clock()
        try:
            yield
        finally:
            self.values[stage] = self.values.get(stage, 0.0) + max(0.0, self.clock() - started)

    def json(self) -> dict[str, float]:
        return {name: round(value, 6) for name, value in self.values.items()}


class PersistentBatchRunner:
    """Runtime-agnostic, bounded one-session batch state machine.

    The capture callback must finalize exactly one scene and release its arrays
    before returning. Completion is persisted before progress is emitted. An
    unhealthy runtime is replaced and processing resumes at the first
    incomplete pose; completed keys are never submitted again.
    """
    def __init__(self, *, runtime_factory: Callable[[], Any], capture_scene: Callable[[Any, Mapping[str, Any]], Any],
                 flush_manifest: Callable[[Mapping[str, Any]], None], is_complete: Callable[[Mapping[str, Any]], bool],
                 is_healthy: Callable[[Any], bool] = lambda runtime: True,
                 progress: Callable[[Mapping[str, Any]], None] | None = None,
                 max_scene_retries: int = 1, batch_deadline_seconds: float = 14400,
                 clock: Callable[[], float] = time.monotonic):
        self.runtime_factory, self.capture_scene = runtime_factory, capture_scene
        self.flush_manifest, self.is_complete = flush_manifest, is_complete
        self.is_healthy, self.progress = is_healthy, progress
        self.max_scene_retries, self.batch_deadline_seconds = max_scene_retries, batch_deadline_seconds
        self.clock = clock

    def run(self, poses: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
        if self.max_scene_retries < 0 or self.batch_deadline_seconds <= 0:
            raise ValueError("invalid batch runner bounds")
        # The input may be a generator. Consume only one lightweight pose at a
        # time and never retain renderer arrays or capture return values.
        iterator = iter(poses)
        started = self.clock()
        completed = 0
        runtime = None
        try:
            for record in iterator:
                if self.is_complete(record):
                    continue
                failures = 0
                while True:
                    if self.clock() - started > self.batch_deadline_seconds:
                        raise TimeoutError("batch deadline exceeded")
                    if runtime is None:
                        runtime = self.runtime_factory()
                    try:
                        self.capture_scene(runtime, record)
                        self.flush_manifest(record)
                    except BaseException:
                        failures += 1
                        unhealthy = not self.is_healthy(runtime)
                        if unhealthy:
                            with contextlib.suppress(Exception):
                                runtime.close()
                            runtime = None
                        if failures > self.max_scene_retries:
                            raise
                        continue
                    completed += 1
                    # Completion is durable before notification. A callback
                    # failure propagates and must never resubmit the scene.
                    if self.progress:
                        self.progress({"pose_sha256": record.get("pose_sha256"), "completed": completed})
                    break
            return {"state": "complete", "completed": completed}
        finally:
            if runtime is not None:
                runtime.close()


def _write_trajectory_svg(path: Path, candidates: Sequence[Mapping[str, Any]],
                          selected: Sequence[Mapping[str, Any]]) -> None:
    """Write a dependency-free top-down route/keyframe visualization."""
    points = [(float(item["pose"]["location"]["x"]), float(item["pose"]["location"]["y"]))
              for item in candidates]
    width, height, margin = 1000, 700, 45
    if not points:
        body = "<text x='40' y='70'>No trajectory points available</text>"
    else:
        xs, ys = zip(*points)
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        scale = min((width - 2 * margin) / max(max_x - min_x, 1.0),
                    (height - 2 * margin) / max(max_y - min_y, 1.0))
        def xy(item: Mapping[str, Any]) -> tuple[float, float]:
            location = item["pose"]["location"]
            return (margin + (float(location["x"]) - min_x) * scale,
                    height - margin - (float(location["y"]) - min_y) * scale)
        routes: dict[str, list[Mapping[str, Any]]] = {}
        for item in candidates:
            routes.setdefault(str(item["route_id"]), []).append(item)
        parts = ["<rect width='100%' height='100%' fill='#10151d'/>"]
        for route_id, items in sorted(routes.items()):
            ordered = sorted(items, key=lambda item: (float(item["path_distance_m"]), item["pose_sha256"]))
            coordinates = " ".join(f"{x:.2f},{y:.2f}" for x, y in map(xy, ordered))
            parts.append(f"<polyline points='{coordinates}' fill='none' stroke='#78909c' stroke-width='2'/>")
            x, y = xy(ordered[0])
            parts.append(f"<text x='{x + 6:.2f}' y='{y - 6:.2f}' fill='#cfd8dc' font-size='13'>"
                         f"{html.escape(route_id)}</text>")
        for rank, item in enumerate(selected):
            x, y = xy(item)
            yaw = math.radians(float(item["pose"]["rotation"]["yaw"]))
            dx, dy = 18 * math.cos(yaw), -18 * math.sin(yaw)
            parts.append(f"<circle cx='{x:.2f}' cy='{y:.2f}' r='7' fill='#ffca28'/>")
            parts.append(f"<line x1='{x:.2f}' y1='{y:.2f}' x2='{x + dx:.2f}' y2='{y + dy:.2f}' "
                         "stroke='#ff7043' stroke-width='3'/>")
            parts.append(f"<text x='{x + 9:.2f}' y='{y + 14:.2f}' fill='white' font-size='12'>{rank}</text>")
        body = "".join(parts)
    path.write_text(f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' "
                    f"viewBox='0 0 {width} {height}'><title>CLID trajectory and selected keyframes</title>"
                    f"{body}</svg>\n", encoding="utf-8")


def _preview_path(item: Mapping[str, Any]) -> tuple[Path | None, str | None]:
    """Resolve only imagery whose provenance names the selected exact pose."""
    selected_hash = item.get("pose_sha256")
    explicit = item.get("preview_path") or item.get("annotations", {}).get("preview_path")
    explicit_hash = (item.get("preview_pose_sha256") or
                     item.get("annotations", {}).get("preview_pose_sha256"))
    candidates = ([Path(str(explicit)).expanduser()]
                  if explicit and explicit_hash == selected_hash else [])
    observation = item.get("source_observation", {})
    dataset_root = item.get("source_dataset_path")
    manifest = observation.get("scene_manifest_path") if isinstance(observation, Mapping) else None
    observation_hash = observation.get("pose_sha256") if isinstance(observation, Mapping) else None
    if dataset_root and manifest and observation_hash == selected_hash:
        scene_root = Path(str(dataset_root)).expanduser() / Path(str(manifest)).parent
        for pattern in ("qa/*.jpg", "qa/*.png", "previews/*.jpg", "previews/*.png",
                        "*preview*.jpg", "*preview*.png"):
            candidates.extend(sorted(scene_root.glob(pattern)))
    path = next((value.resolve() for value in candidates if value.is_file()), None)
    if path is not None:
        return path, None
    if ((explicit and explicit_hash != selected_hash) or
            (dataset_root and manifest and observation_hash != selected_hash)):
        return None, "available preview does not match selected pose_sha256"
    return None, "no readable exact-pose scene preview"


def _write_contact_sheet(path: Path, selected: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    import cv2
    import numpy as np
    tile_width, tile_height = 320, 220
    tiles, unavailable, available = [], [], []
    for rank, item in enumerate(selected):
        preview, unavailable_reason = _preview_path(item)
        image = cv2.imread(str(preview), cv2.IMREAD_COLOR) if preview is not None else None
        if image is None:
            image = np.full((tile_height, tile_width, 3), 32, dtype=np.uint8)
            cv2.putText(image, "IMAGE UNAVAILABLE", (35, 105), cv2.FONT_HERSHEY_SIMPLEX,
                        .65, (90, 180, 255), 2, cv2.LINE_AA)
            unavailable.append({"rank": rank, "pose_sha256": item["pose_sha256"],
                                "reason": unavailable_reason or "no readable exact-pose scene preview"})
        else:
            available.append({"rank": rank, "pose_sha256": item["pose_sha256"],
                              "preview_path": str(preview)})
            scale = min(tile_width / image.shape[1], (tile_height - 28) / image.shape[0])
            resized = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            canvas = np.full((tile_height, tile_width, 3), 20, dtype=np.uint8)
            y, x = 28 + (tile_height - 28 - resized.shape[0]) // 2, (tile_width - resized.shape[1]) // 2
            canvas[y:y + resized.shape[0], x:x + resized.shape[1]] = resized
            image = canvas
        cv2.putText(image, f"#{rank} {item['route_id']}:{item['source_index']}", (7, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, .48, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(image)
    if not tiles:
        tiles = [np.full((tile_height, tile_width, 3), 32, dtype=np.uint8)]
        cv2.putText(tiles[0], "NO SELECTED POSES", (55, 110), cv2.FONT_HERSHEY_SIMPLEX,
                    .65, (90, 180, 255), 2, cv2.LINE_AA)
    columns = min(4, len(tiles))
    blank = np.full_like(tiles[0], 20)
    rows = [np.hstack(tiles[index:index + columns] +
                      [blank] * (columns - len(tiles[index:index + columns])))
            for index in range(0, len(tiles), columns)]
    if not cv2.imwrite(str(path), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 90]):
        raise RuntimeError(f"could not write contact sheet {path}")
    return {"state": "complete" if not unavailable else "partial",
            "available_count": len(selected) - len(unavailable),
            "unavailable_count": len(unavailable), "available": available,
            "unavailable": unavailable}


def write_coverage_outputs(root: Path, candidates: Sequence[Mapping[str, Any]],
                           selected: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    def histogram(items, field):
        values = [float(item.get("descriptor", {}).get("values", {}).get(field)) for item in items
                  if isinstance(item.get("descriptor", {}).get("values", {}).get(field), (int, float))]
        bins = [0, 1, 2, 5, 10, math.inf]
        return {f"[{bins[i]},{bins[i + 1]})": sum(bins[i] <= v < bins[i + 1] for v in values)
                for i in range(len(bins) - 1)}
    by_split = {split: [item for item in selected if item.get("split") == split]
                for split in ("train", "validation", "test")}
    def nearest(items: Sequence[Mapping[str, Any]]) -> list[float]:
        normalizers = _normalizers(candidates)
        return [min(descriptor_distance(item, other, normalizers) for other in items if other is not item)
                for item in items] if len(items) > 1 else []
    fixed = list(candidates[::max(1, len(candidates) // max(1, len(selected)))])[:len(selected)]
    deterministic_random = random.Random(0).sample(list(candidates), min(len(selected), len(candidates)))
    report = {"candidate_count": len(candidates), "selected_count": len(selected),
              "histograms": {field: {"candidates": histogram(candidates, field),
                                      "selected": histogram(selected, field),
                                      "splits": {split: histogram(items, field)
                                                 for split, items in by_split.items()}}
                             for field in ("depth_median_m", "enclosure_score", "fine_texture_score",
                                           "beacon_incidence_mean_degrees", "predicted_saturation_risk")},
              "nearest_neighbor_descriptor_distance": {
                  "selected": nearest(selected), "deterministic_random": nearest(deterministic_random),
                  "fixed_distance": nearest(fixed)}}
    report_path = root / "coverage_report.json"
    _atomic_json(report_path, report)
    trajectory = root / "trajectory_keyframes.svg"
    _write_trajectory_svg(trajectory, candidates, selected)
    contact = root / "selected_pose_contact_sheet.jpg"
    image_report = _write_contact_sheet(contact, selected)
    image_report_path = root / "contact_sheet_report.json"
    _atomic_json(image_report_path, image_report)
    return {"coverage_report": str(report_path), "trajectory_visualization": str(trajectory),
            "image_contact_sheet": str(contact), "contact_sheet_report": str(image_report_path)}


def prepare_environment(environment_id: str, map_path: str, path_files: Sequence[Path],
                        config: Mapping[str, Any], output_root: Path,
                        extractor: Any | None = None,
                        extra_gates: Sequence[tuple[str, Callable[[Mapping[str, Any]], GateResult]]] = ()) -> dict[str, Any]:
    triggers, selection = config["candidate_triggers"], config["selection"]
    units = float(config.get("location_units_per_meter", 100.0))
    routes = [load_recorded_path(path, environment_id=environment_id, expected_map_path=map_path,
                                 location_units_per_meter=units) for path in path_files]
    root = output_root / environment_id
    root.mkdir(parents=True, exist_ok=True)
    triggered = [item for route in routes for item in resample_path(
        route, distance_m=float(triggers["distance_m"]), heading_degrees=float(triggers["heading_degrees"]),
        scene_change_enabled=bool(triggers.get("scene_change_enabled", True)),
        heading_enabled=bool(triggers.get("heading_enabled", True)), location_units_per_meter=units)]
    candidates_by_key = {item["completion_key"]: item for item in triggered}
    if bool(triggers.get("descriptor_scene_change_enabled", triggers.get("scene_change_enabled", True))):
        for route in routes:
            for item in _descriptor_probe_candidates(route, units):
                candidates_by_key.setdefault(item["completion_key"], item)
    candidates = sorted(candidates_by_key.values(),
                        key=lambda item: (item["route_id"], item["path_distance_m"], item["pose_sha256"]))
    # Segment validation must be a pure function of a candidate. Record the
    # correct predecessor explicitly so later augmentation regating cannot
    # inherit mutable route-end state from an earlier evaluation pass.
    predecessor_by_route: dict[str, Mapping[str, Any]] = {}
    for item in candidates:
        predecessor = predecessor_by_route.get(item["route_id"])
        if predecessor is not None:
            item["segment_predecessor_pose"] = {
                "location": dict(predecessor["pose"]["location"]),
                "rotation": dict(predecessor["pose"]["rotation"]),
            }
            item["segment_predecessor_pose_sha256"] = predecessor["pose_sha256"]
        predecessor_by_route[item["route_id"]] = item
    ledger = CandidateLedger(environment_id)
    accepted = ledger.evaluate(candidates, [("static_validity", static_validity_gate), *extra_gates])
    for item in accepted:
        if "ceiling_enclosure" in item.get("gate_evidence", {}):
            item["interior_evidence"] = dict(item["gate_evidence"]["ceiling_enclosure"])
        item["descriptor"] = extract_descriptor(item, extractor)
    if bool(triggers.get("descriptor_scene_change_enabled", triggers.get("scene_change_enabled", True))):
        previous_by_route: dict[str, Mapping[str, Any]] = {}
        retained = []
        descriptor_suppressed = []
        descriptor_thresholds = triggers.get("descriptor_change_thresholds", {})
        for item in accepted:
            previous = previous_by_route.get(item["route_id"])
            previous_by_route[item["route_id"]] = item
            if "descriptor_probe" not in item["triggers"]:
                retained.append(item)
            elif previous is not None and _descriptor_scene_changed(previous, item, descriptor_thresholds):
                item["triggers"] = ["descriptor_scene_change"]
                retained.append(item)
            else:
                descriptor_suppressed.append({**item, "gate": "descriptor_scene_change",
                                              "reason": "descriptor_change_threshold_not_crossed"})
        accepted = retained
        ledger.accepted = list(retained)
        ledger.rejected.extend(descriptor_suppressed)
    if bool(config.get("runtime_evidence_required", False)):
        fixed_path_order = selection.get("method") == "fixed_path_order"
        if extractor is None or (not extra_gates and not fixed_path_order):
            raise RuntimeError("recorded-path preparation requires runtime gates and descriptor extractor")
        required = tuple(config.get("required_descriptor_fields", (
            "depth_median_m", "enclosure_score", "fine_texture_score",
            "predicted_saturation_risk")))
        missing = [{"completion_key": item.get("completion_key"),
                    "fields": [field for field in required
                               if field not in item["descriptor"]["values"]]}
                   for item in accepted]
        missing = [item for item in missing if item["fields"]]
        if missing:
            raise RuntimeError(f"required runtime descriptor evidence unavailable: {missing[:3]}")
    orientation = config.get("orientation_augmentation", {})
    def augmentation_gate(item: Mapping[str, Any]) -> GateResult:
        evidence = {}
        for name, gate in extra_gates:
            outcome = gate(item)
            evidence[name] = dict(outcome.evidence)
            if not outcome.accepted:
                return GateResult(False, outcome.reason, evidence)
        return GateResult(True, "accepted", evidence)
    # Generate and validate augmentations before selection.  They therefore
    # compete on the same descriptors and deterministic tie-breaks as forward
    # candidates, instead of being appended beyond an already-full target.
    selection_pool, orientation_suppressed = augment_orientations(
        accepted, enabled=bool(orientation.get("enabled", False)),
        side_angle_degrees=float(orientation.get("side_angle_degrees", 35)),
        diversity_threshold=float(orientation.get("diversity_threshold", .15)),
        gate=augmentation_gate if extra_gates else None,
        extractor=extractor)
    target_spec = selection["target_per_environment"]
    target = int(target_spec[environment_id] if isinstance(target_spec, Mapping) else target_spec)
    method = selection.get("method", "stratified_farthest_point")
    if method == "fixed_path_order":
        ordered = sorted(selection_pool,
                         key=lambda item: (item["route_id"], float(item["path_distance_m"]),
                                           item["pose_sha256"]))
        selected = ordered[:target]
        selector_rejections = [
            {**item, "reason": "target_reached",
             "selection": {"selected": False, "algorithm": "fixed_path_order.v1"}}
            for item in ordered[target:]
        ]
        for rank, item in enumerate(selected):
            item["selection"] = {"selected": True, "rank": rank,
                                 "algorithm": "fixed_path_order.v1"}
    else:
        selected, selector_rejections = select_diverse(
            selection_pool, target, seed=int(selection.get("seed", 0)),
            minimum_path_distance_m=float(selection.get("minimum_path_distance_m", 1.5)),
            duplicate_distance=float(selection.get("duplicate_distance", 0.02)))
    split_config = config.get("splits", {})
    explicit_assignments = dict(split_config.get("routes", {}))
    default_split = split_config.get("default", "train")
    if default_split not in ("train", "validation", "test"):
        raise ValueError("recorded-path default split must be train, validation, or test")
    assignments = {route.route_id: explicit_assignments.get(route.route_id, default_split)
                   for route in routes}
    replacements = [item for item in selector_rejections if item.get("reason") == "target_reached"]
    capturable = selected + replacements
    validate_route_splits(assignments, capturable)
    for item in capturable:
        item["split"] = assignments[item["route_id"]]
    overlap = split_overlap_report(selected, units_per_meter=units)
    ledger.write(root / "candidate_ledger.json")
    selection_record = {"selector_version": SELECTOR_VERSION, "seed": int(selection.get("seed", 0)),
                        "thresholds": dict(selection), "routes": [
                            {"route_id": route.route_id, "source_path": str(route.source), "sha256": route.sha256,
                             "environment_id": route.environment_id, "map_path": route.map_path,
                             "source_provenance": dict(route.source_provenance)}
                            for route in routes], "selected": selected, "rejected": selector_rejections,
                        "orientation_suppressed": orientation_suppressed,
                        "split_overlap": overlap,
                        "validation_freeze": {"route_assignments": assignments,
                                              "route_sha256": {route.route_id: route.sha256 for route in routes}}}
    _atomic_json(root / "pose_selection.json", selection_record)
    if len(selected) != target:
        raise RuntimeError(f"{environment_id}: selected exactly {target} poses required, found {len(selected)}; "
                           f"diagnostics: {root / 'candidate_ledger.json'}, "
                           f"{root / 'pose_selection.json'}")
    if overlap["state"] != "pass":
        raise ValueError(f"recorded-path split overlap detected: {overlap['overlaps'][:3]}")
    outputs = write_coverage_outputs(root, accepted, selected)
    return {"environment_id": environment_id, "map_path": map_path, "routes": selection_record["routes"],
            "selected": selected, "candidate_count": len(candidates), "accepted_count": len(accepted),
            "replacement_candidates": replacements,
            "selection_identity": [{"completion_key": item["completion_key"],
                                    "pose_sha256": item["pose_sha256"], "route_id": item["route_id"],
                                    "split": item["split"]} for item in capturable],
            "rejected_count": len(ledger.rejected) + len(selector_rejections), "outputs": outputs}
