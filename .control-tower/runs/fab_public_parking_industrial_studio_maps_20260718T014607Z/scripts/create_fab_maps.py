import argparse
import json
import math
import posixpath
import traceback

import unreal


TARGETS = [
    {
        "name": "Public_Parking_3D_Model",
        "asset_path": "/Game/Fab/Public_Parking_3D_Model/parking_new",
        "map_path": "/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model",
        "local_umap": "cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model.umap",
        "interior": False,
    },
    {
        "name": "Modern_Industrial_Studio_Interior_3D_Model",
        "asset_path": "/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/detailing_studio_final",
        "map_path": "/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model",
        "local_umap": "cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model.umap",
        "interior": True,
    },
]


parser = argparse.ArgumentParser()
parser.add_argument("--report", required=True)
args = parser.parse_args()


def vector_dict(value):
    return {
        "x": round(float(value.x), 3),
        "y": round(float(value.y), 3),
        "z": round(float(value.z), 3),
    }


def rotator_dict(value):
    return {
        "roll": round(float(value.roll), 3),
        "pitch": round(float(value.pitch), 3),
        "yaw": round(float(value.yaw), 3),
    }


def transform_dict(actor):
    return {
        "location": vector_dict(actor.get_actor_location()),
        "rotation": rotator_dict(actor.get_actor_rotation()),
        "scale": vector_dict(actor.get_actor_scale3d()),
    }


def try_set_editor_property(obj, name, value):
    try:
        obj.set_editor_property(name, value)
        return True
    except Exception:
        return False


def class_name(obj):
    try:
        return obj.get_class().get_name()
    except Exception:
        return type(obj).__name__


def get_component(actor, component_class):
    try:
        return actor.get_component_by_class(component_class)
    except Exception:
        return None


def spawn_primary_actor(asset, asset_class_name):
    if isinstance(asset, unreal.StaticMesh):
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            actor_class=unreal.StaticMeshActor,
            location=unreal.Vector(0.0, 0.0, 0.0),
            rotation=unreal.Rotator(0.0, 0.0, 0.0),
        )
        actor.set_actor_label("Fab_Primary_StaticMesh_" + asset.get_name())
        component = get_component(actor, unreal.StaticMeshComponent)
        if component is None:
            raise RuntimeError("Spawned StaticMeshActor had no StaticMeshComponent")
        component.set_static_mesh(asset)
        return actor, component, "StaticMeshActor"

    skeletal_mesh_class = getattr(unreal, "SkeletalMesh", None)
    skeletal_mesh_actor_class = getattr(unreal, "SkeletalMeshActor", None)
    skeletal_mesh_component_class = getattr(unreal, "SkeletalMeshComponent", None)
    if (
        skeletal_mesh_class is not None
        and skeletal_mesh_actor_class is not None
        and skeletal_mesh_component_class is not None
        and isinstance(asset, skeletal_mesh_class)
    ):
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            actor_class=skeletal_mesh_actor_class,
            location=unreal.Vector(0.0, 0.0, 0.0),
            rotation=unreal.Rotator(0.0, 0.0, 0.0),
        )
        actor.set_actor_label("Fab_Primary_SkeletalMesh_" + asset.get_name())
        component = get_component(actor, skeletal_mesh_component_class)
        if component is None:
            raise RuntimeError("Spawned SkeletalMeshActor had no SkeletalMeshComponent")
        if hasattr(component, "set_skeletal_mesh"):
            component.set_skeletal_mesh(asset)
        else:
            component.set_editor_property("skeletal_mesh", asset)
        return actor, component, "SkeletalMeshActor"

    raise RuntimeError(f"Asset {asset.get_path_name()} is not a supported placeable mesh class: {asset_class_name}")


def actor_bounds(actor):
    origin, extent = actor.get_actor_bounds(only_colliding_components=False)
    min_value = unreal.Vector(origin.x - extent.x, origin.y - extent.y, origin.z - extent.z)
    max_value = unreal.Vector(origin.x + extent.x, origin.y + extent.y, origin.z + extent.z)
    dimensions = max_value - min_value
    return origin, extent, min_value, max_value, dimensions


