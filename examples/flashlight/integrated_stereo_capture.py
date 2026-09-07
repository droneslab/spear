"""Auditable static renderer sampling, distinct from hardware exposure time.

Every constituent RHI readback is retained. The derived mean is never called
an untouched renderer original. This module does not grant quality acceptance.
"""
import copy
import json
from pathlib import Path

import numpy as np

import sewer_stereo_raw as stereo
from stereo_sequence_io import local_output
from verified_array_io import load_verified_npy


def contained(root, relative):
    path = (root/relative).resolve()
    if root not in path.parents:
        raise ValueError('Integration artifact escapes output root')
    return path


def require_same_state(records):
    if not records:
        raise ValueError('Empty integration block')
    reference = records[0]
    keys = ('location','power_percent','rig_pose','actual_eye_transforms',
            'actual_light_transform','actual_light_properties','actual_intensity_cd',
            'actual_intensity_units','actual_inner_half_angle_degrees',
            'actual_outer_half_angle_degrees','effective_projection')
    ids, times = [], []
    for record in records:
        if any(record.get(key)!=reference.get(key) for key in ('matched_beacon','power_response')):
            raise ValueError('Beacon profile or power curve changed inside integration block')
        if any(record[key] != reference[key] for key in keys):
            raise ValueError('Geometry, projection or lighting changed inside integration block')
        frames = record['engine_frame_identities']
        if frames['left'] != frames['right']:
            raise ValueError('Integration stereo engine frames differ')
        ids.append(record['transaction_identity'])
        for eye in ('left','right'):
            value = record['world_times'][eye]
            if value.get('state') != 'verified' or not np.isfinite(value['actual']):
                raise ValueError('Unverified integration world time')
            times.append(value['actual'])
    if len(set(ids)) != len(ids) or max(times)-min(times) > 1.e-6:
        raise ValueError('Integration reused a transaction or advanced world time')


class IntegratedStereoCapture:
    def __init__(self, session, output, samples):
        if not isinstance(samples,int) or not 2 <= samples <= 512:
            raise ValueError('Integration requires 2..512 native samples')
        self.session,self.output,self.samples = session,local_output(output),samples
        self.counter = 0

    def __getattr__(self, name):
        return getattr(self.session,name)

    def capture(self, location, power):
        folder = self.output/'integration_inputs'/f'block_{self.counter:06d}'
        self.counter += 1
        folder.mkdir(parents=True,exist_ok=False)
        manifest = dict(contract='spear.native_stereo_integration.v1',status='in_progress',
            sample_count=self.samples,samples=[],
            derivation='Mean of per-sample calibrated warped FP16 RGB; FP64 accumulator, final FP16',
            hardware_exposure_integration=False,
            warps={e:dict(overscan=self.warps[e]['overscan'],map_sha256=self.warps[e]['map_sha256'])
                   for e in ('left','right')})
        manifest_path = folder/'manifest.json'
        def save():
            manifest_path.write_text(json.dumps(manifest,indent=2,allow_nan=False)+'\n')
        save()
        totals = {}
        last = None
        try:
            for index in range(self.samples):
                linear,record,original = self.session.capture(location,power)
                item = dict(index=index,runtime=copy.deepcopy(record),eyes={})
                for eye in ('left','right'):
                    rgba = np.asarray(original[eye])
                    if rgba.dtype != np.dtype('<f2') or rgba.ndim != 3 or rgba.shape[2] != 4 or not np.isfinite(rgba).all():
                        raise ValueError('Invalid native FP16 constituent')
                    path = folder/f'{index:04d}_{eye}_rgba.npy'
                    np.save(path,rgba,allow_pickle=False)
                    item['eyes'][eye] = dict(path=str(path.relative_to(self.output)),sha256=stereo.sha256_file(path))
                    a = np.asarray(linear[eye],dtype='<f2').astype(np.float64)
                    if not np.isfinite(a).all():
                        raise ValueError('Invalid warped constituent')
                    totals[eye] = a if eye not in totals else totals[eye]+a
                manifest['samples'].append(item)
                last = (record,original)
                save()
                if (index + 1) % 32 == 0 or index + 1 == self.samples:
                    print(f'Static integration block {self.counter - 1}: '
                          f'{index + 1}/{self.samples} native stereo samples', flush=True)
            require_same_state([s['runtime'] for s in manifest['samples']])
            means = {e:(totals[e]/self.samples).astype('<f2') for e in totals}
            manifest['status'] = 'complete'
            save()
            result_record = copy.deepcopy(last[0])
            result_record['sample_integration'] = dict(path=str(manifest_path.relative_to(self.output)),
                sha256=stereo.sha256_file(manifest_path),sample_count=self.samples)
            # Original remains the LAST UNMODIFIED constituent, not the mean.
            return means,result_record,last[1]
        except BaseException as exc:
            manifest['status'],manifest['error'] = 'failed',repr(exc)
            save()
            raise


