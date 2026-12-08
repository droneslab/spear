"""Finish interrupted sequence exports from verified saved pixels; never launch Unreal."""
import argparse
import json

import sewer_stereo_raw as stereo
import stereo_sequence_io as sequence
from render_stereo_sequence import (
    export_saved_frames, sequence_lock, verify_export, verify_saved_frames, write_json)


def finalize(root):
    root = sequence.local_output(root)
    with sequence_lock(root):
        manifest = json.loads((root/'manifest.json').read_text())
        document = json.loads((root/'source_path.json').read_text())
        samples = sequence.sample_teach_path(document, manifest['arguments']['fps'])
        if manifest['arguments'].get('max_frames'):
            samples = samples[:manifest['arguments']['max_frames']]
        if len(manifest['frames']) != manifest['requested_frames'] or len(samples) != len(manifest['frames']):
            raise ValueError(f'Recovery requires all requested frames saved: {root}')
        calibration = stereo.load_calibration(root)
        if calibration['source_sha256'] != manifest['calibration']['source_sha256']:
            raise ValueError(f'Calibration hash mismatch: {root / "calibration/rig.json"}')
        warps = {eye: stereo.lens_warp(calibration['cameras']['flir_' + eye],
                 manifest['arguments']['overscan'], manifest['arguments'].get('render_scale', 1))
                 for eye in ('left', 'right')}
        verify_saved_frames(root, manifest, samples, calibration, warps)
        if manifest['status'] == 'complete':
            verify_export(root, manifest)
            return root
        if not (root/'interrupted_manifest.json').exists():
            write_json(root/'interrupted_manifest.json', manifest)
        manifest['finalization_recovery'] = dict(previous_status=manifest['status'],
            previous_error=manifest.pop('error', None), rendering_repeated=False)
        manifest['gain_db'] = manifest.get('gain_db', stereo.GAIN_DB)
        manifest['status'] = 'in_progress'
        write_json(root/'manifest.json', manifest)
        try:
            export_saved_frames(root, manifest, samples, calibration)
        except BaseException as exc:
            manifest['status'], manifest['error'] = 'failed', repr(exc)
            write_json(root/'manifest.json', manifest)
            raise
    return root


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root')
    print(finalize(parser.parse_args().root))
