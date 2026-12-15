# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
root=Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(root/'input/culvert.blend'),load_ui=False,use_scripts=False)
print('Blender',bpy.app.version,'units',bpy.context.scene.unit_settings.system,bpy.context.scene.unit_settings.scale_length)
for ob in bpy.context.scene.objects:
    print(ob.name,ob.type,ob.hide_render,ob.hide_get(),[m.name for m in ob.modifiers])
    print(np.array(ob.matrix_world))
    if ob.type!='MESH': continue
    mesh=ob.data
    print('V,F',len(mesh.vertices),len(mesh.polygons),[m.name if m else None for m in mesh.materials],[(a.name,a.domain,a.data_type) for a in mesh.attributes])
    def load(col,attr,dtype,dim):
        a=np.empty((len(col),dim),dtype)
        col.foreach_get(attr,a.ravel())
        return a
    mat=np.array(ob.matrix_world)
    v=(load(mesh.vertices,'co',np.float32,3)@mat[:3,:3].T+mat[:3,3]).astype('f')
    print('bounds',np.min(v,0),np.max(v,0))
    if len(v)<10: print(v)
    d={'v':v}
    if mesh.color_attributes:
        attr=mesh.color_attributes[0]
        d['c']=load(attr.data,'color_srgb',np.float32,4)
        print('colors',d['c'][:4])
    if mesh.uv_layers:
        d['uv']=load(mesh.uv_layers.active.data,'uv',np.float32,2)
    if len(mesh.polygons):
        d['f']=load(mesh.loop_triangles,'vertices',np.int32,3)
        if 'uv' in d:d['l']=load(mesh.loop_triangles,'loops',np.int32,3)
    np.savez(root/'work'/ob.name,**d)
for im in bpy.data.images: print(im.name,im.filepath,im.packed_file and im.packed_file.size)
