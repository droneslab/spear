import unittest
import numpy as np
from unittest import mock
from test_integrated_stereo_capture import IntegratedCaptureTests
import sequence_sampling as sampling


class SequenceSamplingTests(unittest.TestCase):
    def test_supersampling_preserves_centers_and_filters_before_lens_remap(self):
        stereo=sampling.stereo
        camera=dict(K=[[4.,0.,2.],[0.,4.,2.],[0.,0.,1.]],D=[0.]*5)
        with mock.patch.multiple(stereo,WIDTH=4,HEIGHT=4):
            base=stereo.lens_warp(camera,1.5)
            high=stereo.lens_warp(camera,1.5,2)
            self.assertEqual(high['width'],2*base['width'])
            self.assertEqual(high['K'][0,2],base['K'][0,2]*2+.5)
            yy,xx=np.mgrid[:high['height'],:high['width']]
            gradient=np.repeat(((xx-.5)/2)[...,None],3,axis=2)
            np.testing.assert_allclose(stereo.warp_linear_rgb(gradient,high)[...,0],base['map_x'])
            checker=np.repeat(((xx+yy)%2)[...,None],3,axis=2)
            np.testing.assert_allclose(stereo.warp_linear_rgb(checker,high),.5)

    def test_mean_not_last_readback_and_explicit_provenance(self):
        session=IntegratedCaptureTests().session()
        linear,record,mean,evidence=sampling.capture_mean(session,{},0,2)
        np.testing.assert_array_equal(mean['left'],2)
        np.testing.assert_array_equal(linear['left'],2)
        self.assertEqual(record['transaction_identity'],2)
        self.assertEqual(len(evidence['constituent_array_sha256']),2)
        self.assertFalse(evidence['averages_across_route_frames'])
        self.assertFalse(evidence['constituents_retained'])

    def test_duplicate_transaction_and_invalid_count_rejected(self):
        with self.assertRaisesRegex(ValueError,'reused a transaction'):
            sampling.capture_mean(IntegratedCaptureTests().session(duplicate=True),{},0,2)
        for count in (0,17,True):
            with self.assertRaises(ValueError):sampling.capture_mean(None,{},0,count)
