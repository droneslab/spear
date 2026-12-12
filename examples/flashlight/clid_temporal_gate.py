# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Read-only engineering gate for retained start/end beacon-off parents."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np

import clid_parent_checkpoint as parents
import clid_sensor_response as response
import clid_sim_dataset as dataset


STATUS = 'engineering_signal_gate_not_physical_certification'
DEFAULT_THRESHOLDS = {
    'q50_absolute_dn': 8.0,
    'q50_relative': 0.02,
    'q95_absolute_dn': 32.0,
    'q95_relative': 0.02,
    'q99_absolute_dn': 128.0,
    'q99_relative': 0.05,
    'rms_absolute_dn': 64.0,
    'rms_relative': 0.02,
}


def _thresholds(config):
    value = dict(DEFAULT_THRESHOLDS)
    if config is not None:
        if not isinstance(config,dict) or set(config) - set(value):
            raise ValueError('Unknown or malformed temporal gate configuration')
        value.update(config)
    for name,threshold in value.items():
        if isinstance(threshold,bool) or not isinstance(threshold,(int,float)) or not math.isfinite(threshold) or threshold < 0:
            raise ValueError(f'Temporal threshold must be finite and nonnegative: {name}')
        if name.endswith('_relative') and threshold > 1:
            raise ValueError(f'Temporal relative threshold exceeds1: {name}')
    return value


def _eye_measurement(start, end, thresholds):
    baseline = response.unclipped_rggb_codes(start,4000,12)
    probe = response.unclipped_rggb_codes(end,4000,12)
    if baseline.shape != probe.shape or baseline.size == 0:
        raise ValueError('Temporal parent shapes differ or contain no pixels')
    delta = probe - baseline
    source_quantiles = np.percentile(baseline,[50,95,99])
    drift_quantiles = np.percentile(np.abs(delta),[50,95,99])
    source = { 'q50_dn':float(source_quantiles[0]), 'q95_dn':float(source_quantiles[1]),
               'q99_dn':float(source_quantiles[2]), 'rms_dn':float(np.sqrt(np.mean(baseline*baseline))) }
    drift = { 'q50_dn':float(drift_quantiles[0]), 'q95_dn':float(drift_quantiles[1]),
              'q99_dn':float(drift_quantiles[2]), 'rms_dn':float(np.sqrt(np.mean(delta*delta))) }
    limits,checks = {},{}
    for metric in ('q50','q95','q99','rms'):
        key = metric + '_dn'
        limits[key] = max(thresholds[metric + '_absolute_dn'],thresholds[metric + '_relative']*source[key])
        checks[key] = bool(math.isfinite(drift[key]) and math.isfinite(limits[key]) and drift[key] <= limits[key])
    return {'passed':all(checks.values()), 'source_off':source, 'absolute_drift':drift,
            'limits':limits, 'checks':checks, 'pixel_count':int(baseline.size)}


def scene_temporal_gate(scene_path, config=None):
    """Verify QA joins/pixels and compare independently measured off-state drift.

    Limits are the larger of an absolute DN floor and a relative fraction of
    the corresponding source-off statistic. All calculations use unquantized,
    unclipped synthetic RGGB at4ms/12dB; quantizer saturation cannot hide drift.
    This function never writes or repairs scene evidence.
    """
    root = Path(scene_path)
    result = {
        'passed':False, 'status':STATUS, 'per_eye':{}, 'errors':[], 'failed_checks':[],
        'thresholds':dict(DEFAULT_THRESHOLDS),
        'reference':{'exposure_us':4000,'gain_db':12,'power_percent':0,
                     'units':'unclipped equivalent synthetic RGGB DN; not calibrated native sensor codes'},
        'limit_rule':'max(absolute_DN_floor, relative_fraction*corresponding_source_off_statistic)',
        'scope':'Engineering return-to-baseline gate only; visual and physical acceptance remain separate.',
        'input_sha256':{},
    }
    try:
        thresholds = _thresholds(config)
        result['thresholds'] = thresholds
        scene_payload = (root/dataset.SCENE_MANIFEST_NAME).read_bytes()
        record = json.loads(scene_payload)
        if not isinstance(record,dict) or record.get('state') != 'complete':
            raise ValueError('Temporal gate requires a complete scene manifest')
        identity = record['parent_checkpoint_identity']
        if not isinstance(identity,dict) or record.get('parent_checkpoint_contract') != parents.CONTRACT:
            raise ValueError('Parent checkpoint contract or identity is missing')
        for name in ('scene_id','environment_id','map_path','pose_sha256'):
            if not record.get(name) or identity.get(name) != record[name]:
                raise ValueError(f'Scene/parent identity differs: {name}')
        if dataset.pose_sha256(record['pose']) != record['pose_sha256']:
            raise ValueError('Scene pose differs from its declared checksum')
        spec = dataset.spec_from_schedule(record['schedule'])
        if identity.get('schedule') != spec.to_json() or record['schedule'] != spec.to_json():
            raise ValueError('Scene/parent schedule differs')
        if identity.get('temporal_qa') != parents.temporal_protocol(spec.integration_samples):
            raise ValueError('Required temporal QA protocol is missing or differs')
        if identity.get('gain_response_model') != record.get('gain_response_model') or record.get('gain_response_model') != response.response_model(spec.gains_db is not None):
            raise ValueError('Parent response model differs from the current reference DN mapping')
        start = parents.ParentCheckpoint(root,identity,spec.width,spec.height).load(0)
        if start is None:
            raise ValueError('Required source-off parents are missing')
        parents.audit_temporal_checkpoint(root,record,spec,start)
        end = parents.temporal_store(root,identity,spec).load(0)
        if end is None:
            raise ValueError('Required end-off parents are missing')
        # The audit above checks stored drift against retained pixels. The gate
        # independently derives source statistics and drift for its own limits.
        for eye in ('left','right'):
            measurement = _eye_measurement(start[0][eye],end[0][eye],thresholds)
            result['per_eye'][eye] = measurement
            result['failed_checks'].extend(eye + ':' + name for name,passed in measurement['checks'].items() if not passed)
        result['input_sha256'] = {
            'scene_manifest':hashlib.sha256(scene_payload).hexdigest(),
            'source_parent_manifest':start[3]['sha256'], 'end_parent_manifest':end[3]['sha256'],
            'source_eye_parents':start[3]['eye_parent_sha256'], 'end_eye_parents':end[3]['eye_parent_sha256'],
        }
        result['passed'] = all(measurement['passed'] for measurement in result['per_eye'].values())
    except (OSError,EOFError,KeyError,TypeError,ValueError,OverflowError) as error:
        result['passed'] = False
        result['errors'].append(f'{type(error).__name__}: {error}')
    return result
