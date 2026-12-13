# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Create an original repeating 2 m tiled surface with chips and recessed grout."""
import cv2
import numpy as np


def bake(folder,spec):
    rng=np.random.default_rng(spec['seeds']['materials'])
    a=spec['appearance']
    y,x=np.indices((1024,1024))
    edge=np.minimum.reduce([x%128,y%128,127-x%128,127-y%128])
    grout=edge<2
    tint=rng.normal(1,.065,(8,8))[y//128,x//128]
    dirt=cv2.GaussianBlur(rng.random(x.shape).astype(np.float32),(0,0),6)
    wet=np.clip((.51-dirt)*38,0,1)*a['dampness']
    damage=((edge<10)&(dirt<.5-a['damage']*.01)&(rng.random(x.shape)<.25*a['damage']))
    base=np.array([186,201,179])*tint[:,:,None]
    base[grout|damage]=[88,92,86]
    base*=(1-.3*wet)[:,:,None]
    base+=rng.normal(0,3,base.shape)
    rough=np.where(grout|damage,205,120-84*wet)
    height=cv2.GaussianBlur((~(grout|damage)).astype(np.float32),(5,5),1)
    dy,dx=np.gradient(height)
    n=np.stack((-dx,dy,np.ones_like(dx)),axis=2)
    n/=np.linalg.norm(n,axis=2,keepdims=True)
    for key,pixels in [('TileColor',base),('TileNormal',(n[:,:,::-1]+1)*127.5),('TileRough',rough)]:
        path=folder/(key+'.png')
        if not cv2.imwrite(str(path),np.clip(pixels,0,255).astype(np.uint8)):
            raise OSError(str(path))
