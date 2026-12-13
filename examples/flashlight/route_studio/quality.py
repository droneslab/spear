# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Rank candidates from nearby observations. These cues never replace native validation."""
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


def score(store, mapping, entries):
    root=store.root/'clouds'/mapping['id']
    if not (root/'plan.json').exists():
        return
    plan=json.loads((root/'plan.json').read_text())
    if plan['map_id']!=mapping['id'] or plan['identity']['map_sha256']!=mapping['map_sha256']:
        raise ValueError('Survey changed since map generation')
    tree=cKDTree([ station['xyz_m'] for station in plan['stations'] ])
    observations={}
    for entry in entries:
        samples=entry['route']['samples']
        data=[]
        for index in np.linspace(0,len(samples)-1,min(20,len(samples)),dtype=int):
            pose=samples[index]['pose']
            distance,n=tree.query([pose['location'][k]/100 for k in 'xyz'])
            if distance>2.5:
                continue
            if n not in observations:
                views=[]
                for d in range(plan['headings']):
                    path=root/'views'/f"{n*plan['headings']+d:05d}.npz"
                    with np.load(path,allow_pickle=False) as v:
                        yaw=json.loads(str(v['pose']))['rotation']['yaw']
                        z=v['z'][::3,::3].astype(float)/1000
                        gray=v['rgb'][::3,::3].astype(float).mean(axis=2)
                    valid=z>0
                    texture=np.mean(np.abs(np.diff(gray,axis=1))>8)
                    relief=np.std(z[valid]) if valid.any() else 0.
                    forward=np.mean(z[z.shape[0]//3:2*z.shape[0]//3,z.shape[1]//3:2*z.shape[1]//3]>.8)
                    views.append((yaw,float(valid.mean()),float(forward),min(1,texture/.15),min(1,relief)))
                observations[n]=views
            best=min(observations[n],key=lambda v:abs((v[0]-pose['rotation']['yaw']+180)%360-180))
            data.append(best[1:])
        if not data:
            continue
        coverage,forward,texture,relief=np.mean(data,axis=0)
        angles=np.unwrap(np.radians([s['pose']['rotation']['yaw'] for s in samples]))
        turn=np.diff(angles)
        oscillation=float(np.degrees(np.abs(turn).sum()-abs(turn.sum()))/entry['route']['duration_seconds'])
        warnings=[]
        if coverage<.65: warnings.append('Sparse geometry or exposed scenery')
        if forward<.65: warnings.append('Close surfaces ahead')
        if texture<.25: warnings.append('Low texture')
        if oscillation>6: warnings.append('Frequent steering reversals')
        visual=float(.4*coverage+.25*forward+.2*texture+.15*relief)
        entry['metrics'].update(survey_warnings=warnings,survey_score=visual,survey_views=len(data))
        entry['score']*= (.55+.45*visual)*(.85**len(warnings))
    entries.sort(key=lambda e:e['score'],reverse=True)
