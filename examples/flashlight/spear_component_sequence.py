# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Native-resolution, verified synthetic component sequences; no hardware bag."""

import json
from pathlib import Path

import numpy as np

import clid_parent_checkpoint as parents
from clid_component_reconstruction import shared_renderer


CONTRACT = 'spear.component_sequence.v1'
CALIBRATION = {'power_response':{'commanded':[0.0,1.0], 'effective':[0.0,1.0]},
               'reference':{'exposure_us':4000},
               'response':{'bayer_alpha':dict.fromkeys(('R','G1','G2','B'), 1.0)}}


def artifact(root, relative):
    path = (root/relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Artifact escapes sequence directory')
    return path


class ComponentSequence:
    """Read complete sequences with explicit artifact verification scope.

    The default verifies every committed artifact. verify_indices selects only
    those frames' artifact hashes while index ordering and timestamp checks
    still cover the full manifest. verified_indices and verification_scope
    describe the constructor check. components() rechecks its requested archive.
    """
    def __init__(self, directory, require_complete=True, *, verify_indices=None):
        self.root = Path(directory).resolve()
        self.manifest = json.loads((self.root/'manifest.json').read_text())
        if self.manifest.get('contract') != CONTRACT:
            raise ValueError('Not a simulator component sequence')
        if require_complete and self.manifest['status'] != 'complete':
            raise ValueError('Sequence is incomplete')
        self.frames = self.manifest['frames']
        if require_complete and 'route' in self.manifest and len(self.frames) != len(self.manifest['route']['samples']):
            raise ValueError('Complete manifest has a partial route')
        stamps = [ f['timestamp_ns'] for f in self.frames ]
        if any(a >= b for a,b in zip(stamps,stamps[1:])):
            raise ValueError('Non-increasing timestamps')
        for index, frame in enumerate(self.frames):
            if frame['index'] != index:
                raise ValueError('Noncontiguous frames')
        if verify_indices is None:
            self.verified_indices = list(range(len(self.frames)))
            self.verification_scope = 'all_frame_artifacts'
        else:
            indices = list(verify_indices)
            if any(type(index) is not int or index < 0 or index >= len(self.frames) for index in indices):
                raise ValueError('Invalid selected verification indices')
            self.verified_indices = sorted(set(indices))
            self.verification_scope = 'selected_frame_artifacts'
        for index in self.verified_indices:
            for item in self.frames[index]['artifacts'].values():
                path = artifact(self.root, item['path'])
                if parents.sha256_file(path) != item['sha256']:
                    raise ValueError(f'Artifact checksum mismatch: {path}')

    def components(self, index, eye):
        if eye not in ('left','right'):
            raise ValueError('Unknown eye')
        item = self.frames[index]['artifacts'][eye + '_components']
        if parents.sha256_file(artifact(self.root,item['path'])) != item['sha256']:
            raise ValueError('Component archive changed after sequence validation')
        with np.load(artifact(self.root,item['path']), allow_pickle=False) as archive:
            values = { k:archive[k] for k in ('A','F','C1','C2') }
        width,height = self.manifest['image_size']
        for value in values.values():
            if value.shape != (4,height//2,width//2) or value.dtype != np.float32 or not np.isfinite(value).all():
                raise ValueError('Component geometry, dtype or values invalid')
        result = { k:v.astype(np.float16) for k,v in values.items() }
        if not all(np.isfinite(v).all() for v in result.values()):
            raise ValueError('Components overflow FP16')
        return result

    def render(self, index, eye, light, exposure_us, vslam_root='/home/yashturkar/Workspace/VSLAM-LAB'):
        if not np.isfinite([light,exposure_us]).all() or not 0 <= light <= 1 or exposure_us <= 0:
            raise ValueError('Invalid light or exposure')
        renderer = shared_renderer(vslam_root)
        ev = float(np.log2(exposure_us/4000.0))
        return renderer.synthetic_bayer(self.components(index,eye), self.manifest['response'], light, ev)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--sequence',required=True)
    parser.add_argument('--index',type=int,required=True)
    parser.add_argument('--eye',required=True)
    parser.add_argument('--light',type=float,required=True)
    parser.add_argument('--exposure-us',type=float,required=True)
    parser.add_argument('--output',required=True)
    args = parser.parse_args()
    path = Path(args.output).resolve()
    if path.is_relative_to('/mnt/share/nas') or path.exists():
        raise ValueError('Use a fresh local .npy output')
    if path.suffix != '.npy':
        raise ValueError('Output must be a uint16 RAW .npy file')
    raw = ComponentSequence(args.sequence,verify_indices=[args.index]).render(args.index,args.eye,args.light,args.exposure_us)
    print(f'Writing {path}',flush=True)
    with path.open('xb') as stream:
        np.save(stream,raw,allow_pickle=False)


if __name__ == '__main__':
    main()
