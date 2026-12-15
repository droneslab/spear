# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Prepare surface maps for the naturalistic pass. No field photo is used as the rendered frame."""
from pathlib import Path
import cv2
import numpy as np
cv2.setNumThreads(3)
root=Path(__file__).resolve().parents[1]
assets=root/'input/assets'
old=root/'work/pbr'
out=root/'work/natural/maps';out.mkdir(exist_ok=True)
rng=np.random.default_rng(17)
def sat(x):return np.clip(x,0.,1.)
def mix(a,b,t):
    v=sat(t)[:,:,None]
    return a*(1-v)+b*v
def save(name,tex):
    cv2.imwrite(str(out/(name+'.png')),np.uint8(np.clip(tex if tex.ndim==2 else tex[:,:,::-1],0,255)),[cv2.IMWRITE_PNG_COMPRESSION,2])
def tex(name,channel='diff',canvas=None):
    a=cv2.imread(str(assets/(name+'_'+channel+'_2k.jpg')))
    if canvas:a=cv2.resize(a,canvas,interpolation=cv2.INTER_AREA)
    return np.float32(a[:,:,::-1])
def noise(y,x):
    return cv2.resize(rng.normal(0,1,(y,x)).astype('f'),(w,h),interpolation=cv2.INTER_CUBIC)
def load(name):
    return np.float32(cv2.imread(str(old/(name+'_color.png')))[:,:,::-1])
for j,name in enumerate(['left','right']):
    w,h=3072,1536
    rust=tex('rusty_metal_04',canvas=(w,h))
    crust=tex('rust_coarse_01',canvas=(w,h))
    grain=tex('metal_plate_02',canvas=(w,h))
    if j:rust=rust[:,::-1];crust=crust[:,::-1]
    z=1.32*np.arange(h,0,-1,dtype='f')[:,None]/h
    f=noise(16,32)*.41+noise(88,145)*.28+noise(300,460)*.26+noise(h,w)*.25
    streak=noise(6,290)*.57+noise(12,960)*.18+noise(32,125)*.3
    surface=grain.mean(2)-77
    patina=rust.mean(2)-68
    wear=crust.mean(2)-60
    base=165+f*19+streak*9+patina*.21+surface*.31
    color=base[:,:,None]*np.array([.94,.98,1.],dtype='f')
    line=z+f*.009+streak*.004+noise(7,8)*.015+wear*.00019
    algae=sat((.34-line)*3.6+noise(4,21)*.16)
    color=mix(color,np.array([120,112,72],'f')+wear[:,:,None]*.92,algae*.83)
    color=mix(color,crust*.78+15,sat((.156-line)*80))
    color=mix(color,crust*.3+np.array([16,25,14],'f'),sat((.127-line)*90))
    stains=sat((patina*-1+f*20+streak*10-28)*.018)
    color=mix(color,rust,stains*(.14+algae*.5))
    moss=sat((.15-line)*32)*sat(noise(6,13)*.88+noise(33,105)*.41+f*.25)
    color=mix(color,np.array([44,61,19],'f')+.47*surface[:,:,None],moss)
    save(name+'_color',color)
    save(name+'_rough',139+f*19+surface*.5+streak*7+wear*.18-33*algae-39*moss)
    save(name+'_bump',112+f*13+surface*.45+streak*3+wear*.16+stains*19+moss*39)
for name in ('zinc','liner'):
    base=load(name)
    h,w=base.shape[:2]
    layer=tex('rusty_metal_04',canvas=(w,h))
    metal=tex('rust_coarse_01',canvas=(w,h))
    g=metal.mean(2)-55
    speckle=noise(h,w)
    marks=layer.mean(2)-75
    grey=base.mean(2)
    value=1.+.004*g+.002*marks+.055*speckle
    surface=mix(base,base*.59+metal*.53,.27+noise(17,22)*.13)
    color=surface*value[:,:,None]
    if name=='zinc':
        color*=np.array([1.02,1.08,1.1],dtype='f')
        color=mix(color,np.array([172,154,110],'f')+g[:,:,None],sat((grey-140)*.016)*.51)
        color=mix(color,np.array([34,57,22],'f')+g[:,:,None]*.43,sat((base[:,:,1]-base[:,:,2]-10)*.08)*.64)
    save(name+'_color',color)
    rough=cv2.imread(str(old/(name+'_rough.png')),0)
    save(name+'_rough',rough+g*.54+marks*.16-9)
    save(name+'_bump',cv2.imread(str(old/(name+'_bump.png')),0)*.76+g*.5+speckle*6+20)
for name in ('mud','earth'):
    h=w=2048
    main='forest_ground_05' if name=='earth' else 'brown_mud_02'
    extra='leafy_grass' if name=='earth' else 'brown_mud_rocks_01'
    blend=sat(.43+.46*noise(6,8)+.16*noise(44,61)+.16*noise(380,345))
    albedo=mix(tex(main),tex(extra),blend)
    if name=='mud':
        albedo*=np.array([1.04,.97,.87],'f')
    save(name+'_color',albedo)
    save(name+'_rough',tex('brown_mud_rocks_01','rough').mean(2)+noise(150,140)*13)
    save(name+'_bump',mix(tex(main,'disp'),tex(extra,'disp'),blend).mean(2))
    save(name+'_normal',mix(tex(main,'nor_gl'),tex(extra,'nor_gl'),blend))
