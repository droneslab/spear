# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Bounded fixed-pose inspection and ground-connectivity report."""
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

from world_studio import registry
from route_studio import runtime
import component_sequence_pipeline as pipeline


def check(scene,folder,views=None,progress=None):
    import clid_sim_capture as capture
    import render_recorded_path as replay
    import sewer_stereo_raw as stereo
    from clid_scout_session import LowresScoutSession
    if (folder/'light-check.json').is_file():
        return
    env=capture.dataset.EnvironmentSpec.from_id(scene['alias'])
    x,y=scene['loop'][0]
    a,b=scene['loop'][-1 if views else 2]
    rows=[]
    with pipeline.lock(Path('/tmp/spear-component-native-writer.lock')):
        pipeline.require_idle_runtime()
        instance,game,controls=capture._make_runtime(env,capture.CapturePolicy(),Path(runtime.RIG),Path(runtime.EDITOR))
        scout=None
        try:
            pipeline.verify_map(instance,game,env.map_path)
            runtime.configure_world(instance,game,scene['alias'])
            scout=LowresScoutSession(instance,game,stereo.load_calibration(runtime.RIG),controls,folder/'previews',960,600)
            shots=[(f'v{i}',*pose) for i,pose in enumerate(views)] if views else [
                ('deck',x,y,1,24,0),('service',x,b,1,0,0),('pumps',a,b,1,94,0)]
            for name,px,py,z,yaw,pitch in shots:
                pose=dict(location=dict(x=px*100,y=py*100,z=z*100.),rotation=dict(pitch=float(pitch),roll=0.,yaw=float(yaw)))
                for power in (0,10,50,100):
                    if scout.sensor is None:
                        scout.open(pose)
                    scout.command=replay.orbit_collection.LightCommand(power>0,power*34.,0.,0.)
                    for _ in range(3):
                        rgb,depth,tx=scout.capture_rgbd(pose)
                    display=np.clip(np.maximum(rgb,0)*4096/65535,0,1)**(1/2.2)
                    image=folder/'previews'/f'{name}-{power}.jpg'
                    if not cv2.imwrite(str(image),np.round(display[:,:,::-1]*255).astype(np.uint8)):
                        raise IOError(str(image))
                    if progress:progress(dict(phase='Rendering '+name,completed=len(rows)+1,total=4*len(shots)))
                    rows.append(dict(zone=name,pose=pose,power=power,mean_linear=float(rgb.mean()),transaction=tx,
                        valid_depth=float(((depth>0)&(depth<20)).mean()),edge_fraction=float((np.abs(np.diff(display.mean(2),axis=1))>.04).mean())))
        finally:
            if scout is not None: scout.close()
            instance.close()
    registry.write(folder/'light-check.json',dict(views=rows,display='Fixed 4096/65535 and gamma 1/2.2',
        increased=[rows[i+3]['mean_linear']>rows[i]['mean_linear'] for i in range(0,len(rows),4)]))


def report(scene,manifest):
    with np.load(Path(manifest['path'])/'network.npz',allow_pickle=False) as data:
        rows=json.loads(str(data['regions']))
        cells=data['cells']
    offset=0
    largest=0
    connected=False
    for row in rows:
        subset=cells[offset:offset+row['count']]
        offset+=row['count']
        largest=max(largest,len(subset))
        if row['count']>100 and max(cKDTree(subset[:,:2]*manifest['resolution_m']+manifest['origin_xy_m']).query(scene['loop'])[0])<.6:
            connected=True
    return dict(connected=bool(connected),largest_region_m2=largest*manifest['resolution_m']**2,
                coverage=manifest['coverage'],points=manifest['points'],lighting=scene['lighting_report'])
