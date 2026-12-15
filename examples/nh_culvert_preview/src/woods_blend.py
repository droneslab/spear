# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Build a separate wooded approach from the same geometry used in Traverse."""
import argparse
from pathlib import Path
import json
import math
import random

import bpy
import numpy as np
from mathutils import Vector
from scipy.spatial import cKDTree

root=Path(__file__).resolve().parents[1]
work=root/'work/wood'
assets=root/'site/forest'
source=root/'model/Culvert110_natural.blend'
output=root/'model/Culvert110_woodland.blend'
parser=argparse.ArgumentParser()
parser.add_argument('--final',action='store_true')
parser.add_argument('--reuse',action='store_true')
parser.add_argument('--width',type=int,default=960)
parser.add_argument('--samples',type=int,default=6)
parser.add_argument('--name',default='creek-test')
parser.add_argument('--ev',type=float,default=2.2)
args=parser.parse_args()
rng=random.Random(394)
bpy.ops.wm.open_mainfile(filepath=str(output if args.reuse else source),load_ui=False,use_scripts=False)
bpy.context.preferences.filepaths.save_version=0
scene=bpy.context.scene

def mesh(name,v,f,uv=None,color=None,material=None):
    d=bpy.data.meshes.new(name)
    d.vertices.add(len(v));d.vertices.foreach_set('co',np.asarray(v,dtype='f').ravel())
    d.loops.add(f.size);d.loops.foreach_set('vertex_index',np.asarray(f,dtype='i').ravel())
    d.polygons.add(len(f))
    d.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
    d.polygons.foreach_set('use_smooth',np.ones(len(f),dtype=bool))
    d.update(calc_edges=True)
    if uv is not None:
        attr=d.uv_layers.new(name='UVMap')
        attr.data.foreach_set('uv',np.asarray(uv,dtype='f').ravel())
    if color is not None:
        attr=d.color_attributes.new(name='Pigment',type='BYTE_COLOR',domain='POINT')
        attr.data.foreach_set('color',color.ravel())
    d.materials.append(material)
    return d

def clip(o):
    old=o.data
    v=np.empty((len(old.vertices),3),'f');old.vertices.foreach_get('co',v.ravel())
    f=np.empty((len(old.polygons),3),'i');old.loops.foreach_get('vertex_index',f.ravel())
    keep=v[f,0].max(axis=1)>-2.055
    uv=color=None
    if old.uv_layers:
        uv=np.empty((len(f),3,2),'f');old.uv_layers[0].data.foreach_get('uv',uv.ravel())
        uv=uv[keep]
    if old.color_attributes:
        color=np.empty((len(v),4),'f');old.color_attributes[0].data.foreach_get('color',color.ravel())
    ids,inv=np.unique(f[keep],return_inverse=True)
    o.data=mesh(o.name,v[ids],inv.reshape(-1,3),uv,color[ids] if color is not None else None,old.materials[0])
    bpy.data.meshes.remove(old)

