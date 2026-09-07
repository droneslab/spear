"""Read-only full-matrix RAW/geometry audit against the original five poses."""
import argparse
import json
from pathlib import Path
from interactive_static_sweep import audit_sweep
import sewer_stereo_raw as stereo
import matched_beacon


def audit(root):
    root=Path(root).resolve()
    source=Path(__file__).with_name('sewer_static_pose_manifest.json')
    poses=json.loads(source.read_text())['locations']
    collection=json.loads((root/'collection.json').read_text())
    if collection['pose_manifest_sha256']!=stereo.sha256_file(source):
        raise ValueError('Original authored poses changed')
    if collection['status']!='captured_requires_visual_review' or collection['requested_poses']!=poses:
        raise ValueError('Collection incomplete or original poses not preserved')
    if [s['id'] for s in collection['scenes']]!=[p['id'] for p in poses]:
        raise ValueError('Five-pose matrix mismatch')
    result=dict(verdict='pass',raw_images=0,scenes=[],hardware_calibrated=False,lighting_certified=False)
    for pose,entry in zip(poses,collection['scenes']):
        directory=root/entry['path']; m=json.loads((directory/'manifest.json').read_text())
        for key in ('location','rotation','authored_camera'):
            if m['locations'][0][key]!=pose[key]: raise ValueError('Authored pose mismatch')
        for parent in m['parents']:
            beam=parent['capture_provenance']['matched_beacon']; matched_beacon.validate(beam)
            if beam['asset']!=matched_beacon.ASSET or beam['asset_sha256']!=stereo.sha256_file(matched_beacon.ASSET_FILE):
                raise ValueError('Corrected matched IES asset mismatch')
        checked=audit_sweep(directory,require_lighting=False)
        result['raw_images']+=checked['raw_images']
        result['scenes'].append(dict(id=pose['id'],**checked))
        print('Verified '+pose['id'],flush=True)
    if result['raw_images']!=550: raise ValueError('Incomplete RAW matrix')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('root')
    print(json.dumps(audit(p.parse_args().root),indent=2))
