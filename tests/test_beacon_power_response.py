from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import beacon_power_response as power


class PowerTests(unittest.TestCase):
    def test_legacy_stays_linear(self):
        self.assertEqual(power.intensity(50),1700)

    def test_nonlinear_interpolation_and_endpoints(self):
        curve=power.from_training_fractions([[0,.25,.35,.45,.55,.64,.72,.80,.88,.94,1]],'a'*64)
        record=dict(curve=curve,source_sha256='b'*64)
        self.assertEqual(power.intensity(0,record),0)
        self.assertEqual(power.intensity(100,record),3400)
        self.assertAlmostEqual(power.intensity(50,record),2176)
        self.assertAlmostEqual(power.intensity(55,record),2312)

    def test_nonmonotonic_samples_are_pooled(self):
        curve=power.from_training_fractions([[0,.2,.4,.3,.5,.6,.7,.8,.9,.95,1]],'a'*64)
        np.testing.assert_allclose(curve['output_fractions'][2:4],[.35,.35])

    def test_invalid_curve_or_command_rejected(self):
        with self.assertRaises(ValueError):power.intensity(float('nan'))
        curve=power.from_training_fractions([np.linspace(0,1,11)],'a'*64)
        curve['output_fractions'][5]=-.1
        with self.assertRaises(ValueError):power.validate(curve)


if __name__=='__main__':unittest.main()