def material(name,file,factor=1.):
    m=bpy.data.materials.new('Creek '+name)
    m.use_nodes=True;t=m.node_tree
    bs=t.nodes['Principled BSDF']
    bs.inputs['Roughness'].default_value=.8
    bs.inputs['Specular IOR Level'].default_value=.15
    tex=t.nodes.new('ShaderNodeTexImage')
    tex.image=bpy.data.images.load(str(assets/file))
    tex.location=(-880,300)
    mix=t.nodes.new('ShaderNodeMixRGB');mix.blend_type='MULTIPLY'
    mix.inputs[0].default_value=1
    mix.inputs[2].default_value=(factor,factor,factor,1.) if name!='rocks' else (.42,.5,.61,1.)
    t.links.new(tex.outputs[0],mix.inputs[1]);t.links.new(mix.outputs[0],bs.inputs[0])
    bump=t.nodes.new('ShaderNodeBump')
    bump.inputs['Distance'].default_value=.022
    bump.inputs['Strength'].default_value=.42
    t.links.new(tex.outputs[0],bump.inputs['Height']);t.links.new(bump.outputs[0],bs.inputs['Normal'])
    if name=='bank':
        # Dark silt and gravel below the water, leaf litter and low herbs above it.
        geo=t.nodes.new('ShaderNodeNewGeometry')
        z=t.nodes.new('ShaderNodeSeparateXYZ')
        t.links.new(geo.outputs[0],z.inputs[0])
        layer=t.nodes.new('ShaderNodeTexImage')
        layer.image=bpy.data.images.load(str(assets/'brown_mud_leaves_01.jpg'))
        fil=t.nodes.new('ShaderNodeTexNoise');fil.inputs['Scale'].default_value=1.75;fil.inputs['Detail'].default_value=5.8
        t.links.new(geo.outputs[0],fil.inputs[0])
        fac=t.nodes.new('ShaderNodeMapRange')
        fac.inputs[1].default_value=.35;fac.inputs[2].default_value=.69
        t.links.new(fil.outputs[0],fac.inputs[0])
        herbs=t.nodes.new('ShaderNodeMixRGB')
        t.links.new(fac.outputs[0],herbs.inputs[0]);t.links.new(tex.outputs[0],herbs.inputs[1]);t.links.new(layer.outputs[0],herbs.inputs[2])
        soil=t.nodes.new('ShaderNodeTexImage')
        soil.image=bpy.data.images.load(str(root/'input/assets/brown_mud_rocks_01_diff_2k.jpg'))
        grade=t.nodes.new('ShaderNodeMapRange')
        grade.inputs[1].default_value=.023;grade.inputs[2].default_value=.129
        t.links.new(z.outputs['Z'],grade.inputs[0])
        wet=t.nodes.new('ShaderNodeMixRGB')
        t.links.new(grade.outputs[0],wet.inputs[0]);t.links.new(soil.outputs[0],wet.inputs[1]);t.links.new(herbs.outputs[0],wet.inputs[2])
        t.links.new(wet.outputs[0],mix.inputs[1]);t.links.new(wet.outputs[0],bump.inputs['Height'])
        bump.inputs['Distance'].default_value=.064;bump.inputs['Strength'].default_value=.78
    return m

def thin_leaves(mesh):
    import bmesh
    bm=bmesh.new();bm.from_mesh(mesh)
    material=next(i for i,m in enumerate(mesh.materials) if m.name.startswith('leaves'))
    faces=[f for f in bm.faces if f.material_index==material]
    drop=[]
    for face in faces:
        if face.tag:continue
        linked=[e for v in face.verts for e in v.link_faces]
        for p in linked:p.tag=True
        if rng.random()>.18:drop.extend(face.verts)
    bmesh.ops.delete(bm,geom=list(set(drop)),context='VERTS')
    bm.to_mesh(mesh);bm.free()

def add_shrubs(spec,forest):
    import sys
    from math import sin,cos
    sys.path.insert(0,str(root/'src'))
    from foliage import Batch
    stems,leaves=Batch(),Batch()
    u=rng.uniform
    def move(p,theta,length,dz):
        return p+Vector((cos(theta)*length,sin(theta)*length,dz))
    def twig(a,b,w):
        d=b-a
        side=d.orthogonal().normalized()
        mid=a.lerp(b,.54)+side*d.length*u(-.1,.1)
        color=u(.032,.104)
        for normal in (side,d.cross(side).normalized()):
            stems.strip([(*a,*(w*normal),1.),(*mid,*(w*.74*normal),.88),(*b,*(w*.36*normal),1.)],(color,color*.77,color*.63))
    for kind,x,y,z,az,h,k in spec['trees']:
        if kind=='jacaranda_tree' or x< -13 or abs(z)>8:continue
        base=Vector((x,-z,y+.06))
        green=u(.63,1.16)
        for i in range(rng.randint(4,10)):
            a=u(0,math.tau)
            stalk=move(base,a,u(.09,.51),u(.36,1.4))
            twig(base,stalk,.008)
            for j in range(5):
                yaw=a+j*2.43
                start=base.lerp(stalk,u(.33,1.))
                end=move(start,yaw,u(.17,.57),u(.075,.39))
                twig(start,end,.004)
                for sign in (-1,1):
                    p=start.lerp(end,u(.5,.84))
                    q=move(p,yaw+sign*.67,u(.1,.33),u(.03,.3))
                    twig(p,q,.0021)
                    if rng.random()<.29:continue
                    for t in range(11):
                        ang=2.38*t+yaw
                        a1=p.lerp(q,.07+.083*t)
                        d=u(.023,.092)
                        width=d*u(.15,.34)
                        w=Vector((-sin(ang)*width,cos(ang)*width,width*u(-.93,.93)))
                        tip=move(a1,ang,d,d*u(-.44,.84))
                        middle=a1.lerp(tip,.49)+Vector((0,0,d*.17))
                        tint=green*u(.6,1.14)
                        leaves.strip([(*a1,.001,0,0,.48),(*middle,*w,.9),(*tip,0,0,0,1.09)],
                                  (.124*tint,.279*tint,.028*tint))
    stems.emit(forest,'Briar shoots',.04)
    leaves.emit(forest,'May leaf buds',.39,True)

