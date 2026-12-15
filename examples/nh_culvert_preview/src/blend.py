# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Editable metric review copy. Material approximations, no collision or engine tags."""
from pathlib import Path
import json
import numpy as np
import bpy
from PIL import Image
from mathutils import Vector

root=Path(__file__).resolve().parents[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.unit_settings.system='METRIC'
scene.unit_settings.scale_length=1
scene['description']='Culvert 110, Medina | field-guided design review, separate from original'
scene['source_sha256']=(root/'input/SHA256SUMS').read_text().split()[0]
scene['assumptions']='Bore 66 m x 1.20 m. Level. Far opening, grade, centre and far lining are inferred.'
scene['local_frame']='X along pipe. Y left looking into the entrance. Z up. Origin at near invert.'
groups={}
def layer(name):
    if name not in groups:
        item=bpy.data.collections.new(name)
        scene.collection.children.link(item)
        groups[name]=item
    return groups[name]
mats={}
def material(k):
    if k in mats:return mats[k]
    m=bpy.data.materials.new({1:'Bank survey',2:'Portal survey',3:'Barrel',4:'Earth',5:'Canal',6:'Trickle',7:'Riprap',8:'End plates',11:'Ground cover',12:'Foliage'}[k])
    m.use_nodes=True
    nodes=m.node_tree.nodes
    shader=nodes.get('Principled BSDF')
    shader.inputs['Roughness'].default_value=.22 if k in (5,6) else .54 if k in (3,8) else .87
    shader.inputs['Metallic'].default_value=.38 if k in (8,2) else .08
    attr=nodes.new('ShaderNodeVertexColor')
    attr.layer_name='Survey_color'
    attr.location=(-400,60)
    m.node_tree.links.new(attr.outputs['Color'],shader.inputs['Base Color'])
    mats[k]=m
    return m

tex=[np.asarray(Image.open(root/'site'/p),dtype='f')/255 for p in ('zinc.jpg','liner.jpg')]
for meta in json.loads((root/'work/mesh/export.json').read_text()):
    k=meta['kind'];base=str(root/meta['file'])
    v=np.fromfile(base+'.xyz','f').reshape(-1,3)
    f=np.fromfile(base+'.faces','i').reshape(-1,3)
    c=np.fromfile(base+'.color','u1' if meta['byte'] else 'f').reshape(-1,3).astype('f')
    if meta['byte']:c/=255
    x,y,z=v.T
    s=np.minimum(x,66.-x)
    if k==2:
        keep=(x>=0)|((abs(z)<.66-.23*x)&(y<1.212+.245*x-.099*x*x)&(y>.088))
        f=f[keep[f].all(1)]
    if k==4:
        # Cull the vertical lip of sampled heightfields over each opening.
        q=v[f].mean(1)
        d=np.minimum(q[:,0],66-q[:,0])
        rim=(d>-.48)&(d<1)&(np.hypot(q[:,1]-.60,q[:,2])<.70)
        apron=(d>-2.15)&(d<.01)&(q[:,1]<1.22)&(abs(q[:,2])<.619-d*.219)
        f=f[~(rim|apron)]
        c[:]=[.37,.42,.215]
        c[abs(x-17)<1.6]=[.5,.48,.46]
        c[(abs(z)<1.15)&(s<-.2)]=[.27,.21,.16]
    if k==3:
        a=np.arctan2(z,.60-y)
        row=((a/(np.pi*2)+.5)*1024).astype(int)%1024
        col=(x/6.144*2048).astype(int)%2048
        m=np.where((x<14.5)[:,None],tex[0][row,col],tex[1][row,col])
        c=np.where((x<14.5)[:,None],[.388,.398,.41],[.56,.422,.25])*(1+(m[:,0:1]-.5)*1.19)
        c+=m[:,2:3]**2*.35
        c[y<.052]*=.54
        f=f[:,::-1].copy()
        # Check normal direction toward the pipe axis.
        p,q,r=v[f].transpose(1,0,2)
        if np.median(np.sum(np.cross(q-p,r-p)[:,1:]*(p[:,1:]-[.60,0]),axis=-1))>0:f=f[:,::-1].copy()
    if k==5:c[:]=[.25,.405,.422]
    if k==6:c[:]=[.165,.129,.109]
    if k==8:
        c[:]=[.48,.487,.45]
        c[y<.12]=[.304,.217,.13]
    assert np.isfinite(v).all() and f.max()<len(v)
    name=meta['name']
    mesh=bpy.data.meshes.new(name)
    mesh.vertices.add(len(v))
    mesh.vertices.foreach_set('co',np.column_stack([x,-z,y]).astype('f').ravel())
    mesh.loops.add(f.size);mesh.loops.foreach_set('vertex_index',f.ravel())
    mesh.polygons.add(len(f));mesh.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
    if k in (2,3,4,5,6,8):mesh.polygons.foreach_set('use_smooth',np.ones(len(f),dtype=bool))
    mesh.update(calc_edges=True)
    att=mesh.color_attributes.new(name='Survey_color',type='BYTE_COLOR',domain='POINT')
    att.data.foreach_set('color_srgb',np.column_stack((np.clip(c,0,1),np.ones(len(c)))).astype('f').ravel())
    mesh.materials.append(material(k))
    o=bpy.data.objects.new(name,mesh)
    layer(meta['group']).objects.link(o)
    o['evidence']='source adjusted' if k in [1,2] else 'field-guided / inferred'
    print(name,len(mesh.polygons),flush=True)
def camera(name,pos,target,lens):
    cam=bpy.data.cameras.new(name);cam.lens=lens;cam.clip_start=.01;cam.clip_end=400
    o=bpy.data.objects.new(name,cam);layer('06  Review cameras').objects.link(o)
    o.location=pos;o.rotation_euler=(Vector(target)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
    return o
scene.camera=camera('Site',(20,-74,92),(33,0,4),44)
camera('Entrance',(-4.65,-.42,1.01),(0,0,.6),23)
camera('Metal',(4,0,.62),(12,0,.6),21)
camera('Transition',(13.6,0,.62),(16,0,.6),21)
camera('Far end (inferred)',(64,0,.62),(70,0,.6),21)
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.shading.type='SOLID';space.shading.color_type='VERTEX';space.shading.light='FLAT'
            space.overlay.show_overlays=False
            space.region_3d.view_location=(33,0,4)
            space.region_3d.view_rotation=scene.camera.rotation_euler.to_quaternion()
            space.region_3d.view_distance=112
            space.clip_end=450;space.clip_start=.01
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(root/'model/Culvert110_review.blend'),compress=True)
