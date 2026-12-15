# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Deterministic albedo and roughness masks. The angular zero is the invert."""
import numpy as np,sys
from pathlib import Path
from PIL import Image
from scipy.ndimage import map_coordinates

root=Path(__file__).resolve().parents[1]
out=root/'work/pbr'
rng=np.random.default_rng(110)
def clamp(x):return np.clip(x,0.,1.)
def blend(c,color,m):
    return c+(np.array(color,'f')-c)*clamp(m)[:,:,None]
def rgb(x):return np.broadcast_to(np.float32(x),(h,w,3)).copy()
def noise(a,b=None):
    b=b or a
    field=rng.standard_normal((max(int(h/a),2),max(int(w/b),2)),dtype=np.float32)
    if a==1 and a==b:return field
    return map_coordinates(field,(Y*field.shape[0]/h,X*field.shape[1]/w),order=1,mode='grid-wrap')*1.46
def save(name,color,rough,bump):
    for suffix,x in [('color',color/255),('rough',rough),('bump',bump)]:
        Image.fromarray(np.uint8(clamp(x)*255)).save(out/(name+'_'+suffix+'.png'),compress_level=2)

def dimensions(width,height):
    global w,h,X,Y
    w,h=width,height
    Y,X=np.indices((h,w),dtype='f')

dimensions(2048,1280)
for metal in [True,False]:
    p='zinc' if metal else 'liner'
    # Resample field-derived masks in bore coordinates.
    mask=np.asarray(Image.open(root/'site'/(p+'.jpg')).resize((w,h)),dtype='f')/255
    a=(Y/h-.5)*2*np.pi
    height=.60-.60*np.cos(a)
    distance=X/w*6.144
    fine=noise(1)
    field=mask[:,:,0]-.5
    clouds=noise(106)*.52+noise(37)*.33+noise(14)*.29+noise(5)*.24+noise(2)*.14
    dirt=clamp(.51+.32*clouds+.1*noise(14)+field*.4)
    base=blend(rgb([138,144,144] if metal else [179,151,99]),[63,55,45] if metal else [72,66,52],dirt)
    wet=clamp((.17-height+clouds*.055+field*.13)*5.5)
    streak=clamp((noise(80,4)+.3*clouds-1.32)*1.4)
    base=blend(base,[74,52,34],.26*streak)
    base=blend(base,[43,34,26],wet*.9)
    moss=clamp((mask[:,:,1]-.22+clouds*.095+fine*.036)*2.3)*clamp(1.-np.abs(height-.19)*3.6)
    base=blend(base,[70,86,26],moss*.88)
    speck=clamp((noise(4)*.65+clouds*.39+noise(2)*.33+1.1*mask[:,:,2]-1.78)*2.7)
    crust=clamp((clouds+noise(18)*.36+noise(5)*.21+fine*.07-1.6)*3.4)
    base=blend(base,[215,213,190],speck+.91*crust)
    base*=np.maximum(.4,1+.06*fine+field*.74+.053*noise(1.65))[:,:,None]
    # Gravel and water are separate geometry. These dark marks stay fixed to the material.
    rough=.47-.21*wet+.075*noise(8)+.11*clouds+.13*crust-.10*mask[:,:,2]+.06*fine
    bump=.44+.082*fine+.064*noise(2.4)+.055*clouds+.11*field+.19*crust+.13*speck
    save(p,base,rough,bump)

dimensions(2048,1024)
for right in [False,True]:
    z=(1-Y/h)*1.32
    fine=noise(1)
    oxidation=noise(180)*.38+noise(57)*.32+noise(16)*.24+noise(6)*.18+noise(2)*.13
    streak=noise(154,4)*.4+noise(62,17)*.48+noise(280,1.5)*.22
    dark=clamp((oxidation+.4*streak+.21*fine-1.1)*3)
    base=blend(rgb([169,172,170]),[87,96,93],clamp(.44+.25*oxidation+.08*streak+.53*dark))
    edge=z+.011*oxidation+.004*fine+.016*noise(192)+.006*streak
    wet=clamp((.19-edge)*33)
    base=blend(base,[162,138,99],.42*clamp((.32-edge)*9))
    rust=clamp((.173-edge)*102)
    base=blend(base,[122,63,37],rust)
    algae=clamp((.139-edge+.023*noise(21))*105)
    base=blend(base,[44,42,28],algae)
    moss=clamp((.15-edge+.039*noise(41)) *60)*clamp((noise(53)+oxidation*.44+.22)*1.1)
    base=blend(base,[64,80,24],moss)
    base=base*np.maximum(.2,1+.065*fine+.045*noise(2)+.064*oxidation+.03*streak)[:,:,None]
    save('right' if right else 'left',base,.49+.049*oxidation+.04*streak-.17*wet+.16*moss+.09*fine,
         .57+.063*fine+.035*noise(3)+.016*streak-.1*rust+.13*moss+.06*oxidation)

dimensions(1536,1536)
for name in ('earth','mud'):
    fine=noise(1)
    f=noise(144)*.57+noise(44)*.34+noise(13)*.36+noise(6)*.38+noise(2)*.25
    bits=clamp((noise(5)+noise(2)*.33+f*.63-1.73)*4)
    value=clamp(.5+f*.28+fine*.085)
    base=blend(rgb([117,107,79] if name=='earth' else [132,102,71]),[45,34,25] if name=='earth' else [58,38,23],value)
    base=blend(base,[172,157,123],bits*.68)
    if name=='earth':
        base=blend(base,[83,91,41],clamp(.8*noise(95)+.47*f+.21*fine)*.83)
    save(name,base*(1+.11*fine[:,:,None]),.68+f*.06+.1*fine,.47-.12*f-.09*fine+.23*bits)
