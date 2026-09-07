from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import fit_wall_response as fit


class WallFitTests(unittest.TestCase):
    def test_recovers_empirical_response_on_known_static_triplets(self):
        radiance=np.linspace(.01,.15,200)
        values=4+(radiance[:,None]*np.asarray(fit.EXPOSURES))**.72
        valid=(values.min(axis=1)>3)&(values.max(axis=1)<240)
        parameters=fit.fit_response(values[valid])
        self.assertAlmostEqual(parameters[0],1/.72,places=4)
        self.assertAlmostEqual(parameters[1],4,places=3)
        self.assertLess(np.abs(fit.response_residual(parameters,values[valid])).max(),1.e-5)

    def test_response_rejects_clipped_or_nonfinite_input(self):
        for value in (0,255,float('nan')):
            samples=np.full((40,3),50.); samples[0,0]=value
            with self.assertRaises(ValueError):
                fit.fit_response(samples)

    def test_conditional_beam_recovery_and_heldout_shape(self):
        x,y=np.meshgrid(np.linspace(-30,30,20),np.linspace(-25,25,20))
        xy=np.column_stack([x.ravel(),y.ravel()])
        known=np.array([3.,-2.,32.,28.,2.])
        signal=fit.angular_profile(xy,known)
        parameters=fit.fit_beam([(xy,signal*5),(xy,signal*9)])
        self.assertTrue(np.allclose(parameters,known,atol=.01))
        self.assertLess(fit.beam_error(xy,signal*2,parameters),.001)

    def test_inverse_does_not_mutate_source(self):
        source=np.array([0,10,100],np.uint8); original=source.copy()
        transformed=fit.inverse_response(source,1.3,2.)
        np.testing.assert_array_equal(source,original)
        self.assertEqual(transformed[0],0)
        self.assertTrue(np.all(np.diff(transformed)>0))

    def test_existing_spot_has_declared_plateau_and_edge(self):
        result=fit.current_spot_profile(np.array([[0.,0.],[26.,0.],[28.,0.],[31.,0.]]))
        self.assertAlmostEqual(result[0],1.)
        self.assertAlmostEqual(result[1],1.)
        self.assertGreater(result[2],0.)
        self.assertLess(result[2],1.)
        self.assertEqual(result[3],0.)

    def test_radial_fit_recovers_shared_width_without_vertical_extrapolation_parameter(self):
        x,y=np.meshgrid(np.linspace(-35,35,20),np.linspace(-20,20,10))
        xy=np.column_stack([x.ravel(),y.ravel()])
        known=np.array([2.,-1.,30.,30.,2.])
        signal=fit.angular_profile(xy,known)
        fitted=fit.fit_beam([(xy,signal)],radial=True)
        np.testing.assert_allclose(fitted,known,atol=.01)


if __name__=='__main__':
    unittest.main()