def ground_actor(actor):
    _origin, _extent, min_value, _max_value, _dimensions = actor_bounds(actor)
    actor.set_actor_location(
        unreal.Vector(
            actor.get_actor_location().x,
            actor.get_actor_location().y,
            actor.get_actor_location().z - min_value.z,
        ),
        False,
        False,
    )


def yaw_toward(source, target):
    return math.degrees(math.atan2(target.y - source.y, target.x - source.x))


def spawn_player_start(center, min_value, max_value, dimensions):
    horizontal = max(float(dimensions.x), float(dimensions.y), 1.0)
    distance = max(500.0, min(2500.0, horizontal * 0.65))
    location = unreal.Vector(
        center.x - distance,
        center.y,
        max(min_value.z + 160.0, center.z + min(max(float(dimensions.z) * 0.18, 120.0), 600.0)),
    )
    rotation = unreal.Rotator(0.0, 0.0, yaw_toward(location, center))
    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        actor_class=unreal.PlayerStart,
        location=location,
        rotation=rotation,
    )
    actor.set_actor_label("Setup_PlayerStart")
    return actor


def set_light_component_common(actor, intensity=None):
    component = getattr(actor, "light_component", None)
    if component is None:
        for candidate_class in [
            getattr(unreal, "DirectionalLightComponent", None),
            getattr(unreal, "SkyLightComponent", None),
            getattr(unreal, "PointLightComponent", None),
            getattr(unreal, "RectLightComponent", None),
            getattr(unreal, "LightComponent", None),
        ]:
            if candidate_class is None:
                continue
            component = get_component(actor, candidate_class)
            if component is not None:
                break
    if component is not None:
        try_set_editor_property(component, "mobility", unreal.ComponentMobility.MOVABLE)
        if intensity is not None:
            try_set_editor_property(component, "intensity", intensity)
    return component


def spawn_lighting(center, min_value, max_value, dimensions, interior):
    top_z = max_value.z
    horizontal = max(float(dimensions.x), float(dimensions.y), 1.0)

    directional_light = unreal.EditorLevelLibrary.spawn_actor_from_class(
        actor_class=unreal.DirectionalLight,
        location=unreal.Vector(center.x - horizontal * 0.25, center.y - horizontal * 0.25, top_z + 1000.0),
        rotation=unreal.Rotator(0.0, -50.0, 45.0),
    )
    directional_light.set_actor_label("Setup_DirectionalLight")
    set_light_component_common(directional_light, 4.0 if not interior else 1.0)

    sky_light = unreal.EditorLevelLibrary.spawn_actor_from_class(
        actor_class=unreal.SkyLight,
        location=unreal.Vector(center.x, center.y, top_z + 500.0),
        rotation=unreal.Rotator(0.0, 0.0, 0.0),
    )
    sky_light.set_actor_label("Setup_SkyLight")
    set_light_component_common(sky_light, 1.0 if not interior else 0.5)

    lights = [directional_light, sky_light]

    point_light = unreal.EditorLevelLibrary.spawn_actor_from_class(
        actor_class=unreal.PointLight,
        location=unreal.Vector(center.x, center.y, max(min_value.z + 240.0, center.z + min(dimensions.z * 0.35, 500.0))),
        rotation=unreal.Rotator(0.0, 0.0, 0.0),
    )
    point_light.set_actor_label("Setup_Fill_PointLight")
    point_component = set_light_component_common(point_light, 5000.0 if interior else 2500.0)
    if point_component is not None:
        try_set_editor_property(point_component, "attenuation_radius", max(1200.0, min(horizontal * 0.75, 4000.0)))
    lights.append(point_light)

    return lights


