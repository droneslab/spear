# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import importlib.util
from contextlib import contextmanager
from pathlib import Path
import unittest

import numpy as np

SOURCE = Path(__file__).resolve().parents[1]/'examples/flashlight/clid_scout_session.py'
SPEC = importlib.util.spec_from_file_location('clid_scout_session', SOURCE)
scout = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scout)


class ScoutDepthTests(unittest.TestCase):
    def test_interrupt_completes_frame_before_rethrow(self):
        calls = []
        class Instance:
            @contextmanager
            def begin_frame(self):
                calls.append('begin')
                yield
            @contextmanager
            def end_frame(self, single_step):
                calls.append('end')
                yield
        def interrupted():
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            scout.paired_frame(Instance(), interrupted)
        self.assertEqual(calls,['begin','end'])

    def test_scaled_calibration_preserves_pixel_center_rays(self):
        camera = {'image_size':[1920,1200], 'K':[[1450,0,960],[0,1450,600],[0,0,1]], 'D':[0,0,0,0,0]}
        warp = scout.scout_warp(camera)
        self.assertEqual((warp['target_width'],warp['target_height']), (480,300))
        self.assertAlmostEqual(warp['target_K'][0,0],362.5)
        self.assertAlmostEqual(warp['target_K'][0,2],239.625)
        self.assertTrue(np.all(np.isfinite(warp['map_x'])))

    def test_known_plane_passes_but_constant_near_plane_fails(self):
        values = [ {'rendered_depth_m':2.0,'collision_depth_m':2.0} for unused in range(9) ]
        self.assertTrue(scout.compare_depth_samples(values)['accepted'])
        for row in values:
            row['rendered_depth_m'] = 0.2998
        result = scout.compare_depth_samples(values)
        self.assertFalse(result['accepted'])
        self.assertEqual(result['failure_kind'],'backend_invalid')
        values[0]['rendered_depth_m'] = 8.0
        self.assertEqual(scout.compare_depth_samples(values)['failure_kind'],'local_geometry_disagreement')

    def test_requires_correspondences_and_robust_agreement(self):
        values = [ {'rendered_depth_m':2.0,'collision_depth_m':None} for unused in range(9) ]
        self.assertFalse(scout.compare_depth_samples(values)['accepted'])
        for row in values[:3]:
            row['collision_depth_m'] = 2.0
        self.assertTrue(scout.compare_depth_samples(values)['accepted'])
        values[0]['rendered_depth_m'] = 8.0
        self.assertTrue(scout.compare_depth_samples(values)['accepted'])
        values[1]['rendered_depth_m'] = 8.0
        self.assertFalse(scout.compare_depth_samples(values)['accepted'])
        invalid = [ {'rendered_depth_m':0.2,'collision_depth_m':-4.0} for unused in range(9) ]
        self.assertFalse(scout.compare_depth_samples(invalid)['accepted'])


if __name__ == '__main__':
    unittest.main()
