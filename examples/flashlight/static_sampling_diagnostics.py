"""Bounded diagnostic for renderer noise; never grants dataset acceptance.

Preserve each native readback separately. Disjoint-block averages are explicitly
derived diagnostics, not renderer originals or simulated hardware exposures.
"""
import json
from pathlib import Path

import numpy as np

import sewer_capture_quality as quality
import sewer_stereo_raw as stereo
from stereo_sequence_io import local_output


def capture_series(capture, output, count, policy):
    if not isinstance(count,int) or count < 3:
        raise ValueError('Sampling diagnostic requires at least three captures')
    output = local_output(output)
    if output.exists():
        raise ValueError('Sampling diagnostic requires a fresh output directory')
    output.mkdir(parents=True)
    manifest = dict(contract='spear.static_sampling_diagnostic.v1',status='in_progress',
        dataset_accepted=False,requested_frames=count,frames=[],policy=policy,
        interpretation='Block averages are derived diagnostics, not native readbacks or hardware exposure integrations')
    def save():
        (output/'manifest.json').write_text(json.dumps(manifest,indent=2,allow_nan=False)+'\n')
    save()
    try:
        for index in range(count):
            linear,record,original = capture()
            item = dict(index=index,runtime=record,eyes={})
            for eye in ('left','right'):
                files = {}
                for name,array in (('renderer_original',original[eye]),('warped',linear[eye])):
                    path = output/f'{index:04d}_{eye}_{name}.npy'
                    array = np.asarray(array,dtype='<f2')
                    if not np.isfinite(array).all():
                        raise ValueError('Nonfinite diagnostic pixels')
                    np.save(path,array,allow_pickle=False)
                    files[name] = path.name
                    files[name+'_sha256'] = stereo.sha256_file(path)
                item['eyes'][eye] = files
            manifest['frames'].append(item)
            save()
            if (index+1) % 8 == 0:
                print(f'Native sampling diagnostic: {index+1}/{count}',flush=True)
        manifest['status'] = 'captured'
        save()
    except BaseException as exc:
        manifest['status'],manifest['error'] = 'failed',repr(exc)
        save()
        raise
    return output


def analyze_series(output, block_sizes=(1,2,4,8,16,32)):
    output = Path(output).resolve()
    manifest = json.loads((output/'manifest.json').read_text())
    if manifest['contract'] != 'spear.static_sampling_diagnostic.v1' or manifest['status'] != 'captured':
        raise ValueError('Incomplete native sampling diagnostic')
    count = manifest.get('requested_frames',manifest['policy'].get('diagnostic_native_frames') or len(manifest['frames']))
    if count < 3 or [f['index'] for f in manifest['frames']] != list(range(count)):
        raise ValueError('Incomplete or reordered diagnostic frame matrix')
    # Identity check includes untouched inputs, even though this analysis uses
    # the stored FP16 warped derivatives for numerical convergence comparisons.
    for frame in manifest['frames']:
        for files in frame['eyes'].values():
            for name in ('renderer_original','warped'):
                if stereo.sha256_file(output/files[name]) != files[name+'_sha256']:
                    raise ValueError('Diagnostic pixel hash mismatch')
    results = {}
    for size in block_sizes:
        if not isinstance(size,int) or size < 1:
            raise ValueError('Invalid diagnostic block size')
        blocks = len(manifest['frames'])//size
        if blocks < 3:
            continue
        first_mean = previous = None
        comparisons = []
        for block in range(blocks):
            pair = {}
            for eye in ('left','right'):
                total = None
                for frame in manifest['frames'][block*size:(block+1)*size]:
                    a = np.load(output/frame['eyes'][eye]['warped'],allow_pickle=False).astype(np.float64)
                    total = a if total is None else total+a
                pair[eye] = (total/size).astype('<f2')
            if first_mean is None:
                first_mean = pair
            else:
                comparisons.append({e:quality.metrics(previous[e],pair[e]) for e in ('left','right')})
            previous = pair
        comparisons.append({e:quality.metrics(first_mean[e],previous[e]) for e in ('left','right')})
        results[str(size)] = dict(block_count=blocks,discarded_tail=len(manifest['frames'])%size,
            comparisons=comparisons,
            numerical_gate_pass=all(quality.stable(m,manifest['policy']) for p in comparisons for m in p.values()))
    return dict(contract='spear.static_sampling_analysis.v1',dataset_accepted=False,
        averaging='disjoint arithmetic mean of stored warped FP16 values, FP64 accumulator then FP16',
        blocks=results)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    args = parser.parse_args()
    print(json.dumps(analyze_series(args.output),indent=2,allow_nan=False))
