# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Fitted bank flora from CC0 Poly Haven scans. See input/assets/plants/CREDITS.json."""

from pathlib import Path
from math import pi, sin, cos, exp
import random
import bpy
from mathutils import Vector, Quaternion
from PIL import Image, ImageFilter
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT/'input/assets/plants'


def load_meshes(name):
    src = ASSETS/name
    with bpy.data.libraries.load(str(src/f'{name}_1k.blend'),link=False) as (library,append):
        append.objects = sorted(o for o in library.objects if 'geo' not in o and
                                ('LOD' not in o or o.endswith('LOD0')) and o.startswith(name+'_'))
    meshes = []
    for obj in append.objects:
        data = obj.data
        if obj.type=='MESH':
            meshes.append((obj.name,data))
            for mat in data.materials:
                for node in mat.node_tree.nodes:
                    if node.type=='TEX_IMAGE' and node.image:
                        path=src/'textures'/Path(node.image.filepath).name
                        if not path.is_file():
                            raise FileNotFoundError(path)
                        node.image.filepath = str(path)
                    if node.type=='GROUP':
                        # Keep asset-specific translucency, transparency, roughness and normal maps.
                        for k,v in [('Saturation',.96),('Dead Amount',.065),('Wetness',.04)]:
                            if k in node.inputs and not node.inputs[k].is_linked:
                                node.inputs[k].default_value=v
        bpy.data.objects.remove(obj,do_unlink=True)
    if not meshes:raise ValueError(name)
    return meshes


