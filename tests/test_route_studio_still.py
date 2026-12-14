# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from route_studio import still
from route_studio.store import Store


def test_still_bound_to_pose_and_survey(tmp_path):
    store=Store(tmp_path)
    identity=dict(map_sha256='native',rig_sha256='rig')
    mapping=dict(id='survey',environment='sewer',**identity)
    pose=dict(eye=[1.5,-2,3],yaw=-45,pitch=7)
    with patch.object(still.runtime,'current_identity',return_value=identity):
        first=still.request(store,mapping,pose)
        assert first['arguments']['pose']['location']==dict(x=150,y=-200,z=300)
        assert first['arguments']['power']==50
        assert still.request(store,mapping,pose)['id']==first['id']
        assert store.claim(stills_only=True)['id']==first['id']
        path=still.image_path(store,first)
        path.parent.mkdir(parents=True)
        path.write_bytes(b'cached')
        store.update('jobs',first['id'],status='complete')
        assert still.request(store,mapping,pose)['status']=='complete'
        assert still.request(store,mapping,dict(pose,yaw=12))['id']!=first['id']
        with pytest.raises(ValueError):
            still.request(store,mapping,dict(pose,pitch=91))
        with pytest.raises(ValueError):
            still.request(store,dict(mapping,map_sha256='old'),pose)
        assert not store.all('routes')


def test_still_display():
    rgb=np.full((16,16,3),.1,dtype=np.float32)
    rgb[1,1]=[4,0,0]
    bgr,ev=still.display(rgb)
    assert bgr[1,1,2]>0 and not bgr[1,1,:2].any()
    assert bgr.dtype==np.uint8 and ev>0


def test_route_preparation_stops_before_capture(tmp_path):
    from route_studio import route_video
    store=Store(tmp_path)
    job=store.enqueue('preview',route_id='r',native_video=True,route_sha256='stable')
    row=dict(id='r',sha256='stable',validation=dict(passed=True,route_sha256='stable'))
    route=dict(sha256='stable',samples=[dict(pose={},timestamp_ns=0)])
    store.update('jobs',job['id'],stop_requested=True)
    with patch.object(runtime_module:=route_video.runtime,'document',return_value=route), \
         patch.object(runtime_module,'survey_identity',return_value={}), \
         patch.object(still.Session,'render') as render:
        with pytest.raises(route_video.Cancelled):
            route_video.prepare(store,row,job,lambda _:None)
        render.assert_not_called()
        assert not list(tmp_path.rglob('preview.mp4'))


def test_preview_movie_center_crop(tmp_path):
    import contextlib
    import cv2
    from route_studio import route_video
    store=Store(tmp_path)
    job=store.enqueue('preview',route_id='r',native_video=True,route_sha256='stable')
    row=dict(id='r',sha256='stable',validation=dict(passed=True,route_sha256='stable'))
    route=dict(sha256='stable',fps=10,samples=[dict(pose={},timestamp_ns=i*100000000) for i in range(3)])
    rgb=np.zeros((600,960,3),np.float32)
    rgb[:,30:930,0]=1
    with patch.object(route_video.runtime,'document',return_value=route), \
         patch.object(route_video.runtime,'survey_identity',return_value={}), \
         patch.object(route_video.runtime,'preview_camera',return_value=contextlib.nullcontext(lambda _:rgb)):
        result=route_video.prepare(store,row,job,lambda _:None)
    cap=cv2.VideoCapture(result['path'])
    try:
        ok,image=cap.read()
        assert ok and image.shape==(600,900,3)
        assert image[:,:,2].min()>80 and image[:,:,0].max()<10
        assert result['frame_count']==3
    finally:
        cap.release()
