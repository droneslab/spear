# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Unreal Editor Python entry point. Only writes beneath a new revision."""
import json
import os
from pathlib import Path
import traceback

import unreal as ue

root=Path(os.environ['SPEAR_WORLD_DIR'])
data=json.loads((root/'geometry.json').read_text())
destination=data['map_path']
directory=destination.rsplit('/Maps/',1)[0]+'/Materials'
tools=ue.AssetToolsHelpers.get_asset_tools()
lib=ue.EditorAssetLibrary
edit=ue.MaterialEditingLibrary
level=ue.get_editor_subsystem(ue.LevelEditorSubsystem)
actors=ue.get_editor_subsystem(ue.EditorActorSubsystem)


def texture(name):
    task=ue.AssetImportTask()
    for key,value in dict(filename=str(root/(name+'.png')),destination_path=directory,automated=True,save=True,replace_existing=False).items():
        task.set_editor_property(key,value)
    tools.import_asset_tasks([task])
    asset=lib.load_asset(directory+'/'+name)
    if name!='TileColor':
        asset.set_editor_property('srgb',False)
        asset.set_editor_property('compression_settings',ue.TextureCompressionSettings.TC_NORMALMAP if name=='TileNormal' else ue.TextureCompressionSettings.TC_MASKS)
        lib.save_loaded_asset(asset,False)
    return asset


def node(mat,kind):
    return edit.create_material_expression(mat,kind)


def surface(name,color,rough,metal=0,uv=None):
    mat=tools.create_asset(name,directory,ue.Material,ue.MaterialFactoryNew())
    if mat is None:
        raise RuntimeError('Material already exists or failed: '+name)
    prop=ue.MaterialProperty
    if uv:
        coord=node(mat,ue.MaterialExpressionTextureCoordinate)
        coord.set_editor_property('UTiling',uv[0])
        coord.set_editor_property('VTiling',uv[1])
        for key,out,sampler,channel in [('TileColor',prop.MP_BASE_COLOR,'COLOR',''),('TileNormal',prop.MP_NORMAL,'NORMAL',''),('TileRough',prop.MP_ROUGHNESS,'MASKS','')]:
            sample=node(mat,ue.MaterialExpressionTextureSample)
            sample.set_editor_property('texture',textures[key])
            sample.set_editor_property('sampler_type',getattr(ue.MaterialSamplerType,'SAMPLERTYPE_'+sampler))
            if not edit.connect_material_expressions(coord,'',sample,'') or not edit.connect_material_property(sample,channel,out):
                raise RuntimeError('Tile material wiring failed')
    else:
        rgb=node(mat,ue.MaterialExpressionConstant3Vector)
        rgb.set_editor_property('constant',ue.LinearColor(*color,1.))
        edit.connect_material_property(rgb,'',prop.MP_BASE_COLOR)
        for field,value in [(prop.MP_ROUGHNESS,rough),(prop.MP_METALLIC,metal)]:
            scalar=node(mat,ue.MaterialExpressionConstant)
            scalar.set_editor_property('r',float(value))
            edit.connect_material_property(scalar,'',field)
    edit.recompile_material(mat)
    lib.save_loaded_asset(mat,False)
    return mat


def spawn(cls,label,at,angles=(0,0,0)):
    actor=actors.spawn_actor_from_class(actor_class=cls,location=ue.Vector(*[v*100 for v in at]),
                                       rotation=ue.Rotator(pitch=angles[0],yaw=angles[1],roll=angles[2]))
    actor.set_actor_label(label)
    return actor


def build():
    global textures
    if not destination.startswith('/Game/SPEAR/Scenes/Generated/ws_pool_') or lib.does_asset_exist(destination):
        raise RuntimeError('Expected an unused generated package')
    lib.make_directory(destination.rsplit('/',1)[0])
    lib.make_directory(directory)
    if not level.new_level(asset_path=destination):
        raise RuntimeError('Level creation failed')
    world=ue.get_editor_subsystem(ue.UnrealEditorSubsystem).get_editor_world()
    world.get_world_settings().set_editor_property('default_game_mode',ue.load_class(None,'/Script/SpUnrealTypes.SpGameMode'))
    textures={k:texture(k) for k in ['TileColor','TileNormal','TileRough']}
    mats={k:lib.load_asset(path) for k,path in data['library'].items()}
    for key,color,r,m in [('blue',[.017,.07,.11],.48,.24),('steel',[.2,.23,.22],.4,.85),
                           ('rust',[.16,.051,.021],.83,.24),('glass',[.32,.42,.43],.28,0),
                           ('wet',[.075,.115,.11],.13,0),('stain',[.12,.13,.11],.93,0)]:
        mats[key]=surface('M_'+key,color,r,m)
    meshes={k:lib.load_asset('/Engine/BasicShapes/'+k) for k in ['Cube','Cylinder']}
    placed=[]
    for obj in data['objects']:
        actor=spawn(ue.StaticMeshActor,obj['id'],obj['at'],obj['rotation'])
        comp=actor.static_mesh_component
        comp.set_mobility(ue.ComponentMobility.STATIC)
        comp.set_static_mesh(meshes[obj['shape']])
        key=obj['material']
        if key=='tiles':
            sx,sy,sz=obj['size']
            uv=(sx/2,sy/2) if sz<=min(sx,sy) else (max(sx,sy)/2,sz/2)
            key='Tile_'+str(round(uv[0]*1000))+'_'+str(round(uv[1]*1000))
            if key not in mats:
                mats[key]=surface('M_'+key,None,0,uv=uv)
        if not mats[key]:
            raise RuntimeError('Missing material '+key)
        comp.set_material(0,mats[key])
        comp.set_collision_profile_name('BlockAll' if obj['solid'] else 'NoCollision')
        actor.set_actor_scale3d(ue.Vector(*obj['size']))
        placed.append(actor.get_actor_label())
    for i,item in enumerate(data['lights']):
        lamp=spawn(ue.PointLight,'Ambient_'+str(i),item['at'])
        light=lamp.light_component
        light.set_mobility(ue.ComponentMobility.MOVABLE)
        for k,v in dict(intensity_units=ue.LightUnits.CANDELAS,intensity=item['candela'],attenuation_radius=1500.,
                        use_temperature=True,temperature=float(item['kelvin']),cast_shadows=True).items():
            light.set_editor_property(k,v)
    spawn(ue.PlayerStart,'PoolStart',data['spawn'],(0,90,0))
    if not level.save_current_level():
        raise RuntimeError('Level could not be saved')
    (root/'built.json').write_text(json.dumps(dict(map=world.get_path_name(),actors=placed,lights=len(data['lights']))))


try:
    build()
except Exception:
    (root/'build-error.txt').write_text(traceback.format_exc())
    raise