def add_wood():
    spec=json.loads((work/'scene.json').read_text())
    plants={}
    prune=[]
    for ob in list(scene.objects):
        if ob.get('asset'):
            plants[ob['asset']]=ob.data
            if ob.location.x< -2.06:prune.append(ob)
        elif ob.name.startswith(('Cut bank','Bank end','Pebble bed','Flow surface','Fine sedges','Water grass','Gravel ')):
            clip(ob)
    bpy.data.batch_remove(ids=prune)
    forest=bpy.data.collections.new('06   Creek and riparian forest')
    scene.collection.children.link(forest)
    mats={'bark':material('bark','bark.jpg',.86),'rocks':material('rocks','rock.jpg',1.28),
          'bank':material('bank','forest_leaves_03.jpg',.47),'water':bpy.data.materials['Runoff | water 1.333']}
    for name in spec['meshes']:
        v=np.fromfile(work/(name+'.xyz'),'f').reshape(-1,3)[:,[0,2,1]].copy()
        v[:,1]*=-1
        f=np.fromfile(work/(name+'.faces'),'i').reshape(-1,3)
        uv=np.fromfile(work/(name+'.uv'),'f').reshape(-1,2)
        if name=='bank':
            bank=v
        if name=='water':
            x,y=v[:,:2].T
            v[:,2]+=.0012*np.sin(32*x+3.3*np.sin(9*y+x*3))+.00074*np.sin(16*x-10*y+np.sin(y*24+x*3))
            a,b,c=v[f].transpose(1,0,2)
            if np.median(np.cross(b-a,c-a)[:,2])<0:f=f[:,[0,2,1]]
        d=mesh('Wood '+name,v,f,uv[f],material=mats[name])
        ob=bpy.data.objects.new('Creek '+name,d)
        forest.objects.link(ob)
        if name=='rocks':
            import bmesh
            bm=bmesh.new()
            bm.from_mesh(d)
            bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=.00005)
            bm.to_mesh(d);bm.free()
            mod=ob.modifiers.new('Stream abrasion','SUBSURF')
            mod.levels=1;mod.render_levels=1
            tex=bpy.data.textures.new('Weathered edges','CLOUDS')
            tex.noise_scale=.041
            disp=ob.modifiers.new('Shale','DISPLACE')
            disp.texture=tex;disp.strength=.009
        elif name=='bark':
            tex=bpy.data.textures.new('Trunk relief','CLOUDS')
            tex.noise_scale=.196
            disp=ob.modifiers.new('Trunk relief','DISPLACE')
            disp.texture=tex;disp.strength=.021

    # Reuse compact mesh data from the web version, with thinner spring foliage.
    trees={}
    for kind in sorted({s[0] for s in spec['trees']}):
        bpy.ops.import_scene.gltf(filepath=str(assets/(kind+'.glb')))
        ob=bpy.context.selected_objects[0]
        trees[kind]=ob.data
        thin_leaves(ob.data)
        for m in ob.data.materials:
            if not m.name.startswith('leaves'):continue
            nodes=m.node_tree.nodes;links=m.node_tree.links
            bs=nodes['Principled BSDF']
            tex=nodes['Image Texture']
            col=nodes.new('ShaderNodeHueSaturation')
            col.inputs['Value'].default_value=1.04
            links.new(tex.outputs[0],col.inputs['Color']);links.new(col.outputs[0],bs.inputs['Base Color'])
            links.new(col.outputs[0],bs.inputs['Emission Color']);bs.inputs['Emission Strength'].default_value=.016
            mask=nodes.new('ShaderNodeMath');mask.operation='GREATER_THAN';mask.inputs[1].default_value=.66
            links.new(tex.outputs['Alpha'],mask.inputs[0]);links.new(mask.outputs[0],bs.inputs['Alpha'])
        bpy.data.objects.remove(ob,do_unlink=True)
    for kind,x,y,z,a,h,k in spec['trees']:
        if x> -5.2 and abs(z)<3:continue
        ob=bpy.data.objects.new(kind,trees[kind])
        forest.objects.link(ob)
        ob.location=(x,-z,y)
        ob.rotation_euler.z=a;ob.scale=(h,h,k)
    # Preserve clear water and open paths. Cluster the grasses on the banks.
    tree=cKDTree(bank[:,:2])
    u=rng.uniform
    pick=rng.choice
    species={k:[p for n,p in plants.items() if n.startswith(k) and 'tiny' not in n] for k in ['grass','nettle','weed','dry']}
    for i in range(2030):
        x,y=(u(-8,-2.04),u(-4,4)) if i<1080 else (u(-13,-3.5),u(-7.5,7.5))
        if i>=1540:
            x,y=u(-4.2,-2.08),u(-1.02,.01) if i%2 else u(1.44,2.4)
        density=.53+.24*math.sin(x*4+y*1.6)+.29*math.cos(6*y-x*3)
        if i<1540 and rng.random()>density+.08:continue
        kind=pick(('grass','grass','nettle','nettle','weed','weed','dry'))
        if i>=1540:kind=pick(('grass','weed','nettle','grass','grass'))
        for _ in range(1 if kind=='dry' else rng.randint(2,6)):
            px,py=rng.gauss(x,.13),rng.gauss(y,.16)
            _,idx=tree.query((px,py),k=4)
            height=np.median(bank[idx,2])
            if height<.078 or px>-2.05:continue
            size=u(.29,.76) if kind=='dry' else u(.72,1.74)*(.95+.45*density)
            if i>=1540:size*=u(.44,.95)
            ob=bpy.data.objects.new('Creek '+kind,pick(species[kind]))
            forest.objects.link(ob)
            ob.location=(px,py,height-.018)
            ob.rotation_euler=(u(-.09,.09),u(-.09,.09),u(0,math.tau))
            ob.scale=(size,size,size*u(.72,1.17))
    add_shrubs(spec,forest)
    cam=bpy.data.objects.new('Creek',bpy.data.cameras.new('Creek'))
    forest.objects.link(cam)
    scene['woodland']='Shared with Traverse. May approach informed by DJI clip 0001. Procedural individual trunks and ground cover.'

if not args.reuse:add_wood()
scene.camera=cam=bpy.data.objects['Creek']
cam.location=(-.66,.08,1.32)
cam.rotation_euler=(Vector((-5.71,.86,.20))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.lens=16.9
scene.cycles.transparent_max_bounces=64
scene.view_settings.exposure=args.ev
scene.world.node_tree.nodes["Summer HDR"].image=bpy.data.images.load(str(work/"nature_reserve_forest_4k.hdr"))
if args.final:
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(output),compress=True)
dev=bpy.context.preferences.addons['cycles'].preferences
dev.compute_device_type='OPTIX'
for device in dev.get_devices_for_type('OPTIX'):device.use=device.type=='OPTIX'
scene.cycles.device='GPU'
scene.cycles.samples=args.samples
scene.cycles.denoiser='OPTIX'
scene.cycles.adaptive_threshold=.017 if args.final else .068
scene.render.resolution_x=args.width
scene.render.resolution_y=round(args.width*9/16)
scene.render.filepath=str(root/'site/real/Creek.png' if args.final else work/(args.name+'.png'))
bpy.ops.render.render(write_still=True)
