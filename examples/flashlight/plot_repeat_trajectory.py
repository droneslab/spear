#
# Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
# Copyright (c) 2022 Intel. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
#

from __future__ import annotations

import argparse
import os
import sys

import numpy as np


DEFAULT_POSES_RELATIVE_PATH = os.path.join("trajectory", "kitti", "poses.txt")
DEFAULT_OUTPUT_RELATIVE_PATH = os.path.join("trajectory", "trajectory_plot.png")


class PoseFileError(ValueError):
    pass


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Plot a top-down trajectory image from a repeat output directory's "
            "KITTI odometry poses.txt file."))
    parser.add_argument(
        "output_dir",
        help=(
            "Repeat output directory, for example /tmp/shopping_mall_replay_beacon_x6. "
            f"The default input is <output-dir>/{DEFAULT_POSES_RELATIVE_PATH}."))
    parser.add_argument(
        "--poses-file",
        default=None,
        help=(
            "Path to a KITTI odometry poses.txt file. Defaults to "
            f"<output-dir>/{DEFAULT_POSES_RELATIVE_PATH}."))
    parser.add_argument(
        "--output",
        default=None,
        help=(
            "PNG output path. Defaults to "
            f"<output-dir>/{DEFAULT_OUTPUT_RELATIVE_PATH}."))
    parser.add_argument(
        "--dpi",
        type=int,
        default=150,
        help="Output image DPI. Default: %(default)s.")
    parser.add_argument(
        "--title",
        default=None,
        help="Optional plot title. Defaults to the repeat output directory name.")
    return parser.parse_args(argv)


def get_default_poses_file(output_dir):
    return os.path.join(output_dir, DEFAULT_POSES_RELATIVE_PATH)


def get_default_plot_file(output_dir):
    return os.path.join(output_dir, DEFAULT_OUTPUT_RELATIVE_PATH)


def load_kitti_poses(poses_file):
    if not os.path.exists(poses_file):
        raise PoseFileError(
            f"KITTI poses file not found: {poses_file}. "
            "Enable trajectory.kitti_poses in the repeat dataset config or pass --poses-file.")
    if not os.path.isfile(poses_file):
        raise PoseFileError(f"KITTI poses path is not a file: {poses_file}")

    rows = []
    with open(poses_file, "r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split()
            if len(parts) != 12:
                raise PoseFileError(
                    f"Malformed KITTI poses file {poses_file}: line {line_number} "
                    f"has {len(parts)} values, expected 12.")
            try:
                rows.append([float(part) for part in parts])
            except ValueError as exc:
                raise PoseFileError(
                    f"Malformed KITTI poses file {poses_file}: line {line_number} "
                    "contains a non-numeric value.") from exc

    if not rows:
        raise PoseFileError(f"KITTI poses file is empty: {poses_file}")

    poses = np.asarray(rows, dtype=np.float64)
    if poses.ndim != 2 or poses.shape[1] != 12:
        raise PoseFileError(
            f"Malformed KITTI poses file {poses_file}: expected an Nx12 matrix, got shape {poses.shape}.")
    if not np.all(np.isfinite(poses)):
        raise PoseFileError(f"Malformed KITTI poses file {poses_file}: values must all be finite.")
    return poses


def get_top_down_translation_xy(poses):
    translations = poses[:, [3, 7, 11]]
    return translations[:, 0], translations[:, 2]


def _pad_axis_limits(values):
    min_value = float(np.min(values))
    max_value = float(np.max(values))
    if min_value == max_value:
        padding = 0.5 if min_value == 0.0 else max(abs(min_value) * 0.05, 0.5)
        return min_value - padding, max_value + padding
    padding = (max_value - min_value) * 0.05
    return min_value - padding, max_value + padding


def _import_pyplot():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError(
            "matplotlib is required to write trajectory plots. Install it with "
            "`python -m pip install matplotlib` or install the examples plotting dependencies.") from exc
    return plt


def plot_kitti_trajectory(poses, output_file, title=None, dpi=150):
    if dpi <= 0:
        raise ValueError("dpi must be positive.")

    x_values, z_values = get_top_down_translation_xy(poses)
    plt = _import_pyplot()
    fig, ax = plt.subplots(figsize=(8, 8))
    try:
        ax.plot(x_values, z_values, color="#1f77b4", linewidth=1.8, marker=".", markersize=3)
        ax.scatter([x_values[0]], [z_values[0]], color="#2ca02c", s=70, label="start", zorder=3)
        ax.scatter([x_values[-1]], [z_values[-1]], color="#d62728", s=70, label="end", zorder=3)
        ax.set_xlabel("KITTI x translation (m)")
        ax.set_ylabel("KITTI z translation (m)")
        ax.set_title(title or "Repeat trajectory")
        ax.grid(True, color="#d0d0d0", linewidth=0.7, alpha=0.8)
        ax.legend(loc="best")
        ax.set_xlim(*_pad_axis_limits(x_values))
        ax.set_ylim(*_pad_axis_limits(z_values))
        ax.set_aspect("equal", adjustable="box")
        fig.tight_layout()

        output_dir = os.path.dirname(os.path.abspath(output_file))
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
        fig.savefig(output_file, dpi=dpi)
    finally:
        plt.close(fig)

    return output_file


def main(argv=None):
    args = parse_args(argv)
    output_dir = os.path.realpath(args.output_dir)
    poses_file = os.path.realpath(args.poses_file or get_default_poses_file(output_dir))
    output_file = os.path.realpath(args.output or get_default_plot_file(output_dir))
    title = args.title if args.title is not None else os.path.basename(output_dir)

    try:
        poses = load_kitti_poses(poses_file)
        plot_kitti_trajectory(
            poses=poses,
            output_file=output_file,
            title=title,
            dpi=args.dpi)
    except (PoseFileError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Wrote trajectory plot: {output_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
