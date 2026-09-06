from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import urllib.request

import unreal


SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import polyhaven_lookdev as lookdev  # noqa: E402


DEFAULT_REPORT = ".control-tower/runs/infinigen_189cc130_polyhaven_v1/polyhaven_lookdev_report.json"
MASTER_DIR_NAME = "Masters"
TEXTURE_DIR_NAME = "Textures"
MATERIAL_DIR_NAME = "Materials"
MASTER_MATERIAL_NAME = "M_PolyHaven_PBR"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest",
        default=os.path.join(SCRIPT_DIR, "infinigen_189cc130_polyhaven_v1.json"),
    )
    parser.add_argument("--source-map-path")
    parser.add_argument("--target-map-path")
    parser.add_argument("--raw-cache-root")
    parser.add_argument("--report", default=DEFAULT_REPORT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--replace-target", action="store_true")
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--keep-editor-open", action="store_true")
    return parser.parse_args()


def json_value(value):
    if isinstance(value, (int, float, str, bool)) or value is None:
        return value
    if hasattr(value, "name"):
        return value.name
    return str(value)


def set_prop(obj, name, value):
    try:
        obj.set_editor_property(name, value)
        return True
    except Exception as exc:
        class_name = type(obj).__name__
        get_class = getattr(obj, "get_class", None)
        if get_class is not None:
            try:
                class_name = get_class().get_name()
            except Exception:
                pass
        unreal.log_warning(f"Could not set {class_name}.{name}: {exc}")
        return False


def get_prop(obj, name):
    try:
        return json_value(obj.get_editor_property(name))
    except Exception:
        return None


def enum_value(enum_name, members):
    enum_cls = getattr(unreal, enum_name, None)
    if enum_cls is None:
        return None
    for member in members:
        if hasattr(enum_cls, member):
            return getattr(enum_cls, member)
    return None


def material_property(name):
    return enum_value(
        "MaterialProperty",
        (name, f"MP_{name}", f"MATERIAL_PROPERTY_MP_{name}"),
    )


def texture_compression_value(kind):
    candidates = {
        "default": ("TC_DEFAULT", "DEFAULT", "TextureCompressionSettings.TC_DEFAULT"),
        "normalmap": ("TC_NORMALMAP", "NORMALMAP", "TextureCompressionSettings.TC_NORMALMAP"),
        "grayscale": ("TC_GRAYSCALE", "GRAYSCALE", "TC_MASKS", "MASKS"),
    }[kind]
    return enum_value("TextureCompressionSettings", candidates)


def sampler_type_value(kind):
    candidates = {
        "color": ("SAMPLERTYPE_COLOR", "COLOR", "MaterialSamplerType.SAMPLERTYPE_COLOR"),
        "normal": ("SAMPLERTYPE_NORMAL", "NORMAL", "MaterialSamplerType.SAMPLERTYPE_NORMAL"),
        "linear": ("SAMPLERTYPE_LINEAR_COLOR", "LINEAR_COLOR", "MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR"),
    }[kind]
    return enum_value("MaterialSamplerType", candidates)


def mesh_component(actor):
    cls = getattr(unreal, "StaticMeshComponent", None)
    if cls is None:
        return None
    try:
        return actor.get_component_by_class(cls)
    except Exception:
        return None


def actor_class_name(actor):
    return actor.get_class().get_name()


def component_material_count(component):
    for method_name in ("get_num_materials", "GetNumMaterials"):
        method = getattr(component, method_name, None)
        if method is None:
            continue
        try:
            return int(method())
        except Exception:
            pass
    try:
        return len(component.get_editor_property("override_materials"))
    except Exception:
        return 1


def asset_path_join(*parts):
    return "/".join(str(part).strip("/") for part in parts if str(part).strip("/"))


def package_path(import_root, *parts):
    return "/" + asset_path_join(import_root, *parts)


def ensure_directory(path):
    if not unreal.EditorAssetLibrary.does_directory_exist(path):
        unreal.EditorAssetLibrary.make_directory(path)


def fetch_polyhaven_files(asset_id):
    url = lookdev.POLYHAVEN_API_FILES_URL_TEMPLATE.format(asset_id=asset_id)
    request = urllib.request.Request(url, headers={"User-Agent": lookdev.POLYHAVEN_USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def download_texture(texture_spec, skip_download):
    path = str(lookdev.local_write_path(texture_spec["local_path"]))
    expected_md5 = texture_spec.get("md5")
    entry = {
        "asset_id": texture_spec["asset_id"],
        "channel": texture_spec["channel"],
        "url": texture_spec["url"],
        "local_path": path,
        "expected_md5": expected_md5,
        "downloaded": False,
        "cache_hit": False,
        "valid_md5": None,
    }
    if os.path.exists(path):
        entry["cache_hit"] = True
        entry.update(lookdev.verify_cached_texture(path, expected_md5))
        return entry
    if skip_download:
        entry["skipped"] = "missing from raw cache and --skip-download was set"
        return entry

    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".download-", dir=os.path.dirname(path))
    os.close(fd)
    try:
        request = urllib.request.Request(texture_spec["url"], headers={"User-Agent": lookdev.POLYHAVEN_USER_AGENT})
        with urllib.request.urlopen(request, timeout=300) as response, open(temp_path, "wb") as out_file:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out_file.write(chunk)
        if expected_md5:
            actual = lookdev.md5_file(temp_path)
            entry["actual_md5"] = actual
            entry["valid_md5"] = actual == expected_md5
            if actual != expected_md5:
                raise RuntimeError(f"MD5 mismatch for {path}: expected {expected_md5}, got {actual}")
        os.replace(temp_path, path)
        entry["downloaded"] = True
        entry["size_bytes"] = os.path.getsize(path)
        return entry
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def configure_texture_asset(texture, channel_spec):
    settings = {
        "srgb": channel_spec["srgb"],
    }
    compression = texture_compression_value(channel_spec["compression"])
    if compression is not None:
        settings["compression_settings"] = compression
    if channel_spec["channel"] == "normal":
        set_prop(texture, "flip_green_channel", False)
    for name, value in settings.items():
        set_prop(texture, name, value)
    try:
        texture.modify()
    except Exception:
        pass
    return {name: get_prop(texture, name) for name in ("srgb", "compression_settings", "flip_green_channel")}


def import_texture(channel_spec, import_root, replace_existing=False):
    texture_dir = package_path(import_root, TEXTURE_DIR_NAME, channel_spec["asset_id"])
    ensure_directory(texture_dir)
    asset_name = lookdev.texture_asset_name(channel_spec["asset_id"], channel_spec["channel"])
    asset_path = package_path(texture_dir, asset_name)
    entry = {
        "asset_id": channel_spec["asset_id"],
        "channel": channel_spec["channel"],
        "source_file": channel_spec["local_path"],
        "asset_path": asset_path,
        "created": False,
        "reused": False,
        "configured_settings": {},
    }
    if not os.path.exists(channel_spec["local_path"]):
        entry["skipped"] = "raw texture file missing"
        return entry
    texture = unreal.EditorAssetLibrary.load_asset(asset_path)
    if texture is not None and not replace_existing:
        entry["reused"] = True
    else:
        task = unreal.AssetImportTask()
        set_prop(task, "filename", channel_spec["local_path"])
        set_prop(task, "destination_path", texture_dir)
        set_prop(task, "destination_name", asset_name)
        set_prop(task, "replace_existing", bool(replace_existing))
        set_prop(task, "automated", True)
        set_prop(task, "save", True)
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        texture = unreal.EditorAssetLibrary.load_asset(asset_path)
        entry["created"] = texture is not None
    if texture is None:
        entry["skipped"] = "unreal import did not produce a texture asset"
        return entry
    entry["configured_settings"] = configure_texture_asset(texture, channel_spec)
    unreal.EditorAssetLibrary.save_asset(asset_path, only_if_is_dirty=False)
    return entry


def connect_to_property(material, expression, output_name, property_name):
    prop = material_property(property_name)
    if prop is not None:
        unreal.MaterialEditingLibrary.connect_material_property(expression, output_name, prop)


def create_texture_parameter(material, name, x, y, sampler_kind, default_texture_path=None):
    expression = unreal.MaterialEditingLibrary.create_material_expression(
        material,
        unreal.MaterialExpressionTextureSampleParameter2D,
        x,
        y,
    )
    set_prop(expression, "parameter_name", name)
    sampler = sampler_type_value(sampler_kind)
    if sampler is not None:
        set_prop(expression, "sampler_type", sampler)
    if default_texture_path:
        default_texture = unreal.EditorAssetLibrary.load_asset(default_texture_path)
        if default_texture is not None:
            set_prop(expression, "texture", default_texture)
    return expression


def create_scalar_parameter(material, name, default_value, x, y):
    expression = unreal.MaterialEditingLibrary.create_material_expression(
        material,
        unreal.MaterialExpressionScalarParameter,
        x,
        y,
    )
    set_prop(expression, "parameter_name", name)
    set_prop(expression, "default_value", float(default_value))
    return expression


def create_multiply(material, a_expression, a_output, b_expression, b_output, x, y):
    expression = unreal.MaterialEditingLibrary.create_material_expression(material, unreal.MaterialExpressionMultiply, x, y)
    unreal.MaterialEditingLibrary.connect_material_expressions(a_expression, a_output, expression, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(b_expression, b_output, expression, "B")
    return expression


def ensure_master_material(import_root, default_texture_paths):
    master_dir = package_path(import_root, MASTER_DIR_NAME)
    ensure_directory(master_dir)
    master_path = package_path(master_dir, MASTER_MATERIAL_NAME)
    material = unreal.EditorAssetLibrary.load_asset(master_path)
    created = False
    if material is None:
        material = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            asset_name=MASTER_MATERIAL_NAME,
            package_path=master_dir,
            asset_class=unreal.Material,
            factory=unreal.MaterialFactoryNew(),
        )
        if material is None:
            raise RuntimeError(f"Failed to create master material: {master_path}")
        created = True

        base_color = create_texture_parameter(
            material,
            "BaseColor",
            -780,
            -240,
            "color",
            default_texture_paths.get("basecolor") or "/Engine/EngineResources/WhiteSquareTexture",
        )
        normal = create_texture_parameter(
            material,
            "Normal",
            -780,
            -60,
            "normal",
            default_texture_paths.get("normal") or "/Engine/EngineResources/DefaultNormal",
        )
        roughness = create_texture_parameter(
            material,
            "Roughness",
            -780,
            120,
            "linear",
            default_texture_paths.get("roughness") or "/Engine/EngineResources/WhiteSquareTexture",
        )
        roughness_scale = create_scalar_parameter(material, "RoughnessScale", 1.0, -780, 300)
        roughness_out = create_multiply(material, roughness, "R", roughness_scale, "", -520, 170)

        metallic = create_texture_parameter(
            material,
            "Metallic",
            -300,
            120,
            "linear",
            default_texture_paths.get("metallic") or "/Engine/EngineResources/WhiteSquareTexture",
        )
        metallic_scale = create_scalar_parameter(material, "MetallicScale", 0.0, -300, 300)
        metallic_out = create_multiply(material, metallic, "R", metallic_scale, "", -40, 170)

        ao = create_texture_parameter(
            material,
            "AmbientOcclusion",
            -300,
            -60,
            "linear",
            default_texture_paths.get("ao") or "/Engine/EngineResources/WhiteSquareTexture",
        )
        ao_scale = create_scalar_parameter(material, "AOScale", 1.0, -300, -240)
        ao_out = create_multiply(material, ao, "R", ao_scale, "", -40, -90)

        connect_to_property(material, base_color, "RGB", "BASE_COLOR")
        connect_to_property(material, normal, "RGB", "NORMAL")
        connect_to_property(material, roughness_out, "", "ROUGHNESS")
        connect_to_property(material, metallic_out, "", "METALLIC")
        connect_to_property(material, ao_out, "", "AMBIENT_OCCLUSION")
        unreal.MaterialEditingLibrary.recompile_material(material)

    unreal.EditorAssetLibrary.save_asset(master_path, only_if_is_dirty=False)
    return material, {"asset_path": master_path, "created": created}


def create_or_load_material_instance(material_spec, master_material, import_root, imported_textures):
    material_dir = package_path(import_root, MATERIAL_DIR_NAME)
    ensure_directory(material_dir)
    asset_name = lookdev.category_material_asset_name(material_spec)
    asset_path = package_path(material_dir, asset_name)
    instance = unreal.EditorAssetLibrary.load_asset(asset_path)
    created = False
    if instance is None:
        factory = unreal.MaterialInstanceConstantFactoryNew()
        set_prop(factory, "initial_parent", master_material)
        instance = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            asset_name=asset_name,
            package_path=material_dir,
            asset_class=unreal.MaterialInstanceConstant,
            factory=factory,
        )
        if instance is None:
            raise RuntimeError(f"Failed to create material instance: {asset_path}")
        created = True
    set_prop(instance, "parent", master_material)

    assigned_parameters = {}
    material_textures = imported_textures.get(material_spec["category"], {})
    for channel, texture_entry in material_textures.items():
        if texture_entry.get("skipped"):
            continue
        texture = unreal.EditorAssetLibrary.load_asset(texture_entry["asset_path"])
        if texture is None:
            continue
        parameter_name = lookdev.CHANNEL_DEFINITIONS[channel]["parameter"]
        unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(instance, parameter_name, texture)
        assigned_parameters[parameter_name] = texture_entry["asset_path"]

    metallic_scale = 1.0 if "metallic" in material_textures and not material_textures["metallic"].get("skipped") else 0.0
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(instance, "MetallicScale", metallic_scale)
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(instance, "RoughnessScale", 1.0)
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(instance, "AOScale", 1.0)
    unreal.EditorAssetLibrary.save_asset(asset_path, only_if_is_dirty=False)
    return instance, {
        "category": material_spec["category"],
        "asset_id": material_spec["asset_id"],
        "asset_path": asset_path,
        "created": created,
        "assigned_parameters": assigned_parameters,
        "scalar_parameters": {
            "MetallicScale": metallic_scale,
            "RoughnessScale": 1.0,
            "AOScale": 1.0,
        },
    }


def ensure_target_map(source_map_path, target_map_path, replace_target):
    if not unreal.EditorAssetLibrary.does_asset_exist(source_map_path):
        raise RuntimeError(f"Missing protected source map: {source_map_path}")
    target_exists_before = unreal.EditorAssetLibrary.does_asset_exist(target_map_path)
    deleted_existing_target = False
    duplicated = False
    if target_exists_before and replace_target:
        if target_map_path == source_map_path or target_map_path == lookdev.DEFAULT_SOURCE_MAP_PATH:
            raise RuntimeError("Refusing to delete protected source map")
        deleted_existing_target = bool(unreal.EditorAssetLibrary.delete_asset(target_map_path))
        if not deleted_existing_target:
            raise RuntimeError(f"Failed to delete existing target map: {target_map_path}")
        target_exists_before = False
    if not target_exists_before:
        duplicated = bool(unreal.EditorAssetLibrary.duplicate_asset(source_map_path, target_map_path))
        if not duplicated:
            raise RuntimeError(f"Failed to duplicate {source_map_path} to {target_map_path}")
        unreal.EditorAssetLibrary.save_asset(target_map_path, only_if_is_dirty=False)
    if not unreal.EditorLoadingAndSavingUtils.load_map(target_map_path):
        raise RuntimeError(f"Failed to load target map: {target_map_path}")
    return {
        "source_map_path": source_map_path,
        "target_map_path": target_map_path,
        "protected_source_map_path": lookdev.DEFAULT_SOURCE_MAP_PATH,
        "target_existed_before": target_exists_before,
        "deleted_existing_target": deleted_existing_target,
        "duplicated_from_source": duplicated,
        "source_was_saved": False,
    }


def slot_material_name(mesh, slot_index):
    try:
        material = mesh.get_material(slot_index)
        return material.get_name() if material is not None else None
    except Exception:
        return None


def assign_polyhaven_materials(material_instances, assignment_rules):
    assigned = []
    skipped = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor_class_name(actor) != "StaticMeshActor":
            continue
        label = actor.get_actor_label()
        mesh = mesh_component(actor)
        if mesh is None:
            skipped.append({"actor_label": label, "reason": "no StaticMeshComponent"})
            continue
        slot_count = component_material_count(mesh)
        actor_entry = {
            "actor_label": label,
            "slot_count": slot_count,
            "assigned_slots": [],
        }
        for slot_index in range(slot_count):
            existing_name = slot_material_name(mesh, slot_index)
            category = lookdev.category_for_material_slot(label, existing_name, assignment_rules)
            if category is None:
                continue
            material = material_instances[category]["material"]
            try:
                mesh.set_material(slot_index, material)
                actor_entry["assigned_slots"].append(
                    {
                        "slot_index": slot_index,
                        "previous_material": existing_name,
                        "category": category,
                        "new_material": material_instances[category]["path"],
                    }
                )
            except Exception as exc:
                skipped.append(
                    {
                        "actor_label": label,
                        "slot_index": slot_index,
                        "category": category,
                        "reason": f"set_material failed: {exc}",
                    }
                )
        if actor_entry["assigned_slots"]:
            if "monitorfactory" in label.lower():
                set_prop(mesh, "emissive_light_source", False)
                actor_entry["emissive_light_source"] = get_prop(mesh, "emissive_light_source")
            assigned.append(actor_entry)
    return assigned, skipped


def build_dry_run_report(manifest, guardrails):
    return {
        "mode": "dry-run",
        "map_state": {
            "source_map_path": guardrails["source_map_path"],
            "target_map_path": guardrails["target_map_path"],
            "protected_source_map_path": guardrails["protected_source_map_path"],
            "would_duplicate_source_to_target": True,
            "source_would_be_saved": False,
        },
        "downloaded": [],
        "imported": [],
        "material_instances": [],
        "assigned": [],
        "skipped": [],
        "plan": lookdev.assignment_summary(manifest),
    }


def default_texture_paths_from_imports(imported_by_asset_channel):
    defaults = {}
    for channel in lookdev.CHANNEL_DEFINITIONS:
        for by_channel in imported_by_asset_channel.values():
            entry = by_channel.get(channel)
            if entry is not None and not entry.get("skipped") and entry.get("asset_path"):
                defaults[channel] = entry["asset_path"]
                break
    return defaults


def write_report(path, report):
    path = str(lookdev.local_write_path(path))
    os.makedirs(os.path.dirname(os.path.realpath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)


def main():
    args = parse_args()
    # Validate before downloading or mutating any assets.
    lookdev.local_write_path(args.report)
    manifest = lookdev.load_json(args.manifest)
    if args.source_map_path:
        manifest["source_map_path"] = args.source_map_path
    if args.target_map_path:
        manifest["target_map_path"] = args.target_map_path
    if args.raw_cache_root:
        manifest["raw_cache_root"] = args.raw_cache_root

    manifest_errors = lookdev.validate_manifest(manifest)
    guardrails = lookdev.validate_map_guardrails(manifest["source_map_path"], manifest["target_map_path"])
    errors = manifest_errors + guardrails["errors"]
    if errors:
        raise RuntimeError("; ".join(errors))

    if args.dry_run:
        report = build_dry_run_report(manifest, guardrails)
        write_report(args.report, report)
        unreal.log(f"Wrote Poly Haven lookdev dry-run report: {args.report}")
        if not args.keep_editor_open:
            unreal.SystemLibrary.execute_console_command(None, "QUIT_EDITOR")
        return

    report = {
        "mode": "apply",
        "manifest": args.manifest,
        "map_state": ensure_target_map(
            manifest["source_map_path"],
            manifest["target_map_path"],
            args.replace_target,
        ),
        "downloaded": [],
        "texture_selection": [],
        "imported": [],
        "master_material": None,
        "material_instances": [],
        "assigned": [],
        "skipped": [],
        "saved": False,
        "validation_note": "Builder did not run visual validation, cook, package, or runtime smoke tests.",
    }

    selected_by_asset = {}
    for material_spec in manifest["materials"]:
        asset_id = material_spec["asset_id"]
        if asset_id not in selected_by_asset:
            files_response = fetch_polyhaven_files(asset_id)
            selection = lookdev.select_texture_files(
                asset_id=asset_id,
                files_response=files_response,
                raw_cache_root=manifest["raw_cache_root"],
                resolution=manifest["resolution"],
                file_format=manifest["file_format"],
                texture_key_overrides=material_spec.get("texture_key_overrides"),
            )
            selected_by_asset[asset_id] = selection
            report["texture_selection"].append(selection)
            for channel_spec in selection["selected"].values():
                report["downloaded"].append(download_texture(channel_spec, args.skip_download))

    imported_by_asset_channel = {}
    for selection in selected_by_asset.values():
        asset_id = selection["asset_id"]
        imported_by_asset_channel[asset_id] = {}
        for channel, channel_spec in selection["selected"].items():
            texture_entry = import_texture(channel_spec, manifest["import_root"])
            imported_by_asset_channel[asset_id][channel] = texture_entry
            report["imported"].append(texture_entry)
        for channel, reason in selection["skipped"].items():
            report["skipped"].append({"asset_id": asset_id, "channel": channel, "reason": reason})

    master_material, master_report = ensure_master_material(
        manifest["import_root"],
        default_texture_paths_from_imports(imported_by_asset_channel),
    )
    report["master_material"] = master_report

    material_instances = {}
    imported_by_category = {}
    for material_spec in manifest["materials"]:
        imported_by_category[material_spec["category"]] = imported_by_asset_channel[material_spec["asset_id"]]
    for material_spec in manifest["materials"]:
        instance, instance_report = create_or_load_material_instance(
            material_spec,
            master_material,
            manifest["import_root"],
            imported_by_category,
        )
        material_instances[material_spec["category"]] = {
            "material": instance,
            "path": instance_report["asset_path"],
        }
        report["material_instances"].append(instance_report)

    assigned, assignment_skips = assign_polyhaven_materials(material_instances, manifest["assignment_rules"])
    report["assigned"] = assigned
    report["skipped"].extend(assignment_skips)

    saved_material_library = unreal.EditorAssetLibrary.save_directory(
        manifest["import_root"],
        only_if_is_dirty=False,
        recursive=True,
    )
    saved_target_map = unreal.EditorAssetLibrary.save_asset(manifest["target_map_path"], only_if_is_dirty=False)
    report["saved"] = bool(saved_material_library or saved_target_map)
    report["save_results"] = {
        "material_library": bool(saved_material_library),
        "target_map": bool(saved_target_map),
        "source_map": False,
    }

    write_report(args.report, report)
    unreal.log(f"Wrote Poly Haven lookdev report: {args.report}")
    if not args.keep_editor_open:
        unreal.SystemLibrary.execute_console_command(None, "QUIT_EDITOR")


if __name__ == "__main__":
    main()
