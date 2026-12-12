# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Atomic per-power stereo parents for reproducible static sweep recovery."""

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

import numpy as np


CONTRACT = 'spear.clid_sim_parent.v1'
TEMPORAL_CONTRACT = 'spear.clid_temporal_off_qa.v1'


def canonical_json(value):
    def convert(item):
        if isinstance(item, np.ndarray):
            return item.tolist()
        elif isinstance(item, np.generic):
            return item.item()
        elif isinstance(item, Path):
            return str(item)
        else:
            raise TypeError(f'Unsupported checkpoint value: {type(item).__name__}')
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False, default=convert)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(8*1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


class ParentCheckpointError(ValueError):
    pass


class ParentCheckpoint:
    def __init__(self, scene_path, identity, width, height, relative_directory=None,
                 preserve_failed_staging=False):
        self.root = Path(scene_path)
        self.identity = json.loads(canonical_json(identity))
        self.identity_sha256 = hashlib.sha256(canonical_json(self.identity).encode()).hexdigest()
        self.shape = (int(height), int(width), 3)
        self.relative_directory = None
        if relative_directory is not None:
            relative = Path(relative_directory)
            if relative.is_absolute() or '..' in relative.parts or not relative.parts:
                raise ParentCheckpointError('Checkpoint directory must remain relative to the scene')
            self.relative_directory = relative
        self.preserve_failed_staging = bool(preserve_failed_staging)

    def _directory(self, power):
        power = int(power)
        if power < 0 or power > 100:
            raise ParentCheckpointError('Power is outside0..100')
        if self.relative_directory is not None:
            if power != 0:
                raise ParentCheckpointError('The fixed temporal QA checkpoint is beacon-off only')
            return self.root/self.relative_directory
        return self.root/'linear_parents'/f'P{power/100.0:.2f}'

    def load(self, power):
        directory = self._directory(power)
        if not directory.exists():
            return None
        manifest = directory/'parent.json'
        try:
            value = json.loads(manifest.read_text())
            if (value.get('contract') != CONTRACT or value.get('identity') != self.identity
                    or value.get('identity_sha256') != self.identity_sha256
                    or value.get('power_percent') != int(power)):
                raise ParentCheckpointError('Parent checkpoint identity mismatch')
            linear = {}
            for eye in ('left', 'right'):
                entry = value['eyes'][eye]
                if entry['path'] != f'{eye}.npy':
                    raise ParentCheckpointError('Parent checkpoint path mismatch')
                path = directory/entry['path']
                if sha256_file(path) != entry['sha256']:
                    raise ParentCheckpointError(f'Parent checksum mismatch: {path}')
                array = np.load(path, allow_pickle=False)
                if array.shape != self.shape or array.dtype != np.dtype('<f2') or not np.isfinite(array).all():
                    raise ParentCheckpointError(f'Parent array contract mismatch: {path}')
                linear[eye] = array
            if value.get('transaction_identity') != value['record'].get('transaction_identity'):
                raise ParentCheckpointError('Parent transaction evidence mismatch')
            checkpoint = {
                'path': str(manifest.relative_to(self.root)),
                'sha256': sha256_file(manifest),
                'identity_sha256': self.identity_sha256,
                'power_percent': int(power),
                'eye_parent_sha256': { eye: value['eyes'][eye]['sha256'] for eye in ('left', 'right') },
            }
            return linear, value['record'], value['sampling'], checkpoint
        except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
            if isinstance(error, ParentCheckpointError):
                raise
            else:
                raise ParentCheckpointError(f'Invalid parent checkpoint at {directory}: {error}') from error

    def commit(self, power, linear, record, sampling):
        directory = self._directory(power)
        if directory.exists():
            raise ParentCheckpointError(f'Parent checkpoint already committed: {directory}')
        transaction = record.get('transaction_identity')
        if not isinstance(transaction, (str, int)) or transaction in ('', 0):
            raise ParentCheckpointError('Parent requires a stereo transaction identity')
        directory.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=f'.{directory.name}.pending-', dir=directory.parent))
        try:
            value = {
                'contract': CONTRACT,
                'identity': self.identity,
                'identity_sha256': self.identity_sha256,
                'power_percent': int(power),
                'transaction_identity': transaction,
                'record': record,
                'sampling': sampling,
                'eyes': {},
            }
            for eye in ('left', 'right'):
                array = np.asarray(linear[eye])
                if array.shape != self.shape or array.dtype != np.dtype('<f2') or not np.isfinite(array).all():
                    raise ParentCheckpointError(f'Expected exact calibrated FP16 parent for {eye}')
                path = temporary/f'{eye}.npy'
                with path.open('wb') as handle:
                    np.save(handle, array, allow_pickle=False)
                    handle.flush()
                    os.fsync(handle.fileno())
                value['eyes'][eye] = {'path': path.name, 'sha256': sha256_file(path), 'shape': list(array.shape), 'dtype': '<f2'}
            manifest = temporary/'parent.json'
            with manifest.open('w') as handle:
                handle.write(canonical_json(value) + '\n')
                handle.flush()
                os.fsync(handle.fileno())
            descriptor = os.open(temporary, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            print(f'Writing {directory}', flush=True)
            os.replace(temporary, directory)
            descriptor = os.open(directory.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            if temporary.exists() and not self.preserve_failed_staging:
                shutil.rmtree(temporary)
        return self.load(power)


def temporal_protocol(samples):
    return {
        'contract': TEMPORAL_CONTRACT,
        'start_power_percent': 0,
        'end_power_percent': 0,
        'settle_stereo_captures': 5,
        'start_reference': 'Existing canonical P0 mean after normal scene warmup; no canonical parent is recaptured or changed.',
        'end_integration_samples': int(samples),
        'parent_role': 'end_beacon_off_probe',
        'reference_exposure_us': 4000,
        'reference_gain_db': 12,
        'drift_units': 'unclipped equivalent synthetic RGGB DN at4ms/12dB',
        'assessment_status': 'diagnostic_pending_native_threshold_review',
        'limitation': 'Five discarded off captures and an averaged off probe measure residual drift; this is not a temporal convergence certificate or physical sensor-noise calibration.',
    }


def require_same_scene_state(reference, record):
    for name in ('location', 'rig_pose', 'actual_eye_transforms', 'actual_light_transform', 'effective_projection'):
        if name not in reference or name not in record or reference[name] != record[name]:
            raise ValueError(f'Static sweep geometry/projection changed across powers: {name}')
    for eye in ('left', 'right'):
        first = reference.get('world_times', {}).get(eye, {})
        current = record.get('world_times', {}).get(eye, {})
        if (first.get('state') != 'verified' or current.get('state') != 'verified'
                or not math.isfinite(float(first.get('actual', float('nan'))))
                or not math.isfinite(float(current.get('actual', float('nan'))))
                or abs(float(first['actual']) - float(current['actual'])) > 1.0e-6):
            raise ValueError('Static sweep world time changed across powers')


def temporal_store(scene_path, identity, spec):
    return ParentCheckpoint(scene_path,dict(identity,parent_role='end_beacon_off_probe'),
                            spec.width,spec.height,relative_directory='qa/end_off',preserve_failed_staging=True)


def require_beacon_off(record):
    if (record.get('power_percent') != 0
            or not math.isclose(float(record.get('actual_intensity_cd',float('nan'))),0.0,abs_tol=1.0e-3)
            or 'candela' not in str(record.get('actual_intensity_units','')).lower()):
        raise ParentCheckpointError('Temporal QA requires verified beacon-off runtime photometry')


def temporal_drift(start, end):
    import clid_sensor_response as response
    result = {}
    for eye in ('left', 'right'):
        baseline = response.unclipped_rggb_codes(start[eye],4000,12)
        probe = response.unclipped_rggb_codes(end[eye],4000,12)
        delta = probe - baseline
        quantiles = np.percentile(np.abs(delta),[50,95,99])
        baseline_quantized = np.clip(np.floor(baseline + 0.5),0,65535)
        probe_quantized = np.clip(np.floor(probe + 0.5),0,65535)
        quantized_delta = probe_quantized - baseline_quantized
        result[eye] = {
            'absolute_drift_dn_q50': float(quantiles[0]),
            'absolute_drift_dn_q95': float(quantiles[1]),
            'absolute_drift_dn_q99': float(quantiles[2]),
            'rms_drift_dn': float(np.sqrt(np.mean(delta*delta))),
            'mean_signed_drift_dn': float(np.mean(delta)),
            'quantized_absolute_drift_dn_q50_q95_q99': np.percentile(np.abs(quantized_delta),[50,95,99]).tolist(),
            'start_quantizer_ceiling_fraction': float(np.mean(baseline_quantized == 65535)),
            'end_quantizer_ceiling_fraction': float(np.mean(probe_quantized == 65535)),
        }
    return {
        'reference':{'power_percent':0,'exposure_us':4000,'gain_db':12},
        'units':'unclipped equivalent synthetic RGGB DN; not calibrated native sensor codes',
        'method':'Both exact FP16 parents are mapped to the same RGGB sites and4096DN/linear reference before subtraction. Unclipped statistics prevent quantizer saturation from hiding residuals; quantized diagnostics are separate.',
        'eyes':result,
    }


def audit_temporal_checkpoint(scene_path, record, spec, start):
    identity = record['parent_checkpoint_identity']
    protocol = identity.get('temporal_qa')
    if protocol is None:
        return
    if protocol != temporal_protocol(spec.integration_samples):
        raise ParentCheckpointError('Temporal QA protocol differs from the frozen sampling contract')
    summary = record.get('temporal_qa')
    if not isinstance(summary,dict) or summary.get('protocol') != protocol:
        raise ParentCheckpointError('Required temporal QA evidence is missing')
    probe = temporal_store(scene_path,identity,spec).load(0)
    if probe is None:
        raise ParentCheckpointError('Required end-off QA parents are missing')
    require_beacon_off(start[1])
    require_beacon_off(probe[1])
    require_same_scene_state(start[1],probe[1])
    if summary.get('start_checkpoint') != start[3] or summary.get('end_checkpoint') != probe[3]:
        raise ParentCheckpointError('Temporal QA parent join mismatch')
    sampling = probe[2]
    if (sampling.get('samples') != spec.integration_samples or sampling.get('temporal_protocol') != protocol
            or len(sampling.get('records',[])) != spec.integration_samples
            or len(sampling.get('temporal_settle_records',[])) != protocol['settle_stereo_captures']):
        raise ParentCheckpointError('Temporal QA sampling/settling evidence mismatch')
    for sample in sampling['temporal_settle_records'] + sampling['records']:
        require_beacon_off(sample)
        require_same_scene_state(start[1],sample)
    if summary.get('drift') != temporal_drift(start[0],probe[0]):
        raise ParentCheckpointError('Temporal QA drift statistics differ from retained pixels')


def audit_parent_checkpoints(scene_path, record, spec):
    errors = []
    root = Path(scene_path)
    try:
        if record.get('parent_checkpoint_contract') != CONTRACT:
            raise ParentCheckpointError('Unknown parent checkpoint contract')
        identity = record['parent_checkpoint_identity']
        if identity.get('gain_response_model') != record.get('gain_response_model'):
            raise ParentCheckpointError('Scene gain-response model differs from parent identity')
        if (identity.get('scene_id') != record.get('scene_id')
                or identity.get('environment_id') != record.get('environment_id')
                or identity.get('map_path') != record.get('map_path')
                or identity.get('pose_sha256') != record.get('pose_sha256')
                or identity.get('schedule') != spec.to_json()):
            raise ParentCheckpointError('Parent identity differs from scene identity/schedule')
        store = ParentCheckpoint(root, identity, spec.width, spec.height)
        checkpoints = {}
        for power in spec.light_levels_percent:
            parent = store.load(power)
            if parent is None:
                raise ParentCheckpointError(f'Missing parent checkpoint for power {power}')
            checkpoints[int(power)] = parent
        if identity.get('temporal_qa') is not None:
            if 0 not in checkpoints:
                raise ParentCheckpointError('Temporal QA requires a canonical beacon-off parent')
            audit_temporal_checkpoint(root,record,spec,checkpoints[0])
        for item in record.get('captures', []):
            power, eye = int(item['power_percent']), item['eye']
            sidecar = root/item['sidecar']
            side = json.loads(sidecar.read_text())
            metadata = side['metadata']
            parent = checkpoints[power]
            expected = dict(parent[3], eye_parent_sha256=parent[3]['eye_parent_sha256'][eye])
            if metadata.get('parent_checkpoint') != expected:
                raise ParentCheckpointError(f'RAW/parent checkpoint join mismatch: {item["path"]}')
            if metadata.get('gain_response_model') != record['gain_response_model']:
                raise ParentCheckpointError(f'RAW/parent gain-response model mismatch: {item["path"]}')
            if item.get('transaction_identity') != parent[1].get('transaction_identity'):
                raise ParentCheckpointError(f'RAW/parent transaction mismatch: {item["path"]}')
    except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
        errors.append(f'parent checkpoint validation failed: {error}')
    return errors