def add_plants(height):
    rng=random.Random(52025110)
    u,r,choose=rng.uniform,rng.random,rng.choice
    tau=2*pi
    field=bpy.data.collections.new('May | Poly Haven ground cover')
    bpy.context.scene.collection.children.link(field)
    grasses=load_meshes('grass_medium_01')
    tufts=[pair for pair in grasses if 'tiny' not in pair[0] and 'tall' not in pair[0]]
    tufts.extend(load_meshes('grass_medium_02')[:3])
    tall=[pair for pair in grasses if 'tall' in pair[0]]
    small=[pair for pair in grasses if 'tiny' in pair[0]]
    dandelions=load_meshes('dandelion_01')
    nettles=load_meshes('nettle_plant')
    weeds=load_meshes('weed_plant_02')
    branches=load_meshes('dry_branches_medium_01')
    # Estimate plant cover from low-pass green contrast of the real aerial atlas.
    with Image.open(ROOT/'work/dronefit/ground_field.jpg') as img:
        atlas=np.asarray(img.resize((224,224)).filter(ImageFilter.GaussianBlur(1.8)),np.float32)
    def patch(x,y):
        red,green,blue=atlas[int((3.5-y)*32)%224,int((x+4)*32)%224,:3]
        score=(2*green-red-blue)/(green+red+blue+1)
        base=min(1,max(.04,(score-.058)*4.3))
        crown=exp(-((x-.135)**2/.065+(y+.74)**2/.23))
        return min(1,float(.08+.78*base+.53*crown+.13*sin(14*y+sin(x*15))+.11*cos(9*x+5*y)))

    def plant(pair,x,y,size,flatness=.62,heading=None,branch=False):
        if x<0 and abs(y)<(1.17 if x< -2 else .66-.22*x):return
        h=height(x,y)
        if h is None or not np.isfinite(h) or h<.038:return
        # Ground mesh lives 17 mm beneath the nominal fit. Slope-following
        # rosettes need the local tangent while the rushes grow upwards.
        span=.105 if branch else .055
        def diff(a,b):
            left=height(x-a,y-b);right=height(x+a,y+b)
            return 0. if left is None or right is None else max(-1,min(1,(left-right)/(2*span)))
        normal=Vector((diff(span,0)*flatness,diff(0,span)*flatness,1)).normalized()
        q=Vector((0,0,1)).rotation_difference(normal)
        angle=heading if heading is not None else u(0,tau)
        label,mesh=pair
        ob=bpy.data.objects.new(label,mesh)
        field.objects.link(ob)
        ob.rotation_mode='QUATERNION'
        ob.rotation_quaternion=q@Quaternion((0,0,1),angle)@Quaternion((1,0,0),u(-.095,.095))
        ob.scale=(size*u(.93,1.06),size*u(.91,1.08),size*u(.85,1.17))
        if branch:
            zmin=min(v[2] for v in ob.bound_box)
            sink=.017+size*zmin+.018
        else:
            sink=.018+size*u(.001,.007)
        ob.location=(x,y,h-sink)
        ob['asset']=label
        return ob

    # Clumped variation across the bank with gaps rather than a continuous lawn.
    for i in range(655):
        if i<440:
            x,y=u(-2.45,2.4),u(-2.4,2.4)
        elif i<565:
            x,y=u(.3,4.2),u(-4.5,4.5)
        else:
            x,y=u(-3.4,.0),u(-4.2,4.2)
        density=patch(x,y)
        if r()>density+.21:continue
        radius=u(.06,.245)
        species=choose((tufts,tufts,tufts,tufts,tall,small))
        if density<.32:species=small
        for _ in range(2+int(density*u(2,7))):
            a,b=rng.gauss(x,radius*.63),rng.gauss(y,radius*.65)
            gain=u(.67,1.37)*(.96+.38*density)
            plant(choose(species),a,b,gain,.38)
    # Deliberate rank growth beside the right rim and thin overhang on the crown.
    for cx,cy,amount in ((.18,-.74,38),(.17,.92,26),(-1.72,-1.16,30),(-.86,1.3,16),(.12,.0,16)):
        for i in range(amount):
            x,y=rng.gauss(cx,.16),rng.gauss(cy,.17)
            group=tall if cy<-.5 and i%3==1 else tufts
            plant(choose(group),x,y,u(.62,1.02),.54)

    for i in range(84):
        x,y=u(-2.26,2.45),u(-2.48,2.46)
        if r()>patch(x,y)+.27:continue
        species=choose((weeds,nettles,nettles,dandelions[2:]))
        for j in range(rng.randint(2,7)):
            a,b=rng.gauss(x,.105),rng.gauss(y,.105)
            plant(choose(species),a,b,u(.9,1.53),.92 if species!=nettles else .32)
    for i in range(26):
        x,y=u(-.33,3.5),u(-2.7,2.7)
        if patch(x,y)>.34:
            plant(choose(dandelions[:2]),x,y,u(.53,.92),.70)
    # Small pockets of windfall on the upper right bank and behind the apron.
    for x,y in ((-.6,-2.56),(-1.96,-1.84),(.67,2.2),(1.1,-3.1),(-.3,1.1)):
        for i in range(rng.randint(2,4)):
            plant(choose(branches),rng.gauss(x,.122),rng.gauss(y,.084),u(.26,.66),1.,u(-1,1),True)
    # Dense bands of established growth separated by open, trampled pockets.
    for cx,cy,num,width in [(.4,-1.06,75,.24),(-1.46,-1.61,78,.33),(-.8,1.4,82,.35),
                            (.4,1.4,88,.42),(-2.4,-1.21,70,.25),(-1.8,1.75,33,.28),
                            (1.3,-2.1,70,.26),(1,-.65,47,.24),(.43,-.2,32,.22)]:
        for _ in range(num):
            x,y=rng.gauss(cx,width),rng.gauss(cy,width)
            species=choose((nettles,nettles,nettles,weeds,dandelions[:2],tall))
            plant(choose(species),x,y,u(1.11,2.08),.37)
    for i in range(190):
        x,y=u(-2.3,1.7),u(-2.6,2.35)
        plant(choose(weeds),x,y,u(.9,1.6),.91)
    # Soften the upper silhouette with backlit tufts, taller stalks and stray nettles.
    for i in range(2350):
        if i < 1310:
            x,y=u(1.6,6.8),u(-4.5,4.5)
        else:
            x,y=u(-3,2.6),u(1.95,4.45)*choose((-1,1))
        clump=.52+.22*sin(5.63*x+sin(y*6.25))+.13*cos(3.2*y-3*x)
        if r()>clump+.18:continue
        species=choose((tufts,tall,tufts,tall,weeds,nettles))
        plant(choose(species),x,y,u(.97,1.87)+.39*clump,.44)
        if r()<.4:plant(choose(tufts),x+.13,y+.08,u(.84,1.48),.49)
    for i in range(105):
        x,y=u(-2.6,-1.61),u(1.17,1.68)*choose((-1,1))
        plant(choose(choose((weeds,tufts,tall,nettles))),x,y,u(.83,1.81),.52)
    return field
