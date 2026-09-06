#!/usr/bin/env python3
"""Source-editor entry point for the Sewer beacon replay.

Binary generation and process execution are intentionally outside this source
automation file's responsibility.  The workflow planner prints this command;
an Experimenter may execute it against the approved source editor build.
"""

from __future__ import annotations

import argparse
import hashlib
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
APPROVED_INNER_HALF_ANGLE_DEGREES = 26.0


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
    config_path = os.path.realpath(known.spear_config)
    original_get_config = spear.get_config

    def source_editor_config(*_args, **_kwargs):
        return original_get_config(user_config_files=[config_path])

    args = render_recorded_path.parse_args(render_argv)
    if not args.square_pixel_preserve_hfov:
        raise RuntimeError("Sewer capture requires square-pixel preserve-HFOV projection truth")
    if args.effective_aspect_contract != "square_pixels_preserve_hfov_derive_vfov":
        raise RuntimeError("Sewer capture requires the declared square-pixel aspect contract")
    if (args.width != 1920 or args.height != 1280 or args.camera_hfov != 63.0
            or args.outer_cone_angle != 30.0):
        raise RuntimeError("Sewer capture requires 1920x1280 and exact 30-degree outer half-angle")
    if (args.map_path != MAP_PATH or args.fps != 10.0
            or args.inner_cone_angle != APPROVED_INNER_HALF_ANGLE_DEGREES):
        raise RuntimeError(
            "Sewer production capture requires the Sewerage map, 10 Hz, and approved 26-degree inner cone")
    if (args.rgb_format != "bayer_rggb16le"
            or args.rgb_capture_source != "scene-capture"
            or args.format_truth != FORMAT_TRUTH
            or not args.disable_auto_exposure or not args.disable_render_history):
        raise RuntimeError("Sewer capture requires fixed-exposure history-free scene-capture Bayer truth")
    if args.source_k not in (0.0, 1.0):
        raise RuntimeError("Sewer capture supports production k=1 or paired diagnostic k=0 only")
    if (args.calibrated_reference_intensity != 1500.0 or args.intensity != 1500.0
            or args.disable_flashlight != (args.source_k == 0.0)):
        raise RuntimeError("Sewer capture light command does not match its declared k state")
    if (args.flashlight_profile != "clid_collection_60_full"
            or args.attenuation_radius != 650.0
            or args.synthetic_bayer_fixed_global_gain != 4096.0):
        raise RuntimeError("Sewer capture profile, attenuation, or Bayer gain was overridden")
    # Fail before configuring or launching Unreal unless the immutable
    # trajectory is exactly the complete production sequence.
    digest = _sha256(args.path_file)
    if args.input_digest != digest:
        raise RuntimeError("Sewer capture path digest is missing or mismatched")
    recorded_path = path_recording.read_recorded_path(path_file=args.path_file)
    if _sha256(args.path_file) != digest:
        raise RuntimeError("Sewer capture path mutated during preflight")
    if len(recorded_path["samples"]) != 595 or args.max_frames != 595:
        raise RuntimeError("Sewer capture requires exactly 595 source poses and --max-frames=595")
    try:
        spear.get_config = source_editor_config
        return render_recorded_path.run_render(args=args)
    finally:
        spear.get_config = original_get_config


if __name__ == "__main__":
    raise SystemExit(main())
