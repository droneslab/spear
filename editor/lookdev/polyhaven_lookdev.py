from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse


DEFAULT_RAW_CACHE_ROOT = "/mnt/share/local/eph/materials/polyhaven"
DEFAULT_IMPORT_ROOT = "/Game/SPEAR/MaterialLibrary/PolyHaven"
DEFAULT_SOURCE_MAP_PATH = "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic"
DEFAULT_TARGET_MAP_PATH = "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1"
POLYHAVEN_API_FILES_URL_TEMPLATE = "https://api.polyhaven.com/files/{asset_id}"
POLYHAVEN_USER_AGENT = "SPEAR-PolyHaven-Lookdev/1.0"
SAFE_ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


REQUIRED_CATEGORIES = (
    "walls",
    "ceilings",
    "floors",
    "wood_furniture",
    "fabric",
    "lamp_shade",
    "dark_electronics_metal_glass",
)


CHANNEL_DEFINITIONS = {
    "basecolor": {
        "parameter": "BaseColor",
        "required": True,
        "file_keys": ("Diffuse", "diffuse", "Base_Color", "BaseColor", "albedo", "Albedo", "color", "Color", "col", "col_1"),
        "formats": ("jpg", "png", "exr"),
        "srgb": True,
        "compression": "default",
    },
    "normal": {
        "parameter": "Normal",
        "required": False,
        "file_keys": ("nor_dx", "NormalDX", "normal_dx", "Normal", "normal", "nor_gl"),
        "formats": ("jpg", "png", "exr"),
        "srgb": False,
        "compression": "normalmap",
    },
    "roughness": {
        "parameter": "Roughness",
        "required": False,
        "file_keys": ("Rough", "rough", "roughness", "Roughness"),
        "formats": ("jpg", "png", "exr"),
        "srgb": False,
        "compression": "grayscale",
    },
    "metallic": {
        "parameter": "Metallic",
        "required": False,
        "file_keys": ("Metal", "metal", "Metallic", "metallic"),
        "formats": ("jpg", "png", "exr"),
        "srgb": False,
        "compression": "grayscale",
    },
    "ao": {
        "parameter": "AmbientOcclusion",
        "required": False,
        "file_keys": ("AO", "ao", "AmbientOcclusion", "ambient_occlusion"),
        "formats": ("jpg", "png", "exr"),
        "srgb": False,
        "compression": "grayscale",
    },
}


def load_json(path: str | os.PathLike[str]) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def manifest_materials_by_category(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        material["category"]: material
        for material in manifest.get("materials", [])
        if isinstance(material, dict) and isinstance(material.get("category"), str)
    }


def validate_manifest(manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(manifest, dict):
        return ["manifest must be an object"]
    if manifest.get("provider") != "polyhaven":
        errors.append("manifest provider must be 'polyhaven'")
    if manifest.get("raw_cache_root") != DEFAULT_RAW_CACHE_ROOT:
        errors.append(f"raw_cache_root must be {DEFAULT_RAW_CACHE_ROOT}")
    if manifest.get("import_root") != DEFAULT_IMPORT_ROOT:
        errors.append(f"import_root must be {DEFAULT_IMPORT_ROOT}")
    if manifest.get("source_map_path") != DEFAULT_SOURCE_MAP_PATH:
        errors.append(f"source_map_path must be {DEFAULT_SOURCE_MAP_PATH}")
    if manifest.get("target_map_path") != DEFAULT_TARGET_MAP_PATH:
        errors.append(f"target_map_path must be {DEFAULT_TARGET_MAP_PATH}")
    if manifest.get("resolution") not in {"1k", "2k", "4k", "8k"}:
        errors.append("resolution must be one of 1k, 2k, 4k, 8k")
    if manifest.get("file_format") not in {"jpg", "png", "exr"}:
        errors.append("file_format must be one of jpg, png, exr")

    materials = manifest.get("materials")
    if not isinstance(materials, list):
        errors.append("manifest materials must be an array")
        materials = []
    materials_by_category = manifest_materials_by_category({"materials": materials})
    missing = set(REQUIRED_CATEGORIES) - set(materials_by_category)
    if missing:
        errors.append(f"manifest is missing material categories: {', '.join(sorted(missing))}")

    seen_assets: set[str] = set()
    seen_categories: set[str] = set()
    for material in materials:
        if not isinstance(material, dict):
            errors.append("manifest material entries must be objects")
            continue
        category = material.get("category")
        asset_id = material.get("asset_id")
        instance_name = material.get("material_instance")
        if category not in REQUIRED_CATEGORIES:
            errors.append(f"unexpected material category: {category}")
        elif category in seen_categories:
            errors.append(f"duplicate material category: {category}")
        else:
            seen_categories.add(category)
        if not asset_id or not isinstance(asset_id, str):
            errors.append(f"material {category!r} must define a Poly Haven asset_id")
        elif not SAFE_ASSET_ID_RE.fullmatch(asset_id):
            errors.append(f"material {category!r} has an unsafe Poly Haven asset_id")
        else:
            seen_assets.add(asset_id)
        if not instance_name or not str(instance_name).startswith("MI_PH_"):
            errors.append(f"material {category!r} material_instance must start with MI_PH_")
    if not seen_assets:
        errors.append("manifest must include at least one Poly Haven texture asset")

    rules = manifest.get("assignment_rules")
    if not isinstance(rules, list) or not rules:
        errors.append("manifest assignment_rules must be a non-empty array")
    else:
        seen_rule_categories = set()
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict) or set(rule) != {"category", "tokens"}:
                errors.append(f"assignment_rules[{index}] must contain exactly category and tokens")
                continue
            category = rule["category"]
            tokens = rule["tokens"]
            if category not in REQUIRED_CATEGORIES or category in seen_rule_categories:
                errors.append(f"assignment_rules[{index}] has an unknown or duplicate category")
            seen_rule_categories.add(category)
            if not isinstance(tokens, list) or not tokens or not all(
                    isinstance(token, str) and token.strip() for token in tokens):
                errors.append(f"assignment_rules[{index}].tokens must be non-empty strings")
        if seen_rule_categories != set(REQUIRED_CATEGORIES):
            errors.append("assignment_rules must cover every required material category")

    return errors


