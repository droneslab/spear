#!/usr/bin/env python3
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


REPO = Path("/home/yashturkar/Workspace/spear")
RUN_DIR = REPO / ".control-tower/runs/post_purge_7env_linux_package_20260717T145736Z"
LEDGER = REPO / "docs/environment_ledger.json"
UNREAL_PAK = Path("/home/yashturkar/Linux_Unreal_Engine_5.5.4/Engine/Binaries/Linux/UnrealPak")
PAKS = {
    "archive": REPO / "cpp/unreal_projects/SpearSim/Standalone-Development/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak",
    "staged": REPO / "cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak",
}
LICENSED_PATTERNS = [
    "CollegeCafeteria",
    "JapaneseOffice",
    "college_cafeteria",
    "japanese_office",
    "japanese-office",
]


def sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pak_entry_for(unreal_map_path: str, ext: str) -> str:
    if not unreal_map_path.startswith("/Game/"):
        raise ValueError(f"unsupported map path: {unreal_map_path}")
    return f"SpearSim/Content/{unreal_map_path[len('/Game/'):]}.{ext}"


def list_pak(label: str, pak: Path) -> tuple[int, set[str], list[str]]:
    log_path = RUN_DIR / f"{label}_pak_list.log"
    if not pak.exists():
        log_path.write_text(f"missing pak: {pak}\n")
        return 100, set(), []
    with log_path.open("w") as out:
        rc = subprocess.run([str(UNREAL_PAK), str(pak), "-List"], stdout=out, stderr=subprocess.STDOUT).returncode
    text = log_path.read_text(errors="replace")
    entries = set(re.findall(r'"([^"]+)"', text))
    licensed_hits = sorted(
        entry for entry in entries
        if any(pattern.lower() in entry.lower() for pattern in LICENSED_PATTERNS)
    )
    return rc, entries, licensed_hits


def source_info(path_text: str) -> dict:
    path = REPO / path_text
    return {
        "path": str(path),
        "exists": path.exists(),
        "is_symlink": path.is_symlink(),
        "realpath": str(path.resolve()) if path.exists() else None,
    }


def main() -> int:
    ledger = json.loads(LEDGER.read_text())
    targets = [env for env in ledger["environments"] if env.get("unreal_map_path") is not None]

    pak_results = {}
    for label, pak in PAKS.items():
        rc, entries, licensed_hits = list_pak(label, pak)
        pak_results[label] = {
            "path": str(pak),
            "exists": pak.exists(),
            "size_bytes": pak.stat().st_size if pak.exists() else None,
            "sha256": sha256(pak),
            "unrealpak_list_exit": rc,
            "licensed_path_hits": licensed_hits,
            "entry_count": len(entries),
            "entries": entries,
        }

    rows = []
    all_ok = True
    for env in targets:
        map_path = env["unreal_map_path"]
        row = {
            "alias": env["alias"],
            "unreal_map_path": map_path,
            "source_umap": source_info(env.get("local_umap_path", "")),
            "archive_umap": pak_entry_for(map_path, "umap") in pak_results["archive"]["entries"],
            "archive_uexp": pak_entry_for(map_path, "uexp") in pak_results["archive"]["entries"],
            "staged_umap": pak_entry_for(map_path, "umap") in pak_results["staged"]["entries"],
            "staged_uexp": pak_entry_for(map_path, "uexp") in pak_results["staged"]["entries"],
        }
        row["source_ok"] = row["source_umap"]["exists"]
        row["archive_ok"] = row["archive_umap"] and row["archive_uexp"]
        row["staged_ok"] = row["staged_umap"] and row["staged_uexp"]
        row["ok"] = row["source_ok"] and row["archive_ok"] and row["staged_ok"]
        rows.append(row)
        all_ok = all_ok and row["ok"]

    for result in pak_results.values():
        all_ok = all_ok and result["unrealpak_list_exit"] == 0 and not result["licensed_path_hits"]

    coverage_md = RUN_DIR / "coverage_table.md"
    with coverage_md.open("w") as out:
        out.write("| alias | unreal_map_path | source .umap | archive .umap | archive .uexp | staged .umap | staged .uexp |\n")
        out.write("| --- | --- | --- | --- | --- | --- | --- |\n")
        for row in rows:
            out.write(
                f"| {row['alias']} | {row['unreal_map_path']} | "
                f"{'yes' if row['source_ok'] else 'no'} | "
                f"{'yes' if row['archive_umap'] else 'no'} | "
                f"{'yes' if row['archive_uexp'] else 'no'} | "
                f"{'yes' if row['staged_umap'] else 'no'} | "
                f"{'yes' if row['staged_uexp'] else 'no'} |\n"
            )

    summary = {
        "status": "success" if all_ok else "failed",
        "ledger_target_count": len(targets),
        "all_required_entries_present": all(row["ok"] for row in rows),
        "licensed_absence_ok": all(not r["licensed_path_hits"] for r in pak_results.values()),
        "licensed_patterns_checked": LICENSED_PATTERNS,
        "paks": {
            label: {k: v for k, v in result.items() if k != "entries"}
            for label, result in pak_results.items()
        },
        "coverage": rows,
    }
    (RUN_DIR / "verification_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    with (RUN_DIR / "verification_summary.txt").open("w") as out:
        out.write(f"status={summary['status']}\n")
        out.write(f"ledger_target_count={len(targets)}\n")
        out.write(f"all_required_entries_present={str(summary['all_required_entries_present']).lower()}\n")
        out.write(f"licensed_absence_ok={str(summary['licensed_absence_ok']).lower()}\n")
        for label, result in summary["paks"].items():
            out.write(
                f"{label}_pak={result['path']} exists={result['exists']} "
                f"size_bytes={result['size_bytes']} sha256={result['sha256']} "
                f"unrealpak_list_exit={result['unrealpak_list_exit']} "
                f"licensed_path_hits={len(result['licensed_path_hits'])}\n"
            )
        out.write(f"coverage_table={coverage_md}\n\n")
        out.write(coverage_md.read_text())

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if all_ok else 10


if __name__ == "__main__":
    sys.exit(main())
