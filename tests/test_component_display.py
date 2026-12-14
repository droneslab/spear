# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from route_studio.library import component_image
from spear_component_sequence import CALIBRATION


def test_display_components():
    a = np.full((4,6,8),.01,np.float32)
    f = np.zeros_like(a)
    f[0] = .25
    values = {'A':a,'F':f,'C1':f-.1,'C2':-f}

    def view(mode,channel='all',exposure=4000):
        return component_image(values,CALIBRATION,mode,exposure,channel,1)

    assert view('A').shape == (12,16,3)
    assert view('A',exposure=16000).mean() > view('A').mean()
    assert view('F')[:,:,2].min() > 0
    assert not view('F')[:,:,:2].any()
    assert view('A+F')[:,:,1].min() > 0
    assert view('F','R').min() > 0
    assert not view('F','G1').any()
    assert view('C1','R')[0,0,2] > view('C1','R')[0,0,0]
    assert view('C2','R')[0,0,0] > view('C2','R')[0,0,2]
    assert np.array_equal(view('C2','B'),view('C2','G2'))
