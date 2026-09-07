"""Reproducible training-only AprilTag/shared-layout calibration input builder."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from diagnose_tag_refinement import run as refine_tags
from diagnose_training_geometry_aim import shared_geometry
from inspect_wall_calibration import sha256


def run(source,output):
    output.mkdir(exist_ok=False)
    refine_tags(source,output/'refined-tags.json')
    original=json.loads(source.read_text())
    refinement=json.loads((output/'refined-tags.json').read_text())
    selected=[]
    for session in refinement['sessions']:
        frames=[f for f in session['frames'] if f['geometry']['accepted'] and len(f['tags'])>=3
                and f['tags'][0]['tag_id']==0 and set(t['tag_id'] for t in f['tags'])<=set(range(4))]
        if not frames:raise ValueError('Training pose lacks reliable tag bracket')
        selected.append(dict(session=session['session'],frame=min(frames,
            key=lambda f:(-len(f['tags']),f['geometry']['reprojection_rms_px']))))
    joint=shared_geometry(selected,original['camera'])
    if not joint['all_geometry_pass']:raise ValueError('Shared training geometry failed fixed gates')
    geometries={r['session']:r['geometry'] for r in joint['sessions']}
    tags={r['session']:r['frame']['tags'] for r in selected}
    for record in original['sessions']:
        if record['split']=='train':
            record['geometry']=geometries[record['session']]
            record['tags']=tags[record['session']]
            g=record['geometry']
            projected=cv2.projectPoints(np.asarray(g['tag_corners_wall_m']).reshape(-1,3),
                np.asarray(g['wall_to_camera_rvec']),np.asarray(g['wall_to_camera_translation_m']),
                np.asarray(original['camera']['K']),np.asarray(original['camera']['D']))[0].reshape(4,4,2)
            record['mask_tags']=[dict(tag_id=i,corners_px=p.tolist(),source='projected_shared_layout_not_observation')
                                 for i,p in enumerate(projected)]
        else:
            record['geometry']=dict(accepted=False,reason='Pending frozen-model regression validation')
    original.update(contract='spear.corrected_wall_geometry.v1',geometry_mode='shared_training_layout',
        source_sha256=sha256(source),shared_layout=joint['sessions'][0]['geometry']['tag_corners_wall_m'],
        validation_pixels_read=False,accepted_counts=dict(train=len(selected),validation=0))
    with (output/'geometry.json').open('x') as stream:json.dump(original,stream,indent=2,allow_nan=False)
    print('Corrected training geometry:',len(selected),'poses')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.source,a.output)
