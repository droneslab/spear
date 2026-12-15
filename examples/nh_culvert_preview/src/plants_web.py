# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Pack one low-detail mesh per plant, preserving the natural scene transforms."""

from collections import defaultdict
from pathlib import Path
import json
import bpy
import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/'site'/'bank'
ASSETS = ROOT/'input'/'assets'/'plants'
WORLD = np.array([[1,0,0,0],[0,0,1,0],[0,-1,0,0],[0,0,0,1]],dtype='f')


def sky_texture():
    img = bpy.context.scene.world.node_tree.nodes['Summer HDR'].image
    w,h = img.size
    rgba = np.empty((h,w,4),dtype='f')
    img.pixels.foreach_get(rgba.ravel())
    rgb = np.maximum(rgba[::-1,:,:3],0)*2.35
    mapped = (rgb/(rgb+.52))**.45455
    Image.fromarray(np.uint8(mapped*255)).save(DEST/'meadow.jpg',quality=93)


def leaf_texture(name):
    path = ASSETS/name/'textures'
    texture = Image.open(path/f'{name}_diff_1k.jpg').convert('RGB')
    alpha = path/f'{name}_alpha_1k.png'
    if alpha.exists():
        texture.putalpha(Image.open(alpha).convert('L'))
    texture.save(DEST/(name+'.webp'),quality=86)


def pack_plants(h,project):
    DEST.mkdir(exist_ok=True)
    sky_texture()
    groups = defaultdict(list)
    meshes = {}
    for obj in bpy.context.scene.objects:
        if label := obj.get('asset'):
            groups[label].append(np.array(obj.matrix_world,dtype='f'))
            meshes[label] = obj.data
    # Use the matching LOD for every variant, retaining the authored pivots and UVs.
    names = {}
    for src in sorted(ASSETS.glob('*/*.blend')):
        name = src.parent.name
        leaf_texture(name)
        with bpy.data.libraries.load(str(src),link=False) as (lib,load):
            remap = {}
            for label in groups:
                if not label.startswith(name+'_'):
                    continue
                names[label] = name
                if label.endswith('_LOD0'):
                    for lod in (3,2,1):
                        key = label[:-1]+str(lod)
                        if key in lib.objects:
                            remap[key] = label
                            break
            load.objects = list(remap)
        for obj in load.objects:
            meshes[remap[obj.name]] = obj.data
    info = []
    triangles = 0
    with open(DEST/'patches.bin','wb') as output:
        for label,instances in groups.items():
            m = meshes[label]
            p = np.empty((len(m.vertices),3),'f')
            m.vertices.foreach_get('co',p.ravel())
            uv = np.empty((len(m.loops),2),'f')
            m.uv_layers.active.data.foreach_get('uv',uv.ravel())
            corners = np.empty(len(m.loops),'i')
            m.loops.foreach_get('vertex_index',corners)
            tris = np.empty((len(m.loop_triangles),3),'i')
            m.loop_triangles.foreach_get('loops',tris.ravel())
            verts,idx = np.unique(np.column_stack([p[corners],uv]),axis=0,return_inverse=True)
            matrices = np.stack(instances)
            for transform in matrices:
                world = p @ transform[:3,:3].T + transform[:3,3]
                np.maximum.at(h,tuple(project(world)),world[:,2])
            info.append(dict(asset=names[label],count=len(matrices),vertices=len(verts),faces=len(tris)))
            verts.astype('<f4').tofile(output)
            idx[tris].astype('<u4').tofile(output)
            (WORLD @ matrices).transpose(0,2,1).astype('<f4').tofile(output)
            triangles += len(tris)*len(matrices)
    print('Instanced foliage',len(groups),len(bpy.context.scene.objects),triangles)
    (DEST/'patches.json').write_text(json.dumps(info))
