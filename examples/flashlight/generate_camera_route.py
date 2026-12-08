#!/usr/bin/env python3
# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Generate a bounded, collision-checked camera route without saving map assets.

Locations in the saved route are Unreal centimeters; requested lengths, camera
height, and speed use meters and seconds. Replay consumes the saved route rather
than sampling new navigation points. No robot dynamics or map coverage is implied.
"""

import argparse
import math
import os
from pathlib import Path
import sys
import time

import numpy as np
import spear

import path_recording


def _point(value):
    return {axis: float(component) for axis, component in zip(("X", "Y", "Z"), value)}


def _polyline(points, spacing_cm):
    result = [np.asarray(points[0], dtype=float)]
    for end in points[1:]:
        start = result[-1]
        distance = float(np.linalg.norm(np.asarray(end) - start))
        steps = max(1, math.ceil(distance/spacing_cm))
        result.extend(start + (np.asarray(end) - start)*i/steps for i in range(1, steps + 1))
    return result


def validate_limits(length_m, speed_mps, camera_height_m, max_attempts):
    if any(not math.isfinite(value) or value <= 0 for value in
           (length_m, speed_mps, camera_height_m)) or max_attempts < 2:
        raise ValueError("Route length, speed, height, and attempt budget must be positive")


def generate_document(query, environment, map_path, length_m=10.0, speed_mps=0.5,
                      camera_height_m=1.0, seed=0, max_attempts=256):
    """Use an injectable navigation query; publish only a fully checked route."""
    validate_limits(length_m, speed_mps, camera_height_m, max_attempts)
    bounds = sorted(query.bounds(), key=lambda item: tuple(np.concatenate(item)))
    if not bounds:
        raise RuntimeError("No colliding map bounds; teach a route or repair map collision")
    rng = np.random.default_rng(seed)
    points = []
    floor_start = None
    distance_cm = 0.0
    rejections = {"projection": 0, "disconnected": 0, "clearance": 0}
    attempts = 0
    while attempts < max_attempts and distance_cm < length_m*100.0:
        attempts += 1
        origin, extent = bounds[int(rng.integers(len(bounds)))]
        proposal = np.asarray(origin) + rng.uniform(-1.0, 1.0, 3)*np.asarray(extent)
        target = query.project(proposal)
        if target is None:
            rejections["projection"] += 1
            continue
        target = np.asarray(target, dtype=float)
        if target.shape != (3,) or not np.isfinite(target).all():
            raise RuntimeError("Navigation returned an invalid projected point")
        if floor_start is None:
            camera = query.camera_point(target, camera_height_m*100.0)
            if camera is None or not query.clear(camera, camera):
                rejections["clearance"] += 1
                continue
            points = [np.asarray(camera, dtype=float)]
            floor_start = target
            continue
        path = query.path(floor_start, target)
        if path is None or len(path) < 2:
            rejections["disconnected"] += 1
            continue
        dense = _polyline(path, 20.0)
        if np.linalg.norm(dense[0] - floor_start) > 5.0 or np.linalg.norm(dense[-1] - target) > 5.0:
            rejections["disconnected"] += 1
            continue
        cameras = [query.camera_point(point, camera_height_m*100.0) for point in dense]
        if any(point is None for point in cameras):
            rejections["clearance"] += 1
            continue
        cameras = [points[-1], *[np.asarray(point, dtype=float) for point in cameras[1:]]]
        if not all(query.clear(start, end) for start, end in zip(cameras, cameras[1:])):
            rejections["clearance"] += 1
            continue
        for end in cameras[1:]:
            start = points[-1]
            segment = float(np.linalg.norm(end - start))
            if segment < 1.e-6:
                continue
            remaining = length_m*100.0 - distance_cm
            if segment >= remaining:
                points.append(start + (end - start)*remaining/segment)
                distance_cm += remaining
                break
            points.append(end)
            distance_cm += segment
        floor_start = target
    if len(points) < 2 or distance_cm + 1.e-6 < length_m*100.0:
        raise RuntimeError(f"Only {distance_cm/100.0:.2f} m of safe connected route after "
                           f"{attempts} attempts; rebuild navigation or teach a route. {rejections}")
    samples = []
    traveled_cm = 0.0
    for index, location in enumerate(points):
        if index:
            traveled_cm += float(np.linalg.norm(location - points[index - 1]))
        direction = points[min(index + 1, len(points) - 1)] - points[max(0, index - 1)]
        yaw = math.degrees(math.atan2(direction[1], direction[0]))
        samples.append({"index": index, "time_seconds": traveled_cm/(100.0*speed_mps),
                        "camera": {"camera_location": _point(location),
                                   "camera_rotation": {"Pitch": 0.0, "Yaw": yaw, "Roll": 0.0}},
                        "annotations": {}})
    document = {
        "schema_version": path_recording.SCHEMA_VERSION,
        "type": path_recording.DOCUMENT_TYPE,
        "map": environment, "map_path": map_path,
        "created_at": path_recording.utc_timestamp(),
        "generator": {"name": "spear.navigation_camera_route.v1", "seed": int(seed),
                      "length_m": length_m, "speed_mps": speed_mps,
                      "camera_height_m": camera_height_m, "attempts": attempts,
                      "max_attempts": max_attempts, "rejections": rejections,
                      "location_units_per_meter": 100,
                      "clearance": "swept calibrated-rig bounding sphere; frozen geometry"},
        "recording_settings": {"source": "automatic_navigation", "location_units_per_meter": 100},
        "samples": samples, "capture_channels": [], "manual_poses": {"count": 0}}
    path_recording.finalize_recorded_path_document(document)
    path_recording.validate_recorded_path(document)
    return document


class RuntimeNavigation:
    def __init__(self, instance, game, calibration, timeout_seconds=120.0):
        import clid_sim_capture as capture
        import sewer_stereo_raw as stereo
        self.instance = instance
        self.game = game
        self.capture = capture
        self.deadline = time.monotonic() + timeout_seconds
        self.diagnostics = {}
        self.nav = self._query(lambda: capture._navigation_data(game, self.diagnostics))
        if self.nav is None:
            raise RuntimeError("No navigation data; add/rebuild navmesh or teach a route")
        self.library = self._query(lambda: game.get_unreal_object(uclass="UNavigationSystemV1"))
        while self._query(lambda: self.library.call("IsNavigationBeingBuilt", as_value=True)):
            self._check_deadline()
            instance.step(num_frames=1)
        pose = {"location": {axis: 0.0 for axis in "xyz"},
                "rotation": {"pitch": 0.0, "yaw": 0.0, "roll": 0.0}}
        anchors = stereo.stereo_eye_poses(pose, calibration)
        origin = np.array([anchors["left"]["location"][axis] for axis in "xyz"])
        self.radius_cm = 30.0 + max(np.linalg.norm(
            np.array([anchors[name]["location"][axis] for axis in "xyz"]) - origin)
            for name in ("right", "light"))

    def _check_deadline(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError("Automatic route query deadline exceeded; teach a route or repair navigation")

    def _query(self, operation):
        self._check_deadline()
        return self.capture._prepare_recorded_path_in_frame(
            self.instance, self.game, "automatic_route",
            lambda _instance, _game, _environment, *, count: operation(), 1)

    def bounds(self):
        return self._query(lambda: self.capture._world_actor_bounds(self.game, self.diagnostics))

    def project(self, point):
        result = self._query(lambda: self.library.call("K2_ProjectPointToNavigation", args={
            "Point": _point(point), "NavData": spear.to_ptr(handle=spear.to_handle(obj=self.nav)),
            "FilterClass": spear.to_ptr(handle=0),
            "QueryExtent": {"X": 150.0, "Y": 150.0, "Z": 500.0}}, as_dict=True))
        if result.get("ReturnValue"):
            return self.capture._vector_value(result.get("ProjectedLocation"))
        else:
            return None

    def path(self, start, end):
        def find():
            handle = self.library.call("FindPathToLocationSynchronously", args={
                "PathStart": _point(start), "PathEnd": _point(end),
                "PathfindingContext": spear.to_ptr(handle=spear.to_handle(obj=self.nav)),
                "FilterClass": spear.to_ptr(handle=0)}, as_handle=True)
            if not handle:
                return None
            path = self.game.get_unreal_object(uobject=handle)
            if not path.call("IsValid", as_value=True) or path.call("IsPartial", as_value=True):
                return None
            return [self.capture._vector_value(value) for value in path.PathPoints.get()]
        return self._query(find)

    def camera_point(self, floor, height_cm):
        def supported():
            trace = self.capture._line_trace(self.game, floor + np.array([0.0, 0.0, 25.0]),
                                             floor - np.array([0.0, 0.0, 100.0]))
            point = self.capture._hit_point_from_trace(trace)
            normal = self.capture._hit_normal_from_trace(trace)
            if point is None or normal is None or normal[2] < 0.5 or abs(point[2] - floor[2]) > 50.0:
                return None
            else:
                return point + np.array([0.0, 0.0, height_cm])
        return self._query(supported)

    def clear(self, start, end):
        result = self._query(lambda: self.capture._sphere_trace(self.game, start, end, self.radius_cm))
        return not bool(result["ReturnValue"]) and not self.capture._trace_blocks(result)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("environment")
    parser.add_argument("--path-file", required=True)
    parser.add_argument("--length-m", type=float, default=10.0)
    parser.add_argument("--speed-mps", type=float, default=0.5)
    parser.add_argument("--camera-height-m", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-attempts", type=int, default=256)
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    parser.add_argument("--rig")
    parser.add_argument("--editor")
    args = parser.parse_args(argv)
    target = Path(os.path.realpath(args.path_file))
    if target.exists():
        raise ValueError("Route output exists; choose a fresh path file")
    if Path("/mnt/share/nas") in target.parents:
        raise ValueError("Use a local route output directory")
    if not math.isfinite(args.timeout_seconds) or args.timeout_seconds <= 0:
        raise ValueError("timeout-seconds must be finite and positive")
    validate_limits(args.length_m, args.speed_mps, args.camera_height_m, args.max_attempts)
    import clid_sim_capture as capture
    import sewer_stereo_raw as stereo
    environment = capture.dataset.EnvironmentSpec.from_id(args.environment)
    rig = Path(args.rig) if args.rig else capture.DEFAULT_RIG
    editor = Path(args.editor) if args.editor else capture.DEFAULT_EDITOR
    calibration = stereo.load_calibration(str(rig))
    instance = None
    try:
        instance, game, _ = capture._make_runtime(environment, capture.CapturePolicy(), rig, editor)
        query = RuntimeNavigation(instance, game, calibration, args.timeout_seconds)
        document = generate_document(query, args.environment, environment.map_path,
                                     args.length_m, args.speed_mps, args.camera_height_m,
                                     args.seed, args.max_attempts)
        document["generator"]["navigation"] = query.diagnostics
        print(f"Writing route: {target}", flush=True)
        path_recording.write_recorded_path_document(str(target), document)
    finally:
        if instance is not None:
            primary_active = sys.exc_info()[0] is not None
            try:
                instance.close()
            except Exception:
                if not primary_active:
                    raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
