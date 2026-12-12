# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Explicit synthetic pixel response for gain-bracketed CLID sweeps."""

import hashlib
import json

import numpy as np


MODEL_ID = 'spear.clid_empirical_relative_gain.v1'
REFERENCE_GAIN_DB = 12.0
EMPIRICAL_GAIN_RATIOS = {
    0.0: 1.0,
    6.0: 1.7193062561272137,
    12.0: 3.0113834658232648,
    18.0: 5.213860325328024,
}
SOURCE_PROFILE_SHA256 = 'cd177d6970e37d7c5bd2ea163eb87f6561aafe48f33607fee0ed868e50753dee'
SOURCE_IMAGES_SHA256 = 'e945669d6bec12fb233a9413f223fbe0f18112e9a61236872d63bb36446386fb'


def response_model(explicit_gains=False):
    if explicit_gains:
        return {
            'id': MODEL_ID,
            'reference_gain_db': REFERENCE_GAIN_DB,
            'gain_ratios_to_0db': { str(gain): ratio for gain, ratio in EMPIRICAL_GAIN_RATIOS.items() },
            'codes_per_linear_at_reference': 4096.0,
            'reference_exposure_us': 4000.0,
            'formula': 'round_clip(max(parent,0)*4096*exposure_us/4000*r(gain)/r(12))',
            'source_profile_sha256': SOURCE_PROFILE_SHA256,
            'source_images_sha256': SOURCE_IMAGES_SHA256,
            'native_sensor_raw': False,
            'physically_calibrated': False,
            'black_offset_codes': 0,
            'sensor_noise_modeled': False,
            'exposure_response': 'linear approximation; not measured real-camera transfer',
            'limitation': 'Empirical unregistered real-code gain fits only; existing synthetic12dB anchor retained. No measured ADC, black level, gamma, analog gain or absolute radiometry is implied.',
        }
    else:
        return {
            'id': 'spear.synthetic_rggb_legacy_reference.v1',
            'formula': 'round_clip(max(parent,0)*4096*exposure_us/4000)',
            'gain_affects_pixels': False,
            'native_sensor_raw': False,
            'physically_calibrated': False,
        }


def model_sha256(model):
    return hashlib.sha256(json.dumps(model, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def unclipped_rggb_codes(linear_rgb, exposure_us, gain_db=None):
    image = np.asarray(linear_rgb, dtype=np.float64)
    if image.ndim != 3 or image.shape[2] != 3 or image.shape[0] % 2 or image.shape[1] % 2:
        raise ValueError('Expected even-sized scene-linear RGB')
    if not np.isfinite(image).all() or not np.isfinite(exposure_us) or exposure_us <= 0:
        raise ValueError('Expected finite RGB and positive exposure')
    ratio = 1.0
    if gain_db is not None:
        gain = float(gain_db)
        if gain not in EMPIRICAL_GAIN_RATIOS:
            raise ValueError(f'Empirical response is unavailable for gain {gain}')
        ratio = EMPIRICAL_GAIN_RATIOS[gain]/EMPIRICAL_GAIN_RATIOS[REFERENCE_GAIN_DB]
    scale = 4096.0*float(exposure_us)/4000.0*ratio
    height, width = image.shape[:2]
    mosaic = np.empty((height, width), dtype=np.float64)
    mosaic[0::2, 0::2] = image[0::2, 0::2, 0]
    mosaic[0::2, 1::2] = image[0::2, 1::2, 1]
    mosaic[1::2, 0::2] = image[1::2, 0::2, 1]
    mosaic[1::2, 1::2] = image[1::2, 1::2, 2]
    return np.maximum(mosaic, 0)*scale


def rggb_from_linear(linear_rgb, exposure_us, gain_db=None):
    codes = unclipped_rggb_codes(linear_rgb, exposure_us, gain_db)
    return np.clip(np.floor(codes + 0.5), 0, 65535).astype('<u2')


def code_statistics(array):
    value = np.asarray(array)
    histogram = np.bincount(value.ravel(), minlength=65536)
    cumulative = np.cumsum(histogram)
    quantiles = [ int(np.searchsorted(cumulative, fraction*(value.size - 1) + 1)) for fraction in (0.01, 0.5, 0.99, 0.999) ]
    return {
        'minimum_code': int(np.flatnonzero(histogram)[0]),
        'maximum_code': int(np.flatnonzero(histogram)[-1]),
        'p01_code': quantiles[0],
        'p50_code': quantiles[1],
        'p99_code': quantiles[2],
        'p999_code': quantiles[3],
        'low_code_fraction_le64': float(cumulative[64]/value.size),
        'near_uint16_ceiling_fraction_ge65469': float((value.size - cumulative[65468])/value.size),
        'uint16_ceiling_fraction': float(histogram[65535]/value.size),
        'interpretation': 'Synthetic code occupancy; not calibrated sensor black, darkness or ADC clipping.',
    }
