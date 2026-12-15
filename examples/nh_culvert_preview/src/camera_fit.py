# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import numpy as np
from scipy.optimize import least_squares
import json
def rotation(yaw,down,roll):
    fwd=np.array([np.cos(yaw)*np.cos(down),-np.sin(yaw)*np.cos(down),-np.sin(down)])
    R=np.array([-np.sin(yaw),-np.cos(yaw),0])
    U=np.cross(R,fwd)
    return np.array([R*np.cos(roll)-U*np.sin(roll),R*np.sin(roll)+U*np.cos(roll),fwd])
def project(p,pts):
    X,Y,Z=(rotation(*p[3:6])@(np.array(pts)-p[:3]).T)
    return np.array([600+p[-1]*X/Z,338-p[-1]*Y/Z]).T
def fit(p):
    pts=[[0,0,1.205],[0,.61,.60],[0,-.61,.60],[0,0,.60],[-2.1,-1.077,.29],[-2.1,-1.077,.026],[-1, .84,.775],[-1,-.84,.775]]
    obs=[[392,163],[210,310],[526,300],[370,310],[1056,453],[1040,530],[133,378],[700,255]]
    pix=project(p,pts)
    a=project(p,[[-2.1,-1.077,.026],[-2.1,1.077,.026]])
    s=(a[1,1]-a[0,1])/(a[1,0]-a[0,0])
    return np.r_[((pix-obs)*np.array([1,.63,.8,1,1,.8,.35,.38])[:,None]).ravel(),(a[0,1]+s*(748-a[0,0])-673)*.8,(p[-1]-798)*.15,p[5]*200]
if __name__=='__main__':
    v=least_squares(fit,[-2.85,.67,1.35,.52,.32,0,795],bounds=([-5,-1,.8,-1,0,-.2,630],[-2.13,2,3,1.2,.95,.2,1190])).x
    print(v,fit(v))
    print(project(v,[[0,0,1.205],[0,.61,.60],[0,-.61,.60],[0,0,.60],[-2.1,-1.077,.29],[-2.1,-1.077,.026],[-1, .84,.775],[-1,-.84,.775]]))
    json.dump(dict(p=v.tolist(),rotation=rotation(*v[3:6]).tolist()),open('work/viewfit.json','w'))