def collision_summary(asset, component):
    result = {
        "component_collision_enabled": None,
        "simple_collision_count": None,
        "physics_asset": None,
        "risk": "not_assessed",
    }
    try:
        result["component_collision_enabled"] = str(component.get_collision_enabled())
    except Exception:
        pass

    try:
        static_mesh_library = getattr(unreal, "EditorStaticMeshLibrary", None)
        if isinstance(asset, unreal.StaticMesh) and static_mesh_library is not None:
            result["simple_collision_count"] = static_mesh_library.get_simple_collision_count(asset)
    except Exception:
        pass

    try:
        if hasattr(asset, "get_editor_property"):
            physics_asset = asset.get_editor_property("physics_asset")
            if physics_asset is not None:
                result["physics_asset"] = physics_asset.get_path_name()
    except Exception:
        pass

    if result["simple_collision_count"] == 0:
        result["risk"] = "static_mesh_has_no_simple_collision"
    elif result["component_collision_enabled"] in [None, "NoCollision", "CollisionEnabled.NO_COLLISION"]:
        result["risk"] = "component_collision_may_be_disabled"
    elif result["physics_asset"] is None and not isinstance(asset, unreal.StaticMesh):
        result["risk"] = "skeletal_mesh_physics_asset_not_detected"
    else:
        result["risk"] = "none_observed"
    return result


def light_summary(actor):
    return {
        "label": actor.get_actor_label(),
        "class": class_name(actor),
        "transform": transform_dict(actor),
    }


def find_primary_actor(asset):
    skeletal_mesh_component_class = getattr(unreal, "SkeletalMeshComponent", None)
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        label = actor.get_actor_label()
        if label.startswith("Fab_Primary_") and asset.get_name() in label:
            return actor
        static_component = get_component(actor, unreal.StaticMeshComponent)
        if static_component is not None:
            try:
                if static_component.get_static_mesh() == asset:
                    return actor
            except Exception:
                pass
        if skeletal_mesh_component_class is not None:
            skeletal_component = get_component(actor, skeletal_mesh_component_class)
            if skeletal_component is not None:
                try:
                    if skeletal_component.get_editor_property("skeletal_mesh") == asset:
                        return actor
                except Exception:
                    pass
    return None


def get_player_start_actors():
    result = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if class_name(actor) == "PlayerStart" or actor.get_actor_label() == "Setup_PlayerStart":
            result.append(actor)
    return result


def actor_count_by_class(actors):
    counts = {}
    for actor in actors:
        name = class_name(actor)
        counts[name] = counts.get(name, 0) + 1
    return counts


def count_light_actors(actors):
    count = 0
    labels = []
    for actor in actors:
        if get_component(actor, unreal.LightComponent) is not None or "Light" in class_name(actor):
            count += 1
            labels.append(actor.get_actor_label())
    return count, labels


def list_assets_for_bundle(directory_path):
    assets = []
    if not unreal.EditorAssetLibrary.does_directory_exist(directory_path):
        return assets
    for asset_path in unreal.EditorAssetLibrary.list_assets(directory_path, recursive=False, include_folder=False):
        asset = unreal.EditorAssetLibrary.load_asset(asset_path)
        assets.append({"path": asset_path, "class": class_name(asset) if asset is not None else None})
    return sorted(assets, key=lambda item: item["path"])


def validate_loaded_map(target, asset, preexisting_map, saved, created_details=None):
    actors = list(unreal.EditorLevelLibrary.get_all_level_actors())
    light_count, light_labels = count_light_actors(actors)
    primary_actor = find_primary_actor(asset)
    player_starts = get_player_start_actors()
    light_actors = [actor for actor in actors if actor.get_actor_label() in light_labels]
    primary_bounds = None
    primary_transform = None
    placed_actor_class = None
    collision = None
    scale_risk = "primary_actor_not_found"

    if primary_actor is not None:
        origin, extent, min_value, max_value, dimensions = actor_bounds(primary_actor)
        primary_bounds = {
            "origin": vector_dict(origin),
            "extent": vector_dict(extent),
            "min": vector_dict(min_value),
            "max": vector_dict(max_value),
            "dimensions": vector_dict(dimensions),
        }
        primary_transform = transform_dict(primary_actor)
        placed_actor_class = class_name(primary_actor)
        component = get_component(primary_actor, unreal.StaticMeshComponent)
        skeletal_mesh_component_class = getattr(unreal, "SkeletalMeshComponent", None)
        if component is None and skeletal_mesh_component_class is not None:
            component = get_component(primary_actor, skeletal_mesh_component_class)
        if component is not None:
            collision = collision_summary(asset, component)
        scale_risk = "none_observed"
        max_dimension = max(float(dimensions.x), float(dimensions.y), float(dimensions.z))
        if max_dimension < 100.0:
            scale_risk = "asset_bounds_under_1m_in_unreal_centimeters"
        elif max_dimension > 100000.0:
            scale_risk = "asset_bounds_over_1km_in_unreal_centimeters"

    result = {
        "name": target["name"],
        "asset_path": target["asset_path"],
        "asset_class": class_name(asset),
        "placed_actor_class": placed_actor_class,
        "map_path": target["map_path"],
        "local_umap": target["local_umap"],
        "preexisting_map_preserved": bool(preexisting_map),
        "saved": bool(saved),
        "validated_loaded": True,
        "primary_actor_label": primary_actor.get_actor_label() if primary_actor is not None else None,
        "primary_actor_transform": primary_transform,
        "primary_bounds": primary_bounds,
        "player_start_transform": transform_dict(player_starts[0]) if player_starts else None,
        "player_start_count": len(player_starts),
        "actor_count": len(actors),
        "actor_count_by_class": actor_count_by_class(actors),
        "light_count": light_count,
        "light_labels": light_labels,
        "spawned_lights": [light_summary(light) for light in light_actors],
        "collision": collision,
        "scale_risk": scale_risk,
        "bundle_assets": list_assets_for_bundle(posixpath.dirname(target["asset_path"])),
    }
    if created_details is not None:
        result.update(created_details)
    return result


