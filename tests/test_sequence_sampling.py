import unittest
import numpy as np
from unittest import mock
from test_integrated_stereo_capture import IntegratedCaptureTests
import sequence_sampling as sampling


class SequenceSamplingTests(unittest.TestCase):
    def test_audit_rejects_missing_gpu_sample(self):
        from component_sequence_audit import gpu_mean_receipts
        from test_integrated_stereo_capture import record
        runtime = {}
        for power in (0,30,50,70,100):
            rows = []
            for i in range(8):
                item = record(i)
                evidence = dict(mean_samples=i+1,readbacks=dict(capture_transaction_identity=dict(actual=i)))
                if i < 7:
                    evidence['output_kind'] = 'render_only'
                item.update(power_percent=power,capture_runtime_evidence=dict(left=evidence,right=evidence))
                rows.append(item)
            runtime[str(power)] = dict(sampling=dict(contract='spear.sequence_gpu_mean.v1',samples=8,
                records=rows,mean_rgb_sha256=dict(left='ab'*32,right='cd'*32)))
        gpu_mean_receipts(dict(runtime=runtime),False)
        rows[5]['capture_runtime_evidence']['right']['mean_samples'] = 4
        with self.assertRaisesRegex(ValueError,'transaction mismatch'):
            gpu_mean_receipts(dict(runtime=runtime),False)

    def test_gpu_mean_reads_only_final_transaction(self):
        session = IntegratedCaptureTests().session()
        session.gpu_mean = True
        capture = session.capture
        calls = []
        def mock_native(pose,power,pixels,mean_index):
            calls.append((pixels,mean_index))
            _,record,arrays = capture(pose,power)
            return None,record,arrays if mean_index == 7 else {}
        session.capture = mock_native
        linear,record,mean,evidence = sampling.capture_mean(session,{},0,8,original_only=True)
        self.assertEqual(calls,[('render_only',i) for i in range(7)] + [('original',7)])
        self.assertEqual(record['transaction_identity'],8)
        self.assertEqual(len(evidence['records']),8)
        self.assertNotIn('constituent_array_sha256',evidence)
        self.assertEqual(len(evidence['mean_rgb_sha256']['left']),64)
        np.testing.assert_array_equal(mean['left'],3.)
        np.testing.assert_array_equal(linear['left'],3.)
        with self.assertRaises(ValueError):
            sampling.capture_mean(session,{},0,4,original_only=True)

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
