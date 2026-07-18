#!/usr/bin/env bash
set -euo pipefail

RUN_DIR=".control-tower/runs/validate_world_store_layout_20260717T150842Z"
LOG_DIR="${RUN_DIR}/logs"
LOG_FILE="${LOG_DIR}/validation.log"
SUMMARY_JSON="${RUN_DIR}/validation_summary.json"
SUMMARY_TXT="${RUN_DIR}/validation_summary.txt"
WORKSPACE="/home/yashturkar/Workspace/spear"
STORE_LINK="/home/yashturkar/Dataspace/infinigen-worlds/infinigen-worlds"

cd "${WORKSPACE}"
mkdir -p "${LOG_DIR}"

{
  echo "started_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "workspace=${WORKSPACE}"
  echo "store_link=${STORE_LINK}"
  echo "runner=$0"
  echo
  python3 - <<'PY'
import fnmatch
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path

workspace = Path("/home/yashturkar/Workspace/spear")
run_dir = workspace / ".control-tower/runs/validate_world_store_layout_20260717T150842Z"
summary_json = run_dir / "validation_summary.json"
summary_txt = run_dir / "validation_summary.txt"
store_link = Path("/home/yashturkar/Dataspace/infinigen-worlds/infinigen-worlds")
external_expected_prefix = Path("/mnt/share/local/eph/infinigen-worlds")
private_dirs = [
    workspace / "cpp/unreal_projects/SpearSim/Content/CollegeCafeteria",
    workspace / "cpp/unreal_projects/SpearSim/Content/JapaneseOffice",
]

def run(cmd, cwd=workspace):
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return {
        "cmd": cmd,
        "exit": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }

def path_info(path):
    p = Path(path)
    info = {
        "path": str(p),
        "exists_follow": p.exists(),
        "lexists": os.path.lexists(str(p)),
        "is_symlink": p.is_symlink(),
        "readable": os.access(str(p), os.R_OK),
        "writable": os.access(str(p), os.W_OK),
        "executable": os.access(str(p), os.X_OK),
    }
    try:
        st = os.lstat(str(p))
        info.update({
            "lstat_mode": stat.filemode(st.st_mode),
            "uid": st.st_uid,
            "gid": st.st_gid,
        })
    except OSError as exc:
        info["lstat_error"] = str(exc)
    if p.is_symlink():
        try:
            info["link_target"] = os.readlink(str(p))
        except OSError as exc:
            info["readlink_error"] = str(exc)
    try:
        info["realpath"] = str(p.resolve(strict=True))
    except OSError as exc:
        info["realpath_error"] = str(exc)
    return info

def basic_count(path):
    p = Path(path)
    counts = {"entries_maxdepth1": None, "dirs_maxdepth1": None, "files_maxdepth1": None, "error": None}
    try:
        dirs = files = entries = 0
        with os.scandir(str(p)) as it:
            for entry in it:
                entries += 1
                if entry.is_dir(follow_symlinks=False):
                    dirs += 1
                elif entry.is_file(follow_symlinks=False):
                    files += 1
        counts.update({"entries_maxdepth1": entries, "dirs_maxdepth1": dirs, "files_maxdepth1": files})
    except OSError as exc:
        counts["error"] = str(exc)
    return counts

def git_check_ignored(path):
    rel = os.path.relpath(str(path), str(workspace))
    result = run(["git", "check-ignore", "-v", "--", rel])
    return {
        "relative_path": rel,
        "ignored": result["exit"] == 0,
        "check_ignore_output": result["stdout"],
        "exit": result["exit"],
        "stderr": result["stderr"],
    }

def is_under(child, parent):
    try:
        Path(child).resolve(strict=True).relative_to(Path(parent).resolve(strict=True))
        return True
    except Exception:
        return False

ledger_path = workspace / "docs/environment_ledger.json"
ledger = json.loads(ledger_path.read_text())
envs = [env for env in ledger.get("environments", []) if env.get("local_umap_path")]

mount = run(["findmnt", "-T", str(store_link), "-o", "TARGET,SOURCE,FSTYPE,OPTIONS,AVAIL,SIZE,USED", "-n"])
df = run(["df", "-h", str(store_link)])
id_out = run(["id"])
store_ls = run(["ls", "-ld", str(store_link), str(store_link.parent), str(store_link.parent.parent)])

write_probe = {
    "attempted": False,
    "ok": False,
    "path": None,
    "error": None,
}
try:
    real_store = store_link.resolve(strict=True)
    with tempfile.NamedTemporaryFile(prefix=".codex-world-store-probe-", dir=str(real_store), delete=False) as handle:
        write_probe["attempted"] = True
        write_probe["path"] = handle.name
        handle.write(b"probe\n")
        handle.flush()
        os.fsync(handle.fileno())
    Path(write_probe["path"]).unlink()
    write_probe["ok"] = True
except Exception as exc:
    write_probe["error"] = str(exc)
    if write_probe["path"]:
        try:
            Path(write_probe["path"]).unlink()
        except OSError:
            pass

store = path_info(store_link)
store["expected_external_prefix"] = str(external_expected_prefix)
store["realpath_under_expected_prefix"] = bool(store.get("realpath")) and is_under(store["realpath"], external_expected_prefix)
store["basic_count"] = basic_count(store.get("realpath", store_link))

public_maps = []
for env in envs:
    p = workspace / env["local_umap_path"]
    info = path_info(p)
    info.update({
        "alias": env.get("alias"),
        "category": env.get("category"),
        "status": env.get("status"),
        "local_umap_path": env.get("local_umap_path"),
        "realpath_under_store": bool(info.get("realpath")) and is_under(info["realpath"], store.get("realpath", store_link)),
        "parent_realpath": None,
    })
    try:
        info["parent_realpath"] = str(p.parent.resolve(strict=True))
    except OSError as exc:
        info["parent_realpath_error"] = str(exc)
    public_maps.append(info)

private_results = []
for p in private_dirs:
    info = path_info(p)
    info["realpath_under_store"] = bool(info.get("realpath")) and is_under(info["realpath"], store.get("realpath", store_link))
    info["git_ignore"] = git_check_ignored(p)
    info["basic_count"] = basic_count(p)
    private_results.append(info)

ignore_file = (workspace / ".gitignore").read_text().splitlines()
active_package = ledger.get("active_package", {})
active_consistency = {
    "ledger_source_tree_runnable_count": active_package.get("source_tree_runnable_count"),
    "ledger_source_tree_scene_dirs": active_package.get("source_tree_scene_dirs"),
    "ledger_local_umap_count": len(envs),
    "expected_public_umap_count": 7,
    "count_matches_expected": len(envs) == 7 and active_package.get("source_tree_runnable_count") == 7,
}

package_sources = []
for env in envs:
    p = workspace / env["local_umap_path"]
    scene_dir = Path(env["local_umap_path"]).parts
    scene_name = None
    if "Scenes" in scene_dir:
        idx = scene_dir.index("Scenes")
        if idx + 1 < len(scene_dir):
            scene_name = scene_dir[idx + 1]
    package_sources.append({
        "alias": env.get("alias"),
        "scene_dir": scene_name,
        "active_package_scene_dir_listed": scene_name in (active_package.get("source_tree_scene_dirs") or []),
        "exists": p.exists(),
        "is_symlink": p.is_symlink(),
    })

failures = []
warnings = []
if not store.get("exists_follow"):
    failures.append("external store symlink does not resolve")
if not store.get("is_symlink"):
    failures.append("external store root is not a symlink")
if not store.get("realpath_under_expected_prefix"):
    failures.append("external store realpath is outside expected mounted target prefix")
if mount["exit"] != 0:
    failures.append("findmnt failed for external store")
if not write_probe["ok"]:
    failures.append("external store write probe failed")
if len(envs) != 7:
    failures.append(f"ledger local_umap_path count is {len(envs)}, expected 7")
if active_package.get("source_tree_runnable_count") != 7:
    warnings.append("active_package source_tree_runnable_count is not 7")

for item in public_maps:
    if not item["exists_follow"]:
        failures.append(f"{item['alias']} local_umap_path does not resolve")
    if not item["is_symlink"]:
        failures.append(f"{item['alias']} local_umap_path is not a symlink")
    if not item["readable"]:
        failures.append(f"{item['alias']} local_umap_path is not readable")
    if not item["realpath_under_store"]:
        failures.append(f"{item['alias']} realpath is not under external store")

for item in private_results:
    label = Path(item["path"]).name
    if not item["exists_follow"]:
        failures.append(f"private dir {label} does not resolve")
    if not item["is_symlink"]:
        failures.append(f"private dir {label} is not a symlink")
    if not item["readable"]:
        failures.append(f"private dir {label} is not readable")
    if not item["realpath_under_store"]:
        failures.append(f"private dir {label} realpath is not under external store")
    if not item["git_ignore"]["ignored"]:
        failures.append(f"private dir {label} is not ignored by git")

status = "pass" if not failures else "fail"
result = {
    "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "status": status,
    "failures": failures,
    "warnings": warnings,
    "workspace": str(workspace),
    "store": store,
    "mount": mount,
    "df": df,
    "id": id_out,
    "store_ls": store_ls,
    "write_probe": write_probe,
    "public_maps": public_maps,
    "private_dirs": private_results,
    "active_package_source_consistency": active_consistency,
    "package_sources": package_sources,
    "reproducibility": {
        "another_user_can_reproduce": status == "pass",
        "required_layout": f"Provide an equivalent symlink at {store_link} resolving to the external world-store tree, currently {store.get('realpath')}. The project scene .umap symlinks should resolve under that tree.",
        "private_dirs_are_local_ignored": all(item["git_ignore"]["ignored"] for item in private_results),
    },
}
summary_json.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")

lines = [
    f"status={status}",
    f"generated_at_utc={result['generated_at_utc']}",
    f"store_link={store_link}",
    f"store_realpath={store.get('realpath')}",
    f"mount={mount['stdout']}",
    f"df={df['stdout'].splitlines()[-1] if df['stdout'] else ''}",
    f"write_probe_ok={write_probe['ok']}",
    f"public_umap_count={len(envs)}",
    f"active_package_source_tree_runnable_count={active_package.get('source_tree_runnable_count')}",
    "public_maps:",
]
for item in public_maps:
    lines.append(
        f"  - {item['alias']}: exists={item['exists_follow']} symlink={item['is_symlink']} readable={item['readable']} realpath={item.get('realpath')} under_store={item['realpath_under_store']}"
    )
lines.append("private_dirs:")
for item in private_results:
    lines.append(
        f"  - {Path(item['path']).name}: exists={item['exists_follow']} symlink={item['is_symlink']} readable={item['readable']} ignored={item['git_ignore']['ignored']} realpath={item.get('realpath')} entries_maxdepth1={item['basic_count'].get('entries_maxdepth1')}"
    )
if failures:
    lines.append("failures:")
    lines.extend(f"  - {failure}" for failure in failures)
if warnings:
    lines.append("warnings:")
    lines.extend(f"  - {warning}" for warning in warnings)
summary_txt.write_text("\n".join(lines) + "\n")
print("\n".join(lines))
PY
  echo
  echo "finished_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} 2>&1 | tee "${LOG_FILE}"