def validate_map_guardrails(source_map_path: str, target_map_path: str) -> dict[str, Any]:
    errors = []
    if source_map_path != DEFAULT_SOURCE_MAP_PATH:
        errors.append(f"source map must be the protected realistic variant: {DEFAULT_SOURCE_MAP_PATH}")
    if target_map_path != DEFAULT_TARGET_MAP_PATH:
        errors.append(f"target map must be the Poly Haven v1 variant: {DEFAULT_TARGET_MAP_PATH}")
    if source_map_path == target_map_path:
        errors.append("source and target map paths must differ")
    if target_map_path == DEFAULT_SOURCE_MAP_PATH:
        errors.append("target map may not be the protected realistic variant")
    return {
        "source_map_path": source_map_path,
        "target_map_path": target_map_path,
        "protected_source_map_path": DEFAULT_SOURCE_MAP_PATH,
        "target_path_allowed": target_map_path == DEFAULT_TARGET_MAP_PATH,
        "source_path_allowed": source_map_path == DEFAULT_SOURCE_MAP_PATH,
        "errors": errors,
    }


def iter_channel_key_candidates(channel: str, overrides: dict[str, str] | None = None) -> tuple[str, ...]:
    override = (overrides or {}).get(channel)
    defaults = CHANNEL_DEFINITIONS[channel]["file_keys"]
    if override:
        return (override,) + tuple(key for key in defaults if key != override)
    return tuple(defaults)


def filename_from_url(url: str) -> str:
    parsed = urlparse(url)
    filename = unquote(os.path.basename(parsed.path))
    if (not filename or filename in {".", ".."} or Path(filename).name != filename
            or "/" in filename or "\\" in filename or "\x00" in filename):
        raise ValueError("Poly Haven URL contains an unsafe decoded filename")
    return filename


def local_write_path(path: str | os.PathLike[str]) -> Path:
    resolved = Path(path).resolve()
    nas = Path('/mnt/share/nas')
    if resolved == nas or nas in resolved.parents:
        raise ValueError('NAS is read-only; use local cache/report output')
    return resolved


def raw_texture_path(raw_cache_root: str, asset_id: str, filename: str) -> str:
    if not isinstance(asset_id, str) or not SAFE_ASSET_ID_RE.fullmatch(asset_id):
        raise ValueError("unsafe Poly Haven asset_id")
    if (not isinstance(filename, str) or not filename or filename in {".", ".."}
            or Path(filename).name != filename or "/" in filename or "\\" in filename
            or "\x00" in filename):
        raise ValueError("unsafe Poly Haven filename")
    root = local_write_path(raw_cache_root)
    candidate = (root / asset_id / filename).resolve()
    if candidate == root or root not in candidate.parents:
        raise ValueError("Poly Haven texture path escapes the raw cache root")
    return str(candidate)


