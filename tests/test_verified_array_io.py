import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from verified_array_io import load_verified_npy


class VerifiedArrayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'array.npy'

    def save(self, array):
        np.save(self.path, array, allow_pickle=True)
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def test_exact_fp16_values_shape_and_dtype_survive(self):
        expected = np.arange(60, dtype='<f2').reshape(3,5,4)/7
        digest = self.save(expected)
        actual = load_verified_npy(self.path, digest)
        self.assertEqual(actual.dtype, expected.dtype)
        self.assertEqual(actual.shape, expected.shape)
        self.assertEqual(actual.tobytes(), expected.tobytes())

    def test_file_is_read_once_and_decoder_uses_verified_snapshot(self):
        original = np.arange(8, dtype='<f2')
        digest = self.save(original)
        read_bytes = Path.read_bytes
        def read_then_replace(path):
            payload = read_bytes(path)
            # Changing the path after the read cannot change decoded pixels.
            np.save(path, np.zeros(8, dtype='<f2'))
            return payload
        with mock.patch.object(Path, 'read_bytes', autospec=True, side_effect=read_then_replace) as read:
            actual = load_verified_npy(self.path, digest)
            self.assertEqual(read.call_count, 1)
        np.testing.assert_array_equal(actual, original)

    def test_tampering_fails_before_numpy_decode(self):
        digest = self.save(np.arange(8))
        np.save(self.path, np.zeros(8))
        with mock.patch('verified_array_io.np.load') as decode:
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                load_verified_npy(self.path, digest)
            decode.assert_not_called()

    def test_pickle_arrays_are_rejected(self):
        digest = self.save(np.array([{'not': 'pixels'}], dtype=object))
        with self.assertRaises(ValueError):
            load_verified_npy(self.path, digest)

    def test_npz_archive_is_not_an_npy_array(self):
        stream = io.BytesIO()
        np.savez(stream, pixels=np.arange(8))
        self.path.write_bytes(stream.getvalue())
        digest = hashlib.sha256(stream.getvalue()).hexdigest()
        with self.assertRaisesRegex(ValueError, 'not an archive'):
            load_verified_npy(self.path, digest)

    def test_hash_valid_malformed_npy_is_rejected(self):
        payload = b'not an NPY file'
        self.path.write_bytes(payload)
        with self.assertRaises(ValueError):
            load_verified_npy(self.path, hashlib.sha256(payload).hexdigest())


if __name__ == '__main__':
    unittest.main()
