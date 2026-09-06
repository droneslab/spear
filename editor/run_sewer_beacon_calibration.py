#!/usr/bin/env python3
"""Source-editor entry point for one neutral-planar Bayer calibration cell."""

from __future__ import annotations

import argparse
import hashlib
import math
import os
from pathlib import Path
import sys


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.fspath(REPO / "python"))
sys.path.insert(0, os.fspath(REPO / "examples" / "flashlight"))

import spear
import path_recording
import render_recorded_path


MAP_PATH = "/Game/ASewerage/Maps/Sewerage"
FORMAT_TRUTH = "renderer_scene_color_hdr_then_rggb_sample"
INNER_SWEEP = (29.0, 28.0, 27.0, 26.0)


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--spear-config", required=True)
    known, render_argv = parser.parse_known_args(argv)
    original_get_config = spear.get_config
    config_path = os.path.realpath(known.spear_config)

    def source_editor_config(*_args, **_kwargs):
        return original_get_config(user_config_files=[config_path])

    args = render_recorded_path.parse_args(render_argv)
    if (not args.square_pixel_preserve_hfov
            or args.effective_aspect_contract
            != "square_pixels_preserve_hfov_derive_vfov"):
        raise RuntimeError("planar calibration requires square-pixel preserve-HFOV projection truth")
    if (not args.planar_calibration_target or not args.disable_scene_lights
            or args.indirect_lighting_intensity != 0.0):
        raise RuntimeError("planar calibration requires neutral target, scene lights off, and indirect=0")
    if (args.width, args.height, args.outer_cone_angle, args.max_frames) != (1920, 1280, 30.0, 1):
        raise RuntimeError("planar calibration requires one 1920x1280 frame and exact 30-degree support")
    if (args.camera_hfov != 63.0 or args.map_path != MAP_PATH or args.fps != 10.0
            or args.inner_cone_angle not in INNER_SWEEP):
        raise RuntimeError("planar calibration requires Sewerage, 63-degree HFOV, 10 Hz, and bounded inner sweep")
    if (args.rgb_format != "bayer_rggb16le"
            or args.rgb_capture_source != "scene-capture"
            or args.format_truth != FORMAT_TRUTH or not args.disable_render_history):
        raise RuntimeError("planar calibration requires history-free scene-capture Bayer truth")
    if args.source_k not in (0.0, 1.0) or not args.disable_auto_exposure:
        raise RuntimeError("planar calibration requires fixed exposure and paired k=0/k=1")
    if (args.calibrated_reference_intensity != 250.0
            or args.intensity != args.source_k * args.calibrated_reference_intensity
            or args.disable_flashlight != (args.source_k == 0.0)):
        raise RuntimeError("planar calibration light command does not match its declared k state")
    if (args.flashlight_profile != "clid_planar_calibration_60_full"
            or args.attenuation_radius != 2000.0
            or args.synthetic_bayer_fixed_global_gain != 4096.0
            or args.planar_target_distance_cm not in (300.0, 400.0, 500.0)
            or args.planar_target_width_cm != 1400.0
            or args.planar_target_height_cm != 1000.0
            or args.planar_target_thickness_cm != 1.0):
        raise RuntimeError("planar calibration profile, target geometry, attenuation, or gain was overridden")
    required_radius = args.planar_target_distance_cm / math.cos(math.radians(30.0))
    if args.attenuation_radius < required_radius:
        raise RuntimeError("planar calibration attenuation does not cover the 30-degree footprint edge")
    if required_radius / args.attenuation_radius > 0.30:
        raise RuntimeError("planar calibration attenuation margin is not effectively flat")
    digest = _sha256(args.path_file)
    if args.input_digest != digest:
        raise RuntimeError("planar calibration pose digest is missing or mismatched")
    recorded_path = path_recording.read_recorded_path(path_file=args.path_file)
    if _sha256(args.path_file) != digest or len(recorded_path["samples"]) != 1:
        raise RuntimeError("planar calibration requires one immutable source pose")
    try:
        spear.get_config = source_editor_config
        return render_recorded_path.run_render(args=args)
    finally:
        spear.get_config = original_get_config


if __name__ == "__main__":
    raise SystemExit(main())
