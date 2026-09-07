from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import export_beacon_ies as ies


class BeaconIESTests(unittest.TestCase):
    def test_profile_has_center_anchor_monotonic_tail_and_no_backward_light(self):
        angles=np.arange(181.)
        profile=ies.radial_distribution(33.18,2.2,angles)
        self.assertEqual(profile[0],1.)
        self.assertTrue(np.all(np.diff(profile)<=0))
        self.assertTrue(np.all(profile[90:]==0))
        half=33.18*np.log(2)**(1/4.4)
        self.assertAlmostEqual(ies.radial_distribution(33.18,2.2,[half])[0],.5)

    def test_file_matrix_and_photometric_units(self):
        body=ies.ies_text(33.18,2.2).split('TILT=NONE\n')[1].split()
        self.assertEqual([int(body[i]) for i in (0,3,4,5,6)],[1,181,1,1,2])
        angles=np.asarray(body[13:194],float)
        np.testing.assert_equal(angles,np.arange(181))
        self.assertEqual(float(body[194]),0.)
        values=np.asarray(body[195:],float)
        self.assertEqual(len(values),181)
        self.assertEqual(values[0],3400.)
        self.assertEqual(values[-1],0.)

    def test_invalid_parameters_rejected(self):
        for width,shape in ((0,2),(30,-1),(float('nan'),2)):
            with self.assertRaises(ValueError):
                ies.ies_text(width,shape)

    def test_compensation_preserves_center_and_undoes_texture_sample_shift(self):
        values=np.array(ies.ies_text(33.18,2.2,True).split('TILT=NONE\n')[1].split()[195:],float)
        self.assertEqual(values[0],3400.)
        # Reproduce importer grid and normalized-coordinate bilinear sampling.
        grid=np.arange(256)*180/256
        tex=np.interp(grid,np.arange(181),values)/3400
        angles=np.linspace(5,38,80)
        observed=np.interp(angles*256/180-.5,np.arange(256),tex)
        expected=ies.radial_distribution(33.18,2.2,angles)
        self.assertLess(np.max(np.abs(observed-expected)/expected),.004)


if __name__=='__main__': unittest.main()
