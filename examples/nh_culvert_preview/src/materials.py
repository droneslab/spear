# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Build periodic detail maps from registered ZED observations. Not photometric albedo."""
import json
import numpy as np
import cv2
from scipy.optimize import least_squares
from scipy.ndimage import gaussian_filter
from pathlib import Path
root=Path('/mnt/share/nas/per/VISION-Data/8-23-2025/tum_export_run1')
files=[line.split() for line in (root/'associations.txt').read_text().splitlines()]
rng=np.random.default_rng(110)
measure=[]
def unit(v):return v/np.linalg.norm(v)
def fit(i):
    _,rgb,_,dep=files[i]
    img=cv2.imread(str(root/rgb))[:,:,::-1].astype(float)
    depth=cv2.imread(str(root/dep),-1)/1000.
    f,u,v=263.93359375,322.2793,180.0757
    y,x=np.indices(depth.shape)
    cloud=np.stack(((x-u)/f,(y-v)/f,np.ones_like(y)),axis=-1)*depth[:,:,None]
    xyz=cloud[(depth>.4)&(depth<2.2)][::37]
    def axis(r):return np.array([r[0],r[1],0]),unit(np.array([r[2],r[3],1.]))
    def fun(r):
        o,d=axis(r)
        return np.linalg.norm(np.cross(xyz-o,d),axis=1)-r[4]
    r=least_squares(fun,[0.,0.,0.,0.,.6],loss='soft_l1',f_scale=.015,max_nfev=40).x
    o,d=axis(r)
    right=unit(np.cross([0,1,0],d));down=unit(np.cross(d,right))
    measure.append(dict(image=rgb,depth=dep,camera_axis=d.tolist(),centre_m=o.tolist(),radius_m=float(r[4]),median_abs_radial_residual_m=float(np.median(np.abs(fun(r)))),points=len(xyz)))
    print(i,len(xyz),np.round(r,3),np.round(np.median(abs(fun(r))),4))
    V,U=np.indices((1024,192))
    # Angle runs from crown to crown with invert at mid texture.
    angle=(V/1024-.5)*np.pi*2
    wall=o+(.885+U[:,:,None]*.003)*d+r[4]*(np.sin(angle[:,:,None])*right+np.cos(angle[:,:,None])*down)
    uv=wall[:,:,:2]/wall[:,:,2:]*f+[u,v]
    pix=cv2.remap(img,uv.astype('f'),None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT)
    grey=pix.mean(2)
    field=gaussian_filter(grey,(32,26))
    # High frequency surface variation only. Suppress near-field lighting gradients.
    detail=np.clip((grey-field)/np.maximum(field,50),-.65,.75)
    stain=np.clip((pix[:,:,1]-pix[:,:,2])/np.maximum(grey,60),-.06,.29)
    return np.stack([detail,stain,grey/255],2)
def tile(seq,name):
    out=np.zeros((1024,2048,3));w=np.zeros((1024,2048))
    for n,i in enumerate(seq):
        pix=fit(i)
        uv=(n*128+np.arange(192))%2048
        weights=np.minimum(1,np.minimum(np.arange(192),191-np.arange(192))/64)
        out[:,uv]+=pix*weights[None,:,None];w[:,uv]+=weights
    out/=w[:,:,None]
    detail,stain,grey=out.transpose(2,0,1)
    def noise(sigma):
        x=gaussian_filter(rng.standard_normal(detail.shape),sigma,mode='wrap')
        return x/x.std()
    fur=noise(22)*.067+noise(6)*.07+noise(1.6)*.069+noise(.44)*.09
    value=detail*.79+fur
    green=noise(45)*.42+noise(14)*.23+noise(2)*.11+stain*2
    fleck=np.clip((value+.25*noise(28)-.42)*2.5,0,1)
    # Store masks, not final colours. Access linear data in shader.
    texture=np.stack([.5+.46*value, .35+green*.4, fleck],2)
    cv2.imwrite('site/'+name+'.jpg',np.uint8(np.clip(texture[:,:,::-1]*255,0,255)),[cv2.IMWRITE_JPEG_QUALITY,95])
tile(np.linspace(390,780,16,dtype=int),'zinc')
tile(np.linspace(954,1092,16,dtype=int),'liner')
Path('work/cylinder-fits.json').write_text(json.dumps(measure,indent=1))