def audit_block(output, reference, eye, warp, expected_record=None, expected_original_sha256=None):
    root = Path(output).resolve()
    path = contained(root,reference['path'])
    if stereo.sha256_file(path) != reference['sha256']:
        raise ValueError('Integration manifest hash mismatch')
    manifest = json.loads(path.read_text())
    count = manifest['sample_count']
    if (manifest['contract'] != 'spear.native_stereo_integration.v1' or manifest['status'] != 'complete'
            or not 2 <= count <= 512 or count != reference['sample_count']
            or [s['index'] for s in manifest['samples']] != list(range(count))):
        raise ValueError('Incomplete integration block')
    if manifest['warps'][eye]['map_sha256'] != warp['map_sha256']:
        raise ValueError('Integration calibration warp mismatch')
    records = [s['runtime'] for s in manifest['samples']]
    require_same_state(records)
    if expected_original_sha256 is not None and manifest['samples'][-1]['eyes'][eye]['sha256'] != expected_original_sha256:
        raise ValueError('Representative original is not the last native constituent')
    if expected_record is not None:
        if any(records[-1].get(key)!=expected_record.get(key) for key in ('matched_beacon','power_response')):
            raise ValueError('Integration does not join exported beacon/power response')
        for key in ('transaction_identity','engine_frame_identities','world_times',
                    'actual_eye_transforms','actual_light_transform','location','power_percent',
                    'rig_pose','actual_light_properties','actual_intensity_cd','actual_intensity_units',
                    'actual_inner_half_angle_degrees','actual_outer_half_angle_degrees','effective_projection'):
            if records[-1][key] != expected_record[key]:
                raise ValueError('Integration does not join exported runtime record')
    total = None
    for sample in manifest['samples']:
        source = sample['eyes'][eye]
        path = contained(root,source['path'])
        try:
            original = load_verified_npy(path, source['sha256'])
        except ValueError as exc:
            raise ValueError('Native integration sample hash or array validation failed') from exc
        if original.dtype != np.dtype('<f2') or original.ndim != 3 or original.shape[2] != 4 or not np.isfinite(original).all():
            raise ValueError('Invalid native integration sample')
        a = stereo.warp_linear_rgb(original,warp).astype('<f2').astype(np.float64)
        total = a if total is None else total+a
    return (total/count).astype('<f2')


def require_disjoint_blocks(output, references):
    """Do not accept overlapping averages as independent convergence evidence."""
    root = Path(output).resolve()
    seen = set()
    for reference in references:
        path = contained(root, reference['path'])
        if stereo.sha256_file(path) != reference['sha256']:
            raise ValueError('Integration manifest hash mismatch')
        records = json.loads(path.read_text())['samples']
        ids = {s['runtime']['transaction_identity'] for s in records}
        if len(ids) != len(records) or seen.intersection(ids):
            raise ValueError('Convergence integration blocks overlap')
        seen.update(ids)