def create_or_validate_map(target):
    map_path = target["map_path"]
    map_dir = posixpath.dirname(map_path)
    asset_path = target["asset_path"]
    bundle_dir = posixpath.dirname(asset_path)

    unreal.EditorAssetLibrary.make_directory(map_dir)

    asset = unreal.EditorAssetLibrary.load_asset(asset_path)
    if asset is None:
        raise RuntimeError(f"Candidate primary asset could not be loaded: {asset_path}")

    preexisting_map = unreal.EditorAssetLibrary.does_asset_exist(map_path)
    if preexisting_map:
        loaded = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(asset_path=map_path)
        if not loaded:
            raise RuntimeError(f"Existing map could not be loaded and was not overwritten: {map_path}")
        return validate_loaded_map(target=target, asset=asset, preexisting_map=True, saved=False)

    level_editor_subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    created = level_editor_subsystem.new_level(asset_path=map_path)
    if not created:
        raise RuntimeError(f"Could not create level: {map_path}")

    primary_actor, primary_component, placed_actor_class = spawn_primary_actor(asset, class_name(asset))
    ground_actor(primary_actor)
    origin, extent, min_value, max_value, dimensions = actor_bounds(primary_actor)
    player_start = spawn_player_start(origin, min_value, max_value, dimensions)
    lights = spawn_lighting(origin, min_value, max_value, dimensions, target["interior"])
    created_details = {
        "placed_actor_class": placed_actor_class,
        "collision": collision_summary(asset, primary_component),
        "spawned_lights": [light_summary(light) for light in lights],
        "player_start_transform": transform_dict(player_start),
    }

    saved_current = level_editor_subsystem.save_current_level()
    saved_asset = unreal.EditorAssetLibrary.save_asset(map_path, only_if_is_dirty=False)
    loaded = level_editor_subsystem.load_level(asset_path=map_path)
    if not loaded:
        raise RuntimeError(f"Created map could not be loaded for validation: {map_path}")

    return validate_loaded_map(
        target=target,
        asset=asset,
        preexisting_map=False,
        saved=bool(saved_current and saved_asset),
        created_details=created_details,
    )


report = {
    "targets": [],
    "success": False,
    "errors": [],
}

for target in TARGETS:
    try:
        report["targets"].append(create_or_validate_map(target))
    except Exception as exc:
        report["errors"].append({
            "target": target["name"],
            "message": str(exc),
            "traceback": traceback.format_exc(),
        })

report["success"] = (
    len(report["targets"]) == len(TARGETS)
    and not report["errors"]
    and all(item.get("validated_loaded") and (item.get("saved") or item.get("preexisting_map_preserved")) for item in report["targets"])
)

with open(args.report, "w", encoding="utf-8") as report_file:
    json.dump(report, report_file, indent=2, sort_keys=True)

if not report["success"]:
    raise RuntimeError("Fab map creation/validation failed; see report for details: " + args.report)
