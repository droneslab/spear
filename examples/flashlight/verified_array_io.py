"""Read an NPY artifact once, hashing precisely the bytes that are decoded.

This is an I/O primitive, not a capture acceptance check. Callers still own
path containment, expected hash provenance, array shape/dtype and pixel checks.
"""
import hashlib
import io
from pathlib import Path

import numpy as np


def load_verified_npy(path, expected_sha256):
    payload = Path(path).read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected_sha256:
        raise ValueError('Array artifact hash mismatch')
    array = np.load(io.BytesIO(payload), allow_pickle=False)
    if not isinstance(array, np.ndarray):
        array.close()
        raise ValueError('Expected one NPY array, not an archive')
    return array
