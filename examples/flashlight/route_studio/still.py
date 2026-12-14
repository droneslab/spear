# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""One native fixed-light view. No route approval or dataset writes."""
import contextlib
import json
import math
from pathlib import Path
import time
from types import SimpleNamespace

import cv2
import numpy as np

import component_sequence_pipeline as pipeline
from route_studio import runtime
from sequence_sampling import capture_mean

POWER = 50
IDLE_SECONDS = 90


def request(store, mapping, body):
    point = body.get('eye')
    angles = [body.get('yaw'),body.get('pitch')]
    if (not isinstance(point,list) or len(point)!=3 or
            any(type(x) not in (float,int) or not math.isfinite(x) or abs(x)>100000 for x in point+angles)
            or abs(angles[0])>180 or abs(angles[1])>90):
        raise ValueError('Invalid 3D camera')
    pose = dict(location=dict(zip('xyz',[round(x*100,4) for x in point])),
                rotation=dict(yaw=round(angles[0],5),pitch=round(angles[1],5),roll=0.0))
    identity = runtime.current_identity(mapping['environment'])
    if any(mapping[k]!=v for k,v in identity.items()):
        raise ValueError('Map or calibration changed. Rebuild the survey.')
    args = dict(map_id=mapping['id'],environment=mapping['environment'],pose=pose,
                power=POWER,identity=identity,recipe='native_mean8_v2')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for row, in db.execute("SELECT payload FROM jobs WHERE id LIKE 'still-%' ORDER BY rowid DESC"):
            job=json.loads(row)
            if job['arguments']==args and (job['status'] in ('queued','running') or
                    (job['status']=='complete' and image_path(store,job).is_file())):
                return job
        return store._save(db,'jobs',store._job('still',args))


def image_path(store, job):
    return store.root/'stills'/job['id']/'left.png'


def display(linear):
    # Independent display exposure on the left eye. Preserve highlights with a shoulder.
    rgb = np.maximum(linear.astype(np.float32),0)
    luminance = rgb[::8,::8] @ np.array([.2126,.7152,.0722],np.float32)
    level = max(float(np.percentile(luminance,65)),1.e-6)
    ev = float(np.clip(math.log2(.25/level),-8,8))
    rgb *= 2**ev
    return np.rint((rgb[:,:,::-1]/(1+rgb[:,:,::-1]))**(1/2.2)*255).astype(np.uint8),ev


class Session:
    def __init__(self):
        self.engine = None
        self.stack = contextlib.ExitStack()

    def close(self):
        self.engine = None
        self.stack.close()

    def render(self, store, job, progress, destination=None, check=None):
        start = time.monotonic()
        args = job['arguments']
        env = args['environment']
        pose = args['pose']
        if runtime.current_identity(env)!=args['identity']:
            raise ValueError('Stale render request')
        file = destination or image_path(store,job)
        file.parent.mkdir(parents=True,exist_ok=True)
        warm = self.engine is not None and self.env==env and self.identity==args['identity']
        if not warm:
            self.close()
            progress(dict(phase='Opening Unreal and preparing textures'))
            self.stack.enter_context(pipeline.lock(Path('/tmp/spear-component-native-writer.lock')))
            import clid_sim_dataset as dataset
            route = dict(environment=env,map_path=dataset.EnvironmentSpec.from_id(env).map_path,
                         samples=[dict(pose=pose)],camera_height_m=1.)
            options = SimpleNamespace(rig=runtime.RIG,editor=runtime.EDITOR,accelerated=True,max_seconds=600)
            self.engine = pipeline.Runtime(route,options,file.parent)
            self.stack.callback(self.engine.close)
            # The long pool sightlines overflowed the default shadow atlas.
            from static_render_settings import StaticRenderSettings
            shadows=StaticRenderSettings(self.engine.instance,self.engine.game,
                                         {'r.Shadow.Virtual.MaxPhysicalPages':16384})
            shadows.apply()
            self.stack.callback(shadows.restore)
            self.env,self.identity = env,args['identity']
        ready = time.monotonic()
        session = self.engine.session
        progress(dict(phase='Settling lighting'))
        session.warmup(pose,30)
        location = dict(pose,id=job['id'])
        for step in range(64):
            if check and step%8==0:check()
            session.capture(location,0,pixels='render_only')
        settled = time.monotonic()
        progress(dict(phase='Rendering 50% light · 8 samples'))
        linear,record,_,_ = capture_mean(session,location,POWER,8,original_only=True)
        if record['power_percent']!=POWER or linear['left'].shape!=(1200,1920,3):
            raise ValueError('Unexpected light or resolution')
        image,ev = display(linear['left'])
        if not cv2.imwrite(str(file),image,[cv2.IMWRITE_PNG_COMPRESSION,2]):
            raise IOError(str(file))
        end = time.monotonic()
        result = dict(seconds=end-start,startup_s=ready-start,settle_s=settled-ready,render_save_s=end-settled,
                      warm=warm,ev=ev,intensity_cd=record['actual_intensity_cd'],url='/api/stills/'+job['id']+'.png')
        if destination is None:
            pipeline.write_json(file.parent/'render.json',dict(arguments=args,result=result))
        return result
