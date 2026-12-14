# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Original modular assets in metres, origin at base centre."""
from pathlib import Path
import json

TEXTURES=dict(wood='wood_planks_grey', metal='metal_plate', plaster='painted_plaster_wall',
              oak='wood_floor', ceiling='ceiling_interior', fabric='rough_linen')
ASSETS=Path(__file__).resolve().parents[1]/'route_studio/web/kit'


def catalog():
    items={}
    def part(mat,x,y,z,w,d,h):
        parts.append([mat,[x,y,z],[w,d,h]])
    for name in ('rack','desk','chair','workbench','crate','pallet','cabinet','sofa','bed','table','shelf','locker','bench','counter','pipe','shutter','lamp','column','duct','monitor','barrel'):
        parts=[]
        if name in ('rack','shelf'):
            w,d,h=(3,1.2,4.4) if name=='rack' else (1.65,.5,2)
            for i in (-1,1):
                for j in (-1,1):
                    part('metal',i*(w/2-.04),j*(d/2-.04),h/2,.08,.08,h)
            for k in range(4):
                z=.18+k*h/4
                part('wood',0,0,z,w,d,.08)
                part('rust',0,-d/2,z,w,.06,.12)
                for i in range(1+k%3):
                    part('oak',w*(i-1)*.29,0,z+h*.08+.04,w*.25,d*.83,h*.16)
                    part('plaster',w*(i-1)*.29,-d*.42,z+h*.08,.18,.015,.09)
        elif name in ('desk','workbench','chair','table','bench'):
            w,d,h={'desk':(1.6,.8,.75),'workbench':(2.3,1,.92),'chair':(.52,.5,.46),
                   'table':(2,1.2,.76),'bench':(1.8,.5,.45)}[name]
            part('fabric' if name=='chair' else 'oak',0,0,h-.04,w,d,.08)
            for i in [-1,1]:
                for j in [-1,1]:
                    part('metal',i*(w/2-.06),j*(d/2-.06),(h-.08)/2,.065,.065,h-.08)
            if name=='chair':part('fabric',0,-.22,.7,w,.07,.5)
            if name=='desk':
                part('metal',0,.15,h+.15,.065,.06,.3)
                part('metal',0,.15,h+.36,.62,.045,.38)
                part('blue',0,.12,h+.36,.58,.02,.34)
                part('metal',0,-.18,h+.018,.48,.17,.036)
            if name=='workbench':
                part('metal',0,.46,1.4,w,.07,.96)
                for i in range(6):part('rust',i*.27-.74,.4,1.46,.055,.05,.23+.08*(i%3))
        elif name in ('locker','cabinet','counter'):
            h=2 if name=='locker' else 1
            part('metal',0,0,h/2,1.45,.65,h)
            for x in [-.36,.36]:
                part('oak' if name=='counter' else 'plaster',x,-.335,h/2,.69,.03,h-.08)
                part('metal',x*.45,-.38,h*.55,.04,.06,.21)
                if name=='locker':
                    for j in range(4):part('metal',x,-.355,1.7+j*.04,.38,.015,.018)
            if name=='counter':part('wood',0,0,h,1.52,.75,.085)
        elif name in ('bed','sofa'):
            part('wood',0,0,.18,2,.92,.36)
            part('fabric',0,0,.47,2,.94,.22)
            if name=='sofa':part('fabric',0,.39,.74,2,.19,.65)
            for i in [-1,1]:part('fabric',i*.86,0,.68,.26,.9,.2)
        elif name=='pallet':
            for i in [-1,0,1]:part('wood',0,i*.38,.06,1.2,.12,.12)
            for i in range(7):part('oak',i*.17-.51,0,.15,.135,1,.06)
        elif name=='crate':
            part('wood',0,0,.5,1,1,1)
            for i in [-1,1]:
                for z in [.1,.9]:part('oak',0,.52*i,z,1.1,.06,.12)
        elif name=='shutter':
            for i in range(16):part('metal',0,0,.12+i*.24,3.6,.14,.225)
            for i in [-1,1]:part('rust',i*1.86,0,2,.12,.22,4)
        elif name=='lamp':
            part('metal',0,0,.11,1.6,.46,.1)
            part('glass',0,0,.035,1.5,.4,.07)
        elif name=='monitor':
            part('metal',0,0,.7,.08,.08,1.4)
            part('blue',0,0,1.45,.85,.06,.5)
        elif name=='barrel':
            for z,r,h in [(.5,.65,1),(.2,.69,.06),(.8,.69,.06)]:
                part('rust' if h==1 else 'metal',0,0,z,r,r,h)
                parts[-1].append('Cylinder')
        elif name=='pipe':
            part('rust',0,0,1.4,.2,.2,2.8)
            parts[-1].append('Cylinder')
        elif name=='duct':part('metal',0,0,.2,2,.5,.4)
        else:part('plaster',0,0,1.5,.4,.4,3)
        items[name]=parts
    return items


KIT=catalog()


def bake():
    """Offline only. Use the local Infinigen Python environment for trimesh."""
    import numpy as np
    from PIL import Image
    import trimesh
    ASSETS.mkdir(exist_ok=True)
    images={}
    for mat,source in TEXTURES.items():
        image=Image.open(Path('/mnt/share/local/eph/materials/polyhaven')/source/(source+'_diff_1k.jpg')).convert('RGB')
        image.resize((512,512)).save(ASSETS/(mat+'.jpg'),quality=88)
        images[mat]=image.resize((128,128))
    for name,parts in KIT.items():
        scene=trimesh.Scene()
        for i,(mat,at,size,*shape) in enumerate(parts):
            mesh=trimesh.creation.cylinder(size[0]/2,size[2],sections=24) if shape else trimesh.creation.box(size)
            mesh.unmerge_vertices()
            uv=np.array([[0,0],[1,0],[1,1],[1,1],[0,1],[0,0]]*(len(mesh.vertices)//6))
            tex=images.get(mat,Image.new('RGB',(4,4),dict(rust='#983c18',blue='#193b59',glass='#cfe5ed').get(mat,'grey')))
            mesh.visual=trimesh.visual.TextureVisuals(uv=uv,image=tex)
            mesh.apply_translation(at)
            mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
            scene.add_geometry(mesh,node_name=f'{mat}_{i}')
        scene.export(str(ASSETS/(name+'.glb')))
    (ASSETS/'catalog.json').write_text(json.dumps(dict(parts=KIT,textures=TEXTURES,units='m',license='Original assemblies, Poly Haven CC0 textures'),indent=1))


if __name__=='__main__':
    bake()
