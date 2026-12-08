#!/usr/bin/env python3
# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded local acceptance for static CLID export and stereo sequence replay.

Defaults to the five environments with taught routes. --all includes every
registered map and generates routes where necessary. --execute enables runtime
work; an occupied GPU stops the run without touching the other workload.
"""

import argparse
import contextlib
import copy
import datetime
import fcntl
import hashlib
import html
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import yaml

import clid_sim_dataset as dataset


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIRST_SET = HERE/"configs/clid_sim_recorded_christo_2m_first_set.yaml"
FIRST_ENVIRONMENTS = ("sewer", "cyberpunk_market", "museum", "shopping_mall_scene", "home_interior")


def process_identity(pid):
    directory = Path('/proc')/str(pid)
    command = (directory/'cmdline').read_bytes()
    fields = (directory/'stat').read_text().rsplit(')', 1)[1].split()
    return {"start_ticks": fields[19], "command_sha256": hashlib.sha256(command).hexdigest()}


def gpu_blockers(allowed_idle_processes=None):
    command = ["nvidia-smi", "-q", "-x"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=10)
        document = ET.fromstring(result.stdout)
        if not document.findall("gpu"):
            raise ValueError("No GPU ownership information")
        blockers = []
        desktop = {"Xorg", "Xwayland", "gnome-shell", "kwin_wayland", "kwin_x11", "plasmashell",
                   "snapd-desktop-integration"}
        for process in document.findall(".//processes/process_info"):
            name = process.findtext("process_name", "unknown")
            pid = process.findtext("pid", "unknown")
            if allowed_idle_processes and pid in allowed_idle_processes:
                try:
                    if process_identity(pid) == allowed_idle_processes[pid]:
                        continue
                except OSError:
                    pass
            if Path(name).name not in desktop:
                blockers.append(f'{pid}, {name}')
        processes = subprocess.run(["ps", "-eo", "pid=,comm="], capture_output=True,
                                   text=True, check=True, timeout=10)
        blockers.extend(line.strip() for line in processes.stdout.splitlines()
                        if any(name in line for name in ("UnrealEditor", "SpearSim")))
    except (OSError, subprocess.SubprocessError, ET.ParseError, ValueError) as exc:
        return [f"GPU ownership could not be checked: {exc}"]
    else:
        return blockers


class RuntimeBlocked(RuntimeError):
    pass


@contextlib.contextmanager
def runtime_slot(allowed_idle_processes=None):
    with open("/tmp/spear-clid-runtime.lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeBlocked("Another SPEAR validation owns the runtime lock") from exc
        try:
            blockers = gpu_blockers(allowed_idle_processes) if allowed_idle_processes else gpu_blockers()
            if blockers:
                raise RuntimeBlocked("GPU occupied; preserved workload: " + "; ".join(blockers))
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def acceptance_config(environment, route, output):
    value = yaml.safe_load(FIRST_SET.read_text())
    value = copy.deepcopy(value)
    value["collection_id"] = f"accept-{environment}"
    value["output_root"] = str(output/"captures")
    value["environments"] = {environment: 1}
    source = value["pose_source"]
    source["paths"] = {environment: [str(route)]}
    source["selection"]["target_per_environment"] = {environment: 1}
    source["runtime_gate_names"] = ["floor_support", "expected_camera_height",
                                    "rig_collision_clearance", "left_near_plane",
                                    "right_near_plane", "segment_wall_intersection"]
    value["capture"].update(quality_profile="production", integration_samples=8,
                            render_scale=2, environment_batch_size=1)
    value["assessment"]["enabled"] = False
    value["wandb"]["mode"] = "disabled"
    value["guards"].update(minimum_free_bytes=10*1024**3, maximum_run_bytes=4*1024**3,
                           scene_deadline_seconds=600, batch_deadline_seconds=600)
    return value


def write_report(output, report):
    print(f"Writing acceptance report: {output/'report.json'}", flush=True)
    dataset._atomic_json(output/"report.json", report)
    rows = []
    for record in report["environments"]:
        name = html.escape(record["environment"])
        state = html.escape(record["state"])
        details = html.escape(record.get("detail", ""))
        link = html.escape(record["environment"], quote=True)
        rows.append(f'<tr data-state="{state}"><td>{name}</td><td><span class="{state}">{state}</span></td>'
                    f'<td>{details}</td><td><a href="{link}/">Files and logs ↗</a></td></tr>')
    page = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Spear · CLID collection acceptance</title><style>
:root{color-scheme:dark;font:16px/1.6 system-ui;background:#111923;color:#e3edf6}body{max-width:1180px;margin:60px auto;padding:0 28px}
small{color:#72dbc7;text-transform:uppercase;letter-spacing:.12em}h1{font-size:40px;line-height:1.2;margin:14px 0}p{color:#aebfce;max-width:850px}
section{background:#192532;border:1px solid #304152;border-radius:14px;padding:24px;margin:28px 0}table{width:100%;border-collapse:collapse}
th{text-align:left;color:#91a4b7;font-size:12px;text-transform:uppercase;letter-spacing:.08em}td,th{padding:16px 12px;border-bottom:1px solid #304152}
a{color:#86dacf}input,select{background:#111923;color:#e3edf6;border:1px solid #405567;border-radius:7px;padding:10px;margin:0 12px 12px 0}
.passed{color:#82e3b1}.failed,.blocked{color:#ffb896}.planned{color:#9dbbff}.running{color:#f1ce85}footer{color:#8fa3b5;font-size:13px}</style>
<small>Spear / simulator verification</small><h1>CLID collection acceptance</h1>
<p>One full static stereo sweep and ten moving stereo frames per environment. Source-editor validation uses fresh local outputs.
Results distinguish planned, blocked, failed, and passed checks.</p><section><input id="search" placeholder="Filter environments" aria-label="Filter environments">
<select id="state" aria-label="Filter status"><option value="">All states</option><option>planned</option><option>running</option><option>blocked</option><option>failed</option><option>passed</option></select>
<table><thead><tr><th>Environment</th><th>Status</th><th>Evidence</th><th>Artifacts</th></tr></thead><tbody>'''
    page += "".join(rows) + "</tbody></table></section>"
    if report.get("existing_data_examples"):
        page += '''<section><small>Existing-data compatibility checks</small><h2>Real saved pixels, new CLID exports</h2>
<p>These examples verify the new export and consumer paths using earlier captures. They do not represent fresh simulator acceptance.</p>
<p><a href="compatibility-example.json">Static: one scene / 55 stereo pairs</a> ·
<a href="existing-sequence-example/synthetic_profile_audit.json">Sequence: two frames / ten MCAP topics</a> ·
<a href="existing-sequence-example/stereo_preview.mp4">Sequence video</a></p>
<img src="existing-static-preview.jpg" style="max-width:100%;border-radius:8px" alt="Existing static stereo preview">
<p>Static stereo display: 50% light, 4 ms; fixed white level 65535 and gamma 1/2.2. Display exposure is independent of the saved RAW values.</p></section>'''
    page += '''<p>Static schedule: 1920 × 1200 uint16 RGGB, 11 light levels, five exposures (1–16 ms), 12 dB;
8 integration samples, 2× render scale. Sequence: 10 Hz trajectory time, 4 ms, 50% light; scene animation frozen.
These are synthetic pixels. Display previews use an independent gamma exposure and do not establish hardware radiometric accuracy.</p>
<footer><a href="report.json">Machine-readable evidence</a> · <a href="/">Refresh results</a></footer>
<script>function filter(){const q=document.querySelector('#search').value.toLowerCase(),s=document.querySelector('#state').value;
document.querySelectorAll('tbody tr').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q)||(s&&r.dataset.state!==s));}
document.querySelector('#search').addEventListener('input',filter);document.querySelector('#state').addEventListener('change',filter);</script></html>'''
    (output/"index.html").write_text(page)


def run_command(command, log, timeout=600):
    print("Running: " + " ".join(map(str, command)), flush=True)
    print(f"Writing log: {log}", flush=True)
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(REPO/"python") + os.pathsep + environment.get("PYTHONPATH", "")
    environment["PYTHONUNBUFFERED"] = "1"
    with log.open("w") as stream:
        process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
                                   cwd=REPO, env=environment, start_new_session=True)
        try:
            status = process.wait(timeout=timeout)
        except BaseException:
            terminate_group(process)
            raise
        terminate_group(process)
    if status:
        raise RuntimeError(f"Command exited {status}; see {log}")
    text = log.read_text(errors='replace')
    if any(marker in text for marker in ('Unhandled Exception: SIGSEGV', 'LogCore: Fatal error!',
                                         'Engine crash handling finished')):
        raise RuntimeError(f"Native engine crashed despite client exit 0; see {log}")


def terminate_group(process):
    """Stop only the session created for this command, including orphan children."""
    for action in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, action)
        except ProcessLookupError:
            process.wait()
            return
        deadline = time.monotonic() + (0.0 if action == signal.SIGKILL else 2.0)
        while time.monotonic() < deadline:
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                process.wait()
                return
            time.sleep(0.05)
    process.wait()


def payload_hashes(root):
    return {str(path.relative_to(root)): dataset.sha256_file(path) for path in root.rglob("*.npy")}


def movement(positions, quaternions):
    import numpy as np
    distance = sum(float(np.linalg.norm(np.asarray(b) - np.asarray(a)))
                   for a, b in zip(positions, positions[1:]))
    angle = sum(math.degrees(2.0*math.acos(min(1.0, abs(float(np.dot(a, b))))))
                for a, b in zip(quaternions, quaternions[1:]))
    return {"translation_m": distance, "rotation_degrees": angle}


def moving_route(source, destination, minimum_source_time=None):
    """Copy a moving 10 Hz interval; preserve source hash and original time offset."""
    import path_recording
    import stereo_sequence_io as sequence
    source, destination = Path(source), Path(destination)
    if destination.exists():
        raise ValueError(f"Moving-route output exists: {destination}")
    document = path_recording.read_recorded_path(str(source))
    samples = sequence.sample_teach_path(document, 10.0)
    original_start = float(document['samples'][0]['time_seconds'])
    first_time = max(0.0, float(minimum_source_time or original_start) - original_start)
    transformed = [sequence.ros_rig_pose(sample['pose']) for sample in samples]
    for start in range(max(0, len(samples) - 9)):
        if samples[start]['time_seconds'] + 1.e-8 < first_time:
            continue
        window = transformed[start:start + 10]
        if len(window) != 10:
            continue
        initial = movement([value[0] for value in window[:2]],
                           [value[1].as_quat() for value in window[:2]])
        total = movement([value[0] for value in window], [value[1].as_quat() for value in window])
        if ((initial['translation_m'] < 0.001 and initial['rotation_degrees'] < 0.1)
                or (total['translation_m'] < 0.01 and total['rotation_degrees'] < 1.0)):
            continue
        selected = samples[start:start + 10]
        derived = copy.deepcopy(document)
        derived['generator'] = {
            'name': 'spear.acceptance_motion_excerpt.v1', 'source_path': str(source.resolve()),
            'source_sha256': dataset.sha256_file(source),
            'source_start_time_seconds': original_start + selected[0]['time_seconds'],
            'source_end_time_seconds': original_start + selected[-1]['time_seconds'],
            'sampling_hz': 10.0, 'motion': total}
        derived['samples'] = [{
            'index': index, 'time_seconds': round(sample['time_seconds'] - selected[0]['time_seconds'], 9),
            'camera': {'camera_location': {key.upper(): value for key, value in sample['pose']['location'].items()},
                       'camera_rotation': {key.title(): value for key, value in sample['pose']['rotation'].items()}},
            'annotations': {}}
            for index, sample in enumerate(selected)]
        derived['manual_poses'] = {'enabled': False, 'count': 0}
        path_recording.finalize_recorded_path_document(derived)
        path_recording.validate_recorded_path(derived)
        print(f"Writing moving route: {destination}", flush=True)
        path_recording.write_recorded_path_document(str(destination), derived)
        return derived['generator']
    raise ValueError('No ten-frame moving interval remains after the accepted static pose; teach or generate a route')


def verify_results(static_root, sequence_root):
    static = json.loads((static_root/dataset.MANIFEST_NAME).read_text())
    sequence = json.loads((sequence_root/"manifest.json").read_text())
    if len(static["scenes"]) != 1:
        raise ValueError("Acceptance requires exactly one static scene")
    if sequence.get("requested_frames") != 10 or len(sequence.get("frames", [])) != 10:
        raise ValueError("Acceptance requires exactly ten sequence frames; use a longer route")
    motion = movement([entry['ground_truth']['position'] for entry in sequence['frames']],
                      [entry['ground_truth']['quaternion_xyzw'] for entry in sequence['frames']])
    if motion['translation_m'] < 0.01 and motion['rotation_degrees'] < 1.0:
        raise ValueError('Sequence contains no meaningful camera motion')
    return motion


def run(output, environments, execute=False, clid_repo=None, allowed_idle_gpu_pids=(),
        proposal_distance_m=None):
    output = Path(output).expanduser().resolve()
    if output == Path("/mnt/share/nas") or Path("/mnt/share/nas") in output.parents:
        raise ValueError("Use a fresh local acceptance directory")
    if output.exists():
        raise ValueError("Acceptance output exists; choose a fresh directory")
    unknown = set(environments) - set(dataset.ENVIRONMENTS)
    if unknown:
        raise ValueError(f"Unknown environments: {sorted(unknown)}")
    if proposal_distance_m is not None and (not math.isfinite(proposal_distance_m) or proposal_distance_m <= 0):
        raise ValueError('proposal-distance-m must be finite and positive')
    allowed_idle_processes = {str(pid): process_identity(pid) for pid in allowed_idle_gpu_pids}
    output.mkdir(parents=True)
    clid_repo = Path(clid_repo or "/home/yashturkar/Workspace/clid-dataset").resolve()
    base = yaml.safe_load(FIRST_SET.read_text())
    report = {"created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "root": str(output), "environments": [],
              "allowed_idle_gpu_processes": allowed_idle_processes}
    for name in environments:
        directory = output/name
        directory.mkdir()
        paths = base["pose_source"]["paths"].get(name, [])
        route = next((Path(p) for p in paths if Path(p).is_file()), directory/"generated-route.json")
        config = acceptance_config(name, route, output)
        if proposal_distance_m is not None:
            config['pose_source']['candidate_triggers']['distance_m'] = float(proposal_distance_m)
        config_path = directory/"collection.yaml"
        config_path.write_text(yaml.safe_dump(config, sort_keys=False))
        row = {"environment": name, "map_path": dataset.ENVIRONMENTS[name]["map_path"],
               "state": "planned", "route": str(route), "configuration": str(config_path)}
        report["environments"].append(row)
    write_report(output, report)
    if not execute:
        return report
    for row in report["environments"]:
        name = row["environment"]
        directory = output/name
        route = Path(row["route"])
        commands = []
        if not route.exists():
            commands.append(([sys.executable, str(HERE/"generate_camera_route.py"), name,
                              "--path-file", str(route)], directory/"route.log"))
        config_path = row["configuration"]
        static_root = output/"captures"/"runs"/f"accept-{name}"
        sequence_route = directory/'moving-route.json'
        commands.extend([
            ([sys.executable, str(HERE/"clid_sim_collect.py"), "run", "--config", config_path], directory/"static.log"),
            ([sys.executable, str(HERE/"clid_sim_collect.py"), "resume", "--config", config_path], directory/"static-resume.log"),
            ([sys.executable, str(HERE/"clid_sim_export.py"), "--input", str(static_root), "--output",
              str(directory/"clid"), "--clid-repo", str(clid_repo)], directory/"export.log"),
            ([sys.executable, str(HERE/"render_stereo_sequence.py"), "--path-file", str(sequence_route), "--output-dir",
              str(directory/"sequence"), "--max-frames", "10", "--matched-beacon", "--texture-ready"], directory/"sequence.log"),
            ([sys.executable, str(HERE/"render_stereo_sequence.py"), "--path-file", str(sequence_route), "--output-dir",
              str(directory/"sequence"), "--max-frames", "10", "--matched-beacon", "--texture-ready", "--resume"], directory/"sequence-resume.log"),
            ([sys.executable, str(clid_repo/"scripts/sequence-audit.py"), str(directory/"sequence"),
              "--profile", "synthetic"], directory/"sequence-audit.log")])
        try:
            for command, log in commands:
                if log.name == 'sequence.log':
                    static_manifest = json.loads((static_root/dataset.MANIFEST_NAME).read_text())
                    scene = static_root/static_manifest['scenes'][0]['path']/dataset.SCENE_MANIFEST_NAME
                    anchor = json.loads(scene.read_text()).get('pose_provenance', {}).get('source_time_seconds')
                    row['sequence_route'] = str(sequence_route)
                    row['source_motion'] = moving_route(route, sequence_route, anchor)
                row.update(state="running", detail=f"Executing {log.name}; inspect the stage log for progress")
                write_report(output, report)
                resume_root = None
                if log.name == "static-resume.log":
                    resume_root = static_root
                elif log.name == "sequence-resume.log":
                    resume_root = directory/"sequence"
                before = payload_hashes(resume_root) if resume_root else None
                with runtime_slot(allowed_idle_processes):
                    run_command(command, log)
                if resume_root and payload_hashes(resume_root) != before:
                    raise ValueError(f"Resume changed completed payloads: {resume_root}")
            row['observed_motion'] = verify_results(static_root, directory/"sequence")
            row.update(state="passed", detail="Static capture/resume/export and sequence replay/resume/CLID audit passed")
        except RuntimeBlocked as exc:
            row.update(state="blocked", detail=str(exc))
            break
        except Exception as exc:
            row.update(state="failed", detail=str(exc))
        finally:
            write_report(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--environments", nargs="+")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--clid-repo")
    parser.add_argument("--allow-idle-gpu-pid", type=int, action="append", default=[])
    parser.add_argument("--proposal-distance-m", type=float)
    args = parser.parse_args(argv)
    if args.all and args.environments:
        raise ValueError("Choose --all or --environments")
    environments = sorted(dataset.ENVIRONMENTS) if args.all else args.environments or FIRST_ENVIRONMENTS
    report = run(args.output_dir, environments, args.execute, args.clid_repo,
                 args.allow_idle_gpu_pid, args.proposal_distance_m)
    return int(any(row["state"] in ("failed", "blocked") for row in report["environments"]))


if __name__ == "__main__":
    raise SystemExit(main())
