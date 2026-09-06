"""Numerical acceptance for synthetic captures, not hardware calibration."""
from collections import deque
import math
import numpy as np

# Offline sampling quality, not a change to light energy or beam shape.
OFFLINE_CVARS = {'r.Lumen.ScreenProbeGather.DownsampleFactor': 8,
                 'r.Lumen.ScreenProbeGather.TracingOctahedronResolution': 16,
                 'r.Lumen.ScreenProbeGather.Temporal.MaxFramesAccumulated': 32}
# Diagnostic: four times as many screen probes as the offline preset. Preserve
# temporal history and ray count to isolate spatial sampling density. No fixed
# jitter seed, energy changes or relaxed acceptance thresholds.
DENSE_OFFLINE_CVARS = dict(OFFLINE_CVARS, **{'r.Lumen.ScreenProbeGather.DownsampleFactor': 4})
# UE 5.5.4 normally applies short-range AO after the GI temporal filter.
# Static-only diagnostic: integrate AO before filtering, retaining occlusion
# instead of disabling it. Moving-camera streaking must be qualified separately.
TEMPORAL_AO_CVARS = dict(OFFLINE_CVARS, **{
    'r.Lumen.ScreenProbeGather.ShortRangeAO.ApplyDuringIntegration': 1})
BILINEAR_PROBE_CVARS = dict(TEMPORAL_AO_CVARS, **{
    'r.Lumen.ScreenProbeGather.StochasticInterpolation': 0})

LIGHT_PROPERTIES = {'AttenuationRadius': 3000., 'IndirectLightingIntensity': 1.,
                    'VolumetricScatteringIntensity': 0., 'SourceRadius': 2.,
                    'SoftSourceRadius': 2., 'bUseInverseSquaredFalloff': True,
                    'CastShadows': True, 'CastDynamicShadows': True}


def require_light(actual):
    for key, expected in LIGHT_PROPERTIES.items():
        value = actual.get(key)
        if isinstance(expected, bool):
            valid = value is expected
        else:
            valid = value is not None and math.isfinite(float(value)) and math.isclose(float(value), expected, abs_tol=1.e-5)
        if not valid:
            raise ValueError(f'Runtime physical light property mismatch: {key}: {value} != {expected}')


def metrics(a, b):
    a = np.asarray(a, dtype='<f2').astype(np.float32)
    b = np.asarray(b, dtype='<f2').astype(np.float32)
    if a.shape != b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError('Invalid convergence pixels')
    delta = np.abs(b - a)
    absolute = float(np.mean(delta))
    p99_signal = max(float(np.percentile(np.abs(a), 99)), 1.e-6)
    return dict(absolute_mean_change=absolute,
                relative_mean_change=absolute / max(float(np.mean(np.abs(a))), 1.e-6),
                p99_delta_over_p99_signal=float(np.percentile(delta, 99)) / p99_signal,
                changed_fraction_above_1_percent_p99_signal=float(np.mean(delta > .01 * p99_signal)))


def stable(measurement, policy):
    pairs = [('absolute_mean_change', 'pixel_stability_absolute_threshold'),
             ('relative_mean_change', 'pixel_stability_relative_threshold'),
             ('p99_delta_over_p99_signal', 'pixel_stability_p99_threshold'),
             ('changed_fraction_above_1_percent_p99_signal', 'pixel_stability_changed_fraction_threshold')]
    return all(math.isfinite(measurement[m]) and 0 <= measurement[m] <= policy[p]
               for m, p in pairs)


class ConvergenceError(ValueError):
    def __init__(self, count, window, measurements):
        super().__init__(f'Lighting did not converge after {count} captures: {measurements}')
        self.window = list(window)
        self.measurements = measurements


def converge(capture, policy, progress=None):
    """Return three durable frames after two passing consecutive comparisons.

    Also compare the endpoints, preventing small accumulated drift from being
    hidden by individually small changes. Hard cap; never relax thresholds.
    """
    window = deque(maxlen=3)
    last = None
    for count in range(1, policy['max_settle_captures'] + 1):
        window.append(capture())
        if count < max(3, policy['lumen_settle_captures']):
            continue
        last = [{eye: metrics(window[a][0][eye], window[b][0][eye])
                 for eye in ('left', 'right')} for a, b in ((0, 1), (1, 2), (0, 2))]
        if progress is not None:
            progress(count,last)
        if all(stable(m, policy) for pair in last for m in pair.values()):
            return list(window), dict(captures=count, comparisons=last)
    raise ConvergenceError(count, window, last)


def require_frozen(manifest):
    records = manifest['geometry_evidence']['records']
    declared = manifest['freeze_evidence']['world_times']
    if not records or declared != [r['world_times'] for r in records]:
        raise ValueError('Frozen world-time evidence does not join geometry')
    values = []
    by_key = {}
    for record in records:
        key = (record['location'], record['power_percent'])
        if key in by_key:
            raise ValueError('Duplicate geometry key')
        by_key[key] = record
        for eye in ('left', 'right'):
            read = record['world_times'][eye]
            if read.get('state') != 'verified' or not math.isfinite(float(read['actual'])):
                raise ValueError('Invalid world-time readback')
            values.append(float(read['actual']))
    if max(values) - min(values) > 1.e-6:
        raise ValueError('World time advanced during frozen capture')
    for parent in manifest['parents']:
        provenance = parent['capture_provenance']
        record = by_key[(provenance['location'], provenance['power_percent'])]
        for key in ('world_times', 'transaction_identity', 'engine_frame_identities',
                    'actual_eye_transforms', 'actual_light_transform'):
            if provenance[key] != record[key]:
                raise ValueError(f'Parent does not join geometry: {key}')
