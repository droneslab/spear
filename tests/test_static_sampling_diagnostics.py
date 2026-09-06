from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'),str(ROOT/'examples/flashlight')]
import static_sampling_diagnostics as diagnostic
from test_sewer_capture_quality import policy


class SamplingDiagnosticTests(unittest.TestCase):
    def test_disjoint_averages_preserve_originals_without_accepting_dataset(self):
        with tempfile.TemporaryDirectory() as directory:
            index = iter(range(6))
            def capture():
                i = next(index)
                value = 1. if i%2 == 0 else 3.
                return ({e:np.full((2,2,3),value) for e in ('left','right')},dict(index=i),
                        {e:np.full((2,2,4),value,dtype='<f2') for e in ('left','right')})
            output = diagnostic.capture_series(capture,Path(directory)/'sample',6,policy())
            result = diagnostic.analyze_series(output,(1,2))
            self.assertFalse(result['dataset_accepted'])
            self.assertFalse(result['blocks']['1']['numerical_gate_pass'])
            self.assertTrue(result['blocks']['2']['numerical_gate_pass'])
            np.testing.assert_array_equal(np.load(output/'0001_left_renderer_original.npy'),3.)
            (output/'0001_left_renderer_original.npy').write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                diagnostic.analyze_series(output)

    def test_capture_failure_is_recorded(self):
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'sample'
            def capture():
                raise RuntimeError('lost instance')
            with self.assertRaisesRegex(RuntimeError,'lost instance'):
                diagnostic.capture_series(capture,output,3,policy())
            with self.assertRaisesRegex(ValueError,'Incomplete'):
                diagnostic.analyze_series(output)


if __name__ == '__main__':
    unittest.main()
