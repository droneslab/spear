#!/usr/bin/env python3
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path


REPO = Path("/home/yashturkar/Workspace/spear")
RUN_DIR = REPO / ".control-tower/runs/fab_public_parking_industrial_studio_cook_20260718T015741Z"
UNREAL_PAK = Path("/home/yashturkar/Linux_Unreal_Engine_5.5.4/Engine/Binaries/Linux/UnrealPak")
PAKS = {
    "archive": REPO / "cpp/unreal_projects/SpearSim/Standalone-Development/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak",
    "staged": REPO / "cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak",
}
TARGETS = [
    ("apartment_0000", "/Game/SPEAR/Scenes/apartment_0000/Maps/apartment_0000"),
    ("infinigen_indoors_0000", "/Game/SPEAR/Scenes/infinigen_indoors_0000/Maps/infinigen_indoors_0000"),
    ("cafeteria_500sqft_v2", "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2"),
    ("cafeteria_500sqft_v2_flashlight_validation_dark", "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark"),
    ("infinigen_1dcacf23", "/Game/SPEAR/Scenes/infinigen_1dcacf23/Maps/infinigen_1dcacf23"),
    ("infinigen_189cc130", "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130"),
    ("shopping_mall_scene", "/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL"),
    ("public_parking", "/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model"),
    ("industrial_studio", "/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model"),
    ("infinigen_189cc130_realistic", "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic"),
]
REQUIRED_NEW_ALIASES = {"public_parking", "industrial_studio"}


def sha256(path):
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pak_entry_for(map_path, ext):
    if not map_path.startswith("/Game/"):
        raise ValueError(f"unsupported map path: {map_path}")
    return f"SpearSim/Content/{map_path[len('/Game/'):]}.{ext}"


def list_pak(label, pak):
    log_path = RUN_DIR / "logs" / f"{label}_pak_list.log"
    if not pak.exists():
        log_path.write_text(f"missing pak: {pak}\n")
        return 100, set()
    with log_path.open("w") as out:
        rc = subprocess.run([str(UNREAL_PAK), str(pak), "-List"], stdout=out, stderr=subprocess.STDOUT).returncode
    text = log_path.read_text(errors="replace")
    entries = set(re.findall(r'"([^"]+)"', text))
    return rc, entries


def main():
    RUN_DIR.joinpath("logs").mkdir(parents=True, exist_ok=True)
    RUN_DIR.joinpath("manifests").mkdir(parents=True, exist_ok=True)

    pak_results = {}
    for label, pak in PAKS.items():
        rc, entries = list_pak(label, pak)
        pak_results[label] = {
            "path": str(pak),
            "exists": pak.exists(),
            "size_bytes": pak.stat().st_size if pak.exists() else None,
            "sha256": sha256(pak),
            "unrealpak_list_exit": rc,
            "entry_count": len(entries),
            "entries": entries,
        }

    rows = []
    relevant_lines = []
    for alias, map_path in TARGETS:
        row = {
            "alias": alias,
            "unreal_map_path": map_path,
            "required_for_task": alias in REQUIRED_NEW_ALIASES,
        }
        for label in PAKS:
            entries = pak_results[label]["entries"]
            umap = pak_entry_for(map_path, "umap")
            uexp = pak_entry_for(map_path, "uexp")
            row[f"{label}_umap"] = umap in entries
            row[f"{label}_uexp"] = uexp in entries
            row[f"{label}_ok"] = row[f"{label}_umap"] and row[f"{label}_uexp"]
            for entry in sorted(e for e in entries if map_path[len("/Game/"):] in e):
                relevant_lines.append(f"{label}\t{alias}\t{entry}")
        row["ok"] = row["archive_ok"] and row["staged_ok"]
        rows.append(row)

    archive_and_staged_hash_match = (
        pak_results["archive"]["sha256"] is not None
        and pak_results["archive"]["sha256"] == pak_results["staged"]["sha256"]
        and pak_results["archive"]["size_bytes"] == pak_results["staged"]["size_bytes"]
    )
    all_entries_ok = all(row["ok"] for row in rows)
    new_maps_ok = all(row["ok"] for row in rows if row["required_for_task"])
    unrealpak_ok = all(result["unrealpak_list_exit"] == 0 for result in pak_results.values())
    status = "success" if all_entries_ok and new_maps_ok and unrealpak_ok and archive_and_staged_hash_match else "failed"

    coverage_table = RUN_DIR / "coverage_table.md"
    with coverage_table.open("w") as out:
        out.write("| alias | required | archive .umap | archive .uexp | staged .umap | staged .uexp |\n")
        out.write("| --- | --- | --- | --- | --- | --- |\n")
        for row in rows:
            out.write(
                f"| {row['alias']} | {'yes' if row['required_for_task'] else 'coverage'} | "
                f"{'yes' if row['archive_umap'] else 'no'} | "
                f"{'yes' if row['archive_uexp'] else 'no'} | "
                f"{'yes' if row['staged_umap'] else 'no'} | "
                f"{'yes' if row['staged_uexp'] else 'no'} |\n"
            )

    relevant_path = RUN_DIR / "manifests" / "pak_inventory_required_and_coverage_entries.tsv"
    relevant_path.write_text("\n".join(sorted(set(relevant_lines))) + "\n")

    summary = {
        "status": status,
        "target_count": len(TARGETS),
        "target_aliases": [alias for alias, _ in TARGETS],
        "required_new_aliases": sorted(REQUIRED_NEW_ALIASES),
        "all_target_entries_present": all_entries_ok,
        "required_new_entries_present": new_maps_ok,
        "archive_and_staged_hash_match": archive_and_staged_hash_match,
        "paks": {label: {k: v for k, v in result.items() if k != "entries"} for label, result in pak_results.items()},
        "coverage": rows,
        "coverage_table": str(coverage_table),
        "relevant_inventory_entries": str(relevant_path),
    }
    (RUN_DIR / "verification_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    with (RUN_DIR / "verification_summary.txt").open("w") as out:
        out.write(f"status={status}\n")
        out.write(f"target_count={len(TARGETS)}\n")
        out.write(f"required_new_entries_present={str(new_maps_ok).lower()}\n")
        out.write(f"all_target_entries_present={str(all_entries_ok).lower()}\n")
        out.write(f"archive_and_staged_hash_match={str(archive_and_staged_hash_match).lower()}\n")
        for label, result in summary["paks"].items():
            out.write(
                f"{label}_pak={result['path']} exists={result['exists']} "
                f"size_bytes={result['size_bytes']} sha256={result['sha256']} "
                f"unrealpak_list_exit={result['unrealpak_list_exit']} entry_count={result['entry_count']}\n"
            )
        out.write(f"coverage_table={coverage_table}\n")
        out.write(f"relevant_inventory_entries={relevant_path}\n\n")
        out.write(coverage_table.read_text())

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if status == "success" else 10


if __name__ == "__main__":
    sys.exit(main())
