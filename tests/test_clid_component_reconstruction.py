# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import clid_component_reconstruction as experiment


class ComponentReconstructionTests(unittest.TestCase):
    def test_four_anchors_recover_known_polynomial_on_heldout_powers(self):
        random = np.random.default_rng(42)
        a = random.uniform(0.01, 0.05, (4,12,16))
        f = random.uniform(0.1, 0.6, a.shape)
        c1 = random.uniform(-0.1, 0.1, a.shape)
        c2 = random.uniform(-0.1, 0.1, a.shape)
        def signal(power):
            q = power/100.0
            return a + q*f + q*(1 - q)*c1 + q*(1 - q)*(2*q - 1)*c2
        anchors = { power:signal(power).astype(np.float32) for power in experiment.FIT_POWERS }
        values = experiment.fit_components(anchors)
        for power in experiment.HELDOUT_POWERS:
            q = power/100.0
            actual = values['A'] + q*values['F'] + q*(1 - q)*values['C1'] + q*(1 - q)*(2*q - 1)*values['C2']
            np.testing.assert_allclose(actual, signal(power), atol=2.e-7, rtol=0)
        self.assertTrue(set(experiment.FIT_POWERS).isdisjoint(experiment.HELDOUT_POWERS))

    def test_two_anchor_model_does_not_use_intermediate_truth(self):
        values = experiment.fit_components({0:np.ones((4,2,2)), 100:np.full((4,2,2), 3)}, corrected=False)
        np.testing.assert_array_equal(values['F'], 2)
        np.testing.assert_array_equal(values['C1'], 0)
        np.testing.assert_array_equal(values['C2'], 0)

    def test_cfa_packing_preserves_r_g1_g2_b_and_synthetic_scale(self):
        image = np.zeros((4,6,3), np.float16)
        image[0::2,0::2,0] = 1
        image[0::2,1::2,1] = 2
        image[1::2,0::2,1] = 3
        image[1::2,1::2,2] = 4
        actual = experiment.packed_signal(image)
        self.assertEqual(actual.shape, (4,2,3))
        np.testing.assert_allclose(actual[:,0,0], np.arange(1,5)*4096/65535, atol=1.e-8)

    def test_psnr_uses_declared_fixed_range_and_infinity_for_identity(self):
        a = np.zeros((4,4), np.uint16)
        b = np.full_like(a, 10)
        self.assertAlmostEqual(experiment.psnr(a,b,65535), 20*np.log10(65535/10))
        self.assertIsNone(experiment.psnr(a,a,65535))


if __name__ == '__main__':
    unittest.main()
