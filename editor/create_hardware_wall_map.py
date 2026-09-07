"""Procedural minimal saved wall map. Run only under calibration_budget.py.

SPEAR_WALL_GEOMETRY points to frozen reconstruction; SPEAR_WALL_EVIDENCE is
fresh local output. Tags use exact metric black/white cells, not imagegen art.
"""
import json
import os
from pathlib import Path

import unreal

geometry_path=Path(os.environ['SPEAR_WALL_GEOMETRY']).resolve()
evidence=Path(os.environ['SPEAR_WALL_EVIDENCE']).resolve()
layout=json.loads(geometry_path.read_text())
version=os.environ.get('SPEAR_WALL_VERSION','v1')
if version not in ('v1','v2','v3'):
    raise RuntimeError('Invalid map version')
map_path='/Game/SpearCalibration/Maps/HardwareWall_'+version
asset_root='/Game/SpearCalibration/HardwareWall_'+version
if evidence.exists() or unreal.EditorAssetLibrary.does_asset_exist(map_path):
    raise RuntimeError('Refusing to replace prior map/evidence')
if Path('/mnt/share/local/eph') not in evidence.parents:
    raise RuntimeError('Require local eph evidence')
if not unreal.EditorLevelLibrary.new_level(map_path):
    raise RuntimeError('Could not create calibration map')
world=unreal.EditorLevelLibrary.get_editor_world()
game_mode=unreal.load_class(None,'/Script/SpUnrealTypes.SpGameMode')
if game_mode is None:
    raise RuntimeError('SPEAR game mode missing')
world.get_world_settings().set_editor_property('default_game_mode',game_mode)
tools=unreal.AssetToolsHelpers.get_asset_tools()


def material(name,reflectance):
    mat=tools.create_asset(name,asset_root,unreal.Material,unreal.MaterialFactoryNew())
    if mat is None:
        raise RuntimeError('Material creation failed')
    for prop,value in [(unreal.MaterialProperty.MP_BASE_COLOR,reflectance),
                       (unreal.MaterialProperty.MP_ROUGHNESS,1.),
                       (unreal.MaterialProperty.MP_METALLIC,0.),
                       (unreal.MaterialProperty.MP_SPECULAR,0.)]:
        node=unreal.MaterialEditingLibrary.create_material_expression(mat,unreal.MaterialExpressionConstant)
        node.set_editor_property('r',value)
        unreal.MaterialEditingLibrary.connect_material_property(node,'',prop)
    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


cube=unreal.EditorAssetLibrary.load_asset('/Engine/BasicShapes/Cube')
neutral=material('M_Wall',.5)
black=material('M_TagBlack',.01)
white=material('M_TagWhite',.8)


def block(label,position,scale,mat):
    actor=unreal.EditorLevelLibrary.spawn_actor_from_class(unreal.StaticMeshActor,unreal.Vector(*position))
    actor.set_actor_label(label)
    comp=actor.static_mesh_component
    comp.set_mobility(unreal.ComponentMobility.MOVABLE)
    comp.set_static_mesh(cube)
    comp.set_material(0,mat)
    comp.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    actor.set_actor_scale3d(unreal.Vector(*scale))
    return actor


# Wall-local axes: tag x -> UE y, tag y -> UE z, tag normal -> UE -x.
# 20 m extents provide a generous initial boundary; runtime ROI coverage still
# must be verified for every accepted pose, never inferred from this size.
block('CalibrationWall',[1.,0.,0.],[.02,20.,20.],neutral)
reference=next(r for r in layout['sessions'] if r['split']=='train' and r['geometry']['accepted'])
tag_actors=[]
for tag,corners in zip(reference['tags'],reference['geometry']['tag_corners_wall_m']):
    # Cube cells avoid texture filtering/UV orientation ambiguity. The tag's
    # measured square includes its black border, not the surrounding paper.
    import math
    c0,c1,c2,c3=corners
    ux,uy=c1[0]-c0[0],c1[1]-c0[1]
    vx,vy=c3[0]-c0[0],c3[1]-c0[1]
    angle=math.degrees(math.atan2(uy,ux))
    side=layout['tag_side_m']
    cells=layout['tag_cells'][str(tag['tag_id'])]
    for row in range(8):
        for col in range(8):
            x=c0[0]+ux*(col+.5)/8+vx*(row+.5)/8
            y=c0[1]+uy*(col+.5)/8+vy*(row+.5)/8
            actor=block(f'Tag_{tag["tag_id"]}_{row}_{col}',[-.05,x*100,y*100],
                        [.001,side/8,side/8],white if cells[row][col] else black)
            actor.set_actor_rotation(unreal.Rotator(0,0,-angle),False)
            actor.tags=['CalibrationTag']
            tag_actors.append(actor.get_actor_label())
anchor=unreal.EditorLevelLibrary.spawn_actor_from_class(unreal.TargetPoint,unreal.Vector(0,0,0))
anchor.set_actor_label('WallFrame_TagX_UEY_TagY_UEZ_Normal_NegativeUEX')
if not unreal.EditorLevelLibrary.save_current_level():
    raise RuntimeError('Map save failed')
report=dict(status='map_created_requires_runtime_alignment',map=map_path,
    reference_session=reference['session'],tag_actor_count=len(tag_actors),
    geometry=str(geometry_path),materials=[m.get_path_name() for m in (neutral,black,white)],
    wall_size_m=[20,20],wall_reflectance=.5,roughness=1.,specular=0.,metallic=0.,
    has_sky=False,has_fog=False,hardware_calibration_accepted=False)
evidence.write_text(json.dumps(report,indent=2)+'\n')
unreal.log('SPEAR_WALL_MAP '+json.dumps(report))
