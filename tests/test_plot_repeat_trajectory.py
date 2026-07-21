import importlib.util
import os
import sys
import tempfile
import unittest

import numpy as np


ROOT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
MODULE_FILE = os.path.join(ROOT_DIR, "examples", "flashlight", "plot_repeat_trajectory.py")
SPEC = importlib.util.spec_from_file_location("plot_repeat_trajectory", MODULE_FILE)
plot_repeat_trajectory = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = plot_repeat_trajectory
SPEC.loader.exec_module(plot_repeat_trajectory)


def write_poses_file(poses_file):
    os.makedirs(os.path.dirname(poses_file), exist_ok=True)
    rows = [
        [1, 0, 0, 0.0, 0, 1, 0, 0.0, 0, 0, 1, 0.0],
        [1, 0, 0, 1.5, 0, 1, 0, 0.0, 0, 0, 1, 2.5],
        [1, 0, 0, 3.0, 0, 1, 0, 0.0, 0, 0, 1, 3.5],
    ]
    with open(poses_file, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(" ".join(str(value) for value in row))
            f.write("\n")
    return rows


class PlotRepeatTrajectoryTests(unittest.TestCase):
    def test_default_paths_are_inside_repeat_output_directory(self):
        output_dir = "/tmp/shopping_mall_replay_beacon_x6"

        self.assertEqual(
            plot_repeat_trajectory.get_default_poses_file(output_dir),
            "/tmp/shopping_mall_replay_beacon_x6/trajectory/kitti/poses.txt")
        self.assertEqual(
            plot_repeat_trajectory.get_default_plot_file(output_dir),
            "/tmp/shopping_mall_replay_beacon_x6/trajectory/trajectory_plot.png")

    def test_load_kitti_poses_reads_translation_columns_for_top_down_plot(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            poses_file = os.path.join(tmpdir, "trajectory", "kitti", "poses.txt")
            write_poses_file(poses_file)

            poses = plot_repeat_trajectory.load_kitti_poses(poses_file)
            x_values, z_values = plot_repeat_trajectory.get_top_down_translation_xy(poses)

        self.assertEqual(poses.shape, (3, 12))
        np.testing.assert_allclose(x_values, [0.0, 1.5, 3.0])
        np.testing.assert_allclose(z_values, [0.0, 2.5, 3.5])

    def test_load_kitti_poses_reports_malformed_line(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            poses_file = os.path.join(tmpdir, "poses.txt")
            with open(poses_file, "w", encoding="utf-8") as f:
                f.write("1 2 3\n")

            with self.assertRaisesRegex(
                    plot_repeat_trajectory.PoseFileError,
                    "line 1 has 3 values, expected 12"):
                plot_repeat_trajectory.load_kitti_poses(poses_file)

    @unittest.skipIf(
        importlib.util.find_spec("matplotlib") is None,
        "matplotlib is optional for this repository")
    def test_main_generates_png_from_synthetic_repeat_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            poses_file = os.path.join(tmpdir, "trajectory", "kitti", "poses.txt")
            output_file = os.path.join(tmpdir, "trajectory", "trajectory_plot.png")
            write_poses_file(poses_file)

            exit_code = plot_repeat_trajectory.main([tmpdir])

            self.assertEqual(exit_code, 0)
            self.assertTrue(os.path.exists(output_file))
            self.assertGreater(os.path.getsize(output_file), 0)


if __name__ == "__main__":
    unittest.main()
