"""Finish an interrupted export from all saved frames; never launches Unreal."""
import argparse
import json
from pathlib import Path
import numpy as np
import sewer_stereo_raw as stereo
import stereo_sequence_io as sequence
from render_stereo_sequence import write_json,write_video
from inspect_stereo_sequence import audit_sequence


def finalize(root):
    root=sequence.local_output(root)
    m=json.loads((root/'manifest.json').read_text())
    if m['status']!='failed' or len(m['frames'])!=m['requested_frames'] or m['diagnostic_truncation']:
        raise ValueError('Recovery requires a failed export with all untruncated frames saved')
    if (root/'interrupted_manifest.json').exists(): raise ValueError('Recovery already attempted')
    document=json.loads((root/'source_path.json').read_text())
    if stereo.sha256_file(root/'source_path.json')!=m['source_path_sha256']:
        raise ValueError('Source path changed')
    samples=sequence.sample_teach_path(document,m['arguments']['fps'])
    if len(samples)!=len(m['frames']): raise ValueError('Source trajectory count mismatch')
    for index,(entry,sample) in enumerate(zip(m['frames'],samples)):
        if entry['index']!=index or entry['requested_pose']!=sample['pose'] or entry['time_seconds']!=sample['time_seconds']:
            raise ValueError('Saved route differs')
    write_json(root/'interrupted_manifest.json',m)
    # Preserve the incomplete bag as evidence; no original pixels are changed.
    if (root/'bag').exists():
        if (root/'bag_interrupted').exists(): raise ValueError('Archive target already exists')
        (root/'bag').rename(root/'bag_interrupted')
    m['finalization_recovery']=dict(previous_status=m['status'],previous_error=m.pop('error',None),
        rendering_repeated=False,interrupted_bag_preserved=(root/'bag_interrupted').exists())
    m['status']='in_progress'; write_json(root/'manifest.json',m)
    try:
        calibration=stereo.load_calibration(root)
        poses=[]
        for entry in m['frames']:
            actual=entry['runtime']['actual_eye_transforms']['left']
            poses.append(dict(location=actual['location']['actual'],rotation=actual['rotation']['actual']))
        times=[s['time_seconds'] for s in samples]
        kin=sequence.trajectory_kinematics(poses,times)
        with sequence.StereoBagWriter(root/'bag',calibration,m['exposure_us'],m['beacon_percent']) as bag:
            for entry,k in zip(m['frames'],kin):
                raw={e:np.load(root/entry['eyes'][e]['raw']['path'],allow_pickle=False) for e in ('left','right')}
                stamp=m['start_stamp_ns']+round(entry['time_seconds']*1.e9)
                entry['stamp_ns']=stamp; entry['ground_truth']=k
                bag.write_frame(stamp,raw,k,dict(frame=entry['index'],transaction_identity=entry['runtime']['transaction_identity']))
        print('Bag complete; encoding video',flush=True)
        write_video(root,times,m['arguments']['fps'])
        write_json(root/'manifest.json',m)
        print('Video complete; verifying RAW, bag, route and video',flush=True)
        write_json(root/'audit.json',audit_sequence(root,allow_in_progress=True))
        m['status']='complete';write_json(root/'manifest.json',m)
    except BaseException as exc:
        m['status']='failed';m['error']=repr(exc);write_json(root/'manifest.json',m);raise
    return root


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root')
    print(finalize(p.parse_args().root))