def select_texture_files(
    asset_id: str,
    files_response: dict[str, Any],
    raw_cache_root: str,
    resolution: str = "1k",
    file_format: str = "jpg",
    texture_key_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    selected: dict[str, Any] = {}
    skipped: dict[str, str] = {}
    format_candidates = (file_format,) + tuple(fmt for fmt in ("jpg", "png", "exr") if fmt != file_format)

    for channel, definition in CHANNEL_DEFINITIONS.items():
        chosen_key = None
        chosen_resolution = None
        chosen_format = None
        chosen_entry = None
        for key in iter_channel_key_candidates(channel, texture_key_overrides):
            by_resolution = files_response.get(key)
            if not isinstance(by_resolution, dict):
                continue
            resolution_candidates = (resolution,) + tuple(
                candidate for candidate in ("1k", "2k", "4k", "8k") if candidate != resolution
            )
            for res in resolution_candidates:
                by_format = by_resolution.get(res)
                if not isinstance(by_format, dict):
                    continue
                for fmt in format_candidates:
                    entry = by_format.get(fmt)
                    if isinstance(entry, dict) and entry.get("url"):
                        chosen_key = key
                        chosen_resolution = res
                        chosen_format = fmt
                        chosen_entry = entry
                        break
                if chosen_entry is not None:
                    break
            if chosen_entry is not None:
                break

        if chosen_entry is None:
            severity = "required" if definition["required"] else "optional"
            skipped[channel] = f"{severity} channel not present for requested keys/resolution/format"
            continue

        filename = filename_from_url(chosen_entry["url"])
        selected[channel] = {
            "asset_id": asset_id,
            "channel": channel,
            "polyhaven_key": chosen_key,
            "resolution": chosen_resolution,
            "format": chosen_format,
            "url": chosen_entry["url"],
            "size": chosen_entry.get("size"),
            "md5": chosen_entry.get("md5"),
            "local_path": raw_texture_path(raw_cache_root, asset_id, filename),
            "filename": filename,
            "unreal_parameter": definition["parameter"],
            "srgb": definition["srgb"],
            "compression": definition["compression"],
        }

    return {
        "asset_id": asset_id,
        "selected": selected,
        "skipped": skipped,
    }


def md5_file(path: str | os.PathLike[str]) -> str:
    digest = hashlib.md5()  # nosec: used only to verify Poly Haven-provided file checksums
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_cached_texture(path: str | os.PathLike[str], expected_md5: str | None) -> dict[str, Any]:
    """Return cache evidence, rejecting a provider-checksum mismatch."""
    actual_md5 = md5_file(path) if expected_md5 else None
    if expected_md5 and actual_md5 != expected_md5:
        raise RuntimeError(
            f"MD5 mismatch for cached Poly Haven texture {path}: expected "
            f"{expected_md5}, got {actual_md5}; refusing quarantined cache entry")
    return {
        "actual_md5": actual_md5,
        "valid_md5": actual_md5 == expected_md5 if expected_md5 else None,
    }


def texture_asset_name(asset_id: str, channel: str) -> str:
    return f"T_PH_{asset_id}_{channel}"


def category_material_asset_name(material_spec: dict[str, Any]) -> str:
    return material_spec["material_instance"]


def assignment_text(actor_label: str, slot_material_name: str | None = None) -> str:
    parts = [actor_label or ""]
    if slot_material_name:
        parts.append(slot_material_name)
    return " ".join(parts).replace("_", " ").replace("-", " ").lower()


def _split_identifier_words(value: str) -> list[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    return [match.group(0).lower() for match in re.finditer(r"[A-Za-z0-9]+", spaced)]


def _assignment_match_terms(actor_label: str, slot_material_name: str | None = None) -> dict[str, Any]:
    parts = [actor_label or ""]
    if slot_material_name:
        parts.append(slot_material_name)

    chunks: list[str] = []
    words: list[str] = []
    for part in parts:
        for match in re.finditer(r"[A-Za-z0-9]+", part):
            chunk = match.group(0)
            chunks.append(chunk.lower())
            words.extend(_split_identifier_words(chunk))
    return {
        "chunks": set(chunks),
        "words": words,
    }


def _contains_word_sequence(words: list[str], candidate: list[str]) -> bool:
    if not candidate or len(candidate) > len(words):
        return False
    last_start = len(words) - len(candidate)
    for start in range(last_start + 1):
        if words[start : start + len(candidate)] == candidate:
            return True
    return False


def assignment_rule_matches(
    actor_label: str,
    slot_material_name: str | None,
    token: str,
) -> bool:
    terms = _assignment_match_terms(actor_label, slot_material_name)
    token_chunks = [match.group(0).lower() for match in re.finditer(r"[A-Za-z0-9]+", token)]
    if len(token_chunks) == 1:
        token_words = _split_identifier_words(token_chunks[0])
        return token_chunks[0] in terms["chunks"] or any(word in terms["words"] for word in token_words)
    return _contains_word_sequence(terms["words"], token_chunks)


def category_for_material_slot(
    actor_label: str,
    slot_material_name: str | None,
    assignment_rules: list[dict[str, Any]],
) -> str | None:
    for rule in assignment_rules:
        tokens = rule.get("tokens", [])
        if any(assignment_rule_matches(actor_label, slot_material_name, str(token)) for token in tokens):
            return rule["category"]
    return None


def assignment_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_map_path": manifest["source_map_path"],
        "target_map_path": manifest["target_map_path"],
        "raw_cache_root": manifest["raw_cache_root"],
        "import_root": manifest["import_root"],
        "material_categories": [material["category"] for material in manifest["materials"]],
        "assignment_rules": manifest["assignment_rules"],
    }
