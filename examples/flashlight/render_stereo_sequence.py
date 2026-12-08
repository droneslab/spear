"""Replay a taught path as calibrated stereo RAW, ROS2 MCAP, and a preview video.

Scene animation is paused during offline replay. Dataset time follows the
taught camera trajectory, not the wall-clock duration of rendering/warm-up.
This is a Lumen sequence, not static-sweep convergence acceptance or native RAW.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import cv2
import numpy as np
import spear

import render_recorded_path as replay
import render_lumen_raw_path as lumen
import render_sewer_static_stereo_raw as static
from stereo_capture_session import StereoCaptureSession
import sewer_stereo_raw as stereo
import stereo_sequence_io as sequence
from capture_texture_readiness import CaptureTextureReadiness
from sequence_sampling import capture_mean
from static_render_settings import StaticRenderSettings
from verified_array_io import load_verified_npy


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--path-file', required=True)
    p.add_argument('--output-dir', required=True)
    p.add_argument('--resume', action='store_true')
    p.add_argument('--rig-dir', default=static.DEFAULT_RIG)
    p.add_argument('--user-config', action='append')
    p.add_argument('--fps', type=float, default=10.)
    p.add_argument('--exposure-us', type=int, default=4000)
    p.add_argument('--startup-frames', type=int, default=90)
    p.add_argument('--main-view-warmup-frames', type=int, default=30)
    p.add_argument('--settle-captures', type=int, default=6)
    p.add_argument('--integration-samples',type=int,default=1,
        help='1..16 fixed-pose scene-linear samples; >1 stores a declared renderer mean, not an untouched readback')
    p.add_argument('--render-scale',type=int,choices=(1,2),default=1,help='2 renders four subpixels per output pixel with linear area filtering')
    p.add_argument('--overscan', type=float, default=1.12)
    p.add_argument('--max-frames', type=int, help='Explicit diagnostic truncation; recorded in manifest')
    p.add_argument('--sewer-decal-fallback', action='store_true')
    p.add_argument('--matched-beacon', action='store_true')
    p.add_argument('--beacon-power-curve', help='Explicit power response JSON; embedded in capture evidence')
    p.add_argument('--matched-beacon-asset', help='Explicit supported IES asset for --matched-beacon')
    p.add_argument('--texture-ready', action='store_true',
        help='Source editor: finish texture compilation, prevent placeholders and request full used mips')
    a = p.parse_args(argv)
    if not 1 <= a.integration_samples <= 16:p.error('integration-samples must be 1..16')
    if not a.user_config:
        a.user_config = [str(Path(__file__).resolve().parents[2] / 'editor/sewer_source_editor_config.yaml')]
    if not math.isfinite(a.fps) or a.fps <= 0 or a.fps > 1000:
        p.error('fps must be finite and in (0,1000]')
    if a.exposure_us <= 0 or min(a.startup_frames, a.main_view_warmup_frames, a.settle_captures) < 1:
        p.error('Exposure and warm-up counts must be positive')
    if a.max_frames is not None and a.max_frames < 1:
        p.error('max-frames must be positive')
    return a


def write_json(path, data):
    path = Path(path)
    payload = json.dumps(replay.orbit_collection.to_json_metadata_value(data),
                         sort_keys=True, indent=2, allow_nan=False) + '\n'
    descriptor, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)


@contextlib.contextmanager
def sequence_lock(root):
    with (root/'.capture.lock').open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f'Sequence is already being written: {root}') from exc
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def canonical_sha256(value):
    payload = json.dumps(replay.orbit_collection.to_json_metadata_value(value),
                         sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def capture_identity(args, calibration, dependencies, implementation, power_response):
    settings = {key: value for key, value in vars(args).items()
                if key not in ('resume', 'output_dir', 'path_file', 'rig_dir',
                               'capture_binary', 'user_config', 'beacon_power_curve')}
    return dict(contract='spear.stereo_sequence_checkpoint.v1',
        source_path_sha256=stereo.sha256_file(args.path_file),
        calibration_sha256=calibration['source_sha256'], settings=settings,
        user_config_sha256=[stereo.sha256_file(path) for path in args.user_config],
        power_response=power_response,
        renderer_source_sha256=canonical_sha256(dict(dependencies=dependencies,
                                                    implementation=implementation)))


def artifact_path(root, relative):
    path = Path(relative)
    if path.is_absolute() or not path.parts or any(part in ('.', '..') for part in path.parts):
        raise ValueError(f'Invalid sequence artifact path: {relative}')
    candidate = root/path
    if not candidate.resolve().is_relative_to(root) or any(
            parent.is_symlink() for parent in (candidate, *candidate.parents) if parent != root.parent):
        raise ValueError(f'Sequence artifact escapes root or is symlinked: {candidate}')
    if not candidate.is_file():
        raise ValueError(f'Missing sequence artifact: {candidate}')
    return candidate


def frame_sha256(entry):
    return canonical_sha256({key: value for key, value in entry.items()
                             if key not in ('checkpoint_sha256', 'stamp_ns', 'ground_truth')})


def verify_saved_frames(root, manifest, samples, calibration, warps):
    """Verify the completed prefix without trusting filenames or decoded NPY bytes."""
    for name in ('frames', 'previews'):
        directory = root/name
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f'Invalid sequence artifact directory: {directory}')
    source = root/'source_path.json'
    rig = root/'calibration/rig.json'
    for path, expected in ((source, manifest['source_path_sha256']),
                           (rig, calibration['source_sha256'])):
        actual = artifact_path(root, str(path.relative_to(root)))
        if stereo.sha256_file(actual) != expected:
            raise ValueError(f'Sequence input hash mismatch: {actual}')
    frames = manifest['frames']
    if len(frames) > len(samples):
        raise ValueError(f'Too many saved frames: {root / "manifest.json"}')
    for index, entry in enumerate(frames):
        location = root/'frames'/f'{index:06d}'
        sample = samples[index]
        if (entry.get('index') != index or entry.get('requested_pose') != sample['pose']
                or entry.get('time_seconds') != sample['time_seconds']):
            raise ValueError(f'Saved trajectory mismatch: {location}')
        if ('checkpoint_sha256' in entry
                and entry['checkpoint_sha256'] != frame_sha256(entry)):
            raise ValueError(f'Saved frame checkpoint mismatch: {location}')
        for eye in ('left', 'right'):
            arrays = {}
            for kind in ('renderer', 'linear', 'raw'):
                description = entry['eyes'][eye][kind]
                expected = f'frames/{index:06d}_{eye}_{kind}.npy'
                if description['path'] != expected:
                    raise ValueError(f'Unexpected sequence artifact path: {description["path"]}')
                path = artifact_path(root, expected)
                try:
                    arrays[kind] = load_verified_npy(path, description['sha256'])
                except (OSError, ValueError) as exc:
                    raise ValueError(f'Invalid sequence artifact: {path}: {exc}') from exc
            renderer, linear, raw = (arrays[key] for key in ('renderer', 'linear', 'raw'))
            if (renderer.dtype != np.dtype('<f2') or linear.dtype != np.dtype('<f2')
                    or raw.dtype != np.dtype('<u2') or not np.isfinite(renderer).all()):
                raise ValueError(f'Invalid saved array dtype or values: {location}_{eye}')
            try:
                derived = stereo.warp_linear_rgb(renderer, warps[eye]).astype('<f2')
                if not np.array_equal(derived, linear):
                    raise ValueError('linear parent differs from renderer')
                if not np.array_equal(stereo.rggb_from_linear(linear, manifest['exposure_us']), raw):
                    raise ValueError('RAW differs from linear parent')
            except ValueError as exc:
                raise ValueError(f'Invalid saved pixel derivation: {location}_{eye}: {exc}') from exc
        preview = artifact_path(root, f'previews/{index:06d}.png')
        if entry.get('preview', {}).get('sha256') is not None:
            if stereo.sha256_file(preview) != entry['preview']['sha256']:
                raise ValueError(f'Sequence preview hash mismatch: {preview}')
    return len(frames)


def archive_artifacts(root, paths, label, manifest):
    present = [path for path in paths if path.exists() or path.is_symlink()]
    if not present:
        return
    if (root/'interrupted_artifacts').is_symlink():
        raise ValueError(f'Symlinked sequence recovery directory: {root / "interrupted_artifacts"}')
    archive = root/'interrupted_artifacts'/uuid.uuid4().hex
    archive.mkdir(parents=True)
    records = []
    for path in present:
        if path.is_symlink():
            raise ValueError(f'Refusing to archive symlinked artifact: {path}')
        destination = archive/path.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        path.rename(destination)
        records.append(str(destination.relative_to(root)))
    manifest.setdefault('recovery_history', []).append(dict(kind=label, artifacts=records))
    write_json(root/'manifest.json', manifest)


def verify_export(root, manifest):
    exported = manifest.get('export', {})
    if exported.get('state') != 'complete' or not exported.get('artifacts'):
        raise ValueError(f'Completed sequence has no verified export checkpoint: {root}')
    for record in exported['artifacts']:
        path = artifact_path(root, record['path'])
        if stereo.sha256_file(path) != record['sha256']:
            raise ValueError(f'Sequence export hash mismatch: {path}')


def export_saved_frames(root, manifest, samples, calibration):
    """Rebuild derived exports from verified pixels; preserve interrupted exports."""
    archive_artifacts(root, [root/name for name in (
        'bag', 'stereo_preview.mp4', 'preview.ffconcat', 'video-encode.log', 'audit.json')],
        'export', manifest)
    manifest['export'] = dict(state='in_progress')
    write_json(root/'manifest.json', manifest)
    poses = []
    for entry in manifest['frames']:
        actual = entry['runtime']['actual_eye_transforms']['left']
        poses.append(dict(location=actual['location']['actual'], rotation=actual['rotation']['actual']))
    times = [sample['time_seconds'] for sample in samples]
    kinematics = sequence.trajectory_kinematics(poses, times)
    with sequence.StereoBagWriter(root/'bag', calibration, manifest['exposure_us'],
            manifest['beacon_percent'], gain_db=manifest.get('gain_db', stereo.GAIN_DB),
            intensity_cd=manifest['intensity_cd'], power_response=manifest.get('power_response')) as bag:
        for entry, frame in zip(manifest['frames'], kinematics):
            raw = {eye: load_verified_npy(artifact_path(root, entry['eyes'][eye]['raw']['path']),
                       entry['eyes'][eye]['raw']['sha256']) for eye in ('left', 'right')}
            stamp = manifest['start_stamp_ns'] + round(entry['time_seconds']*1.e9)
            entry['stamp_ns'], entry['ground_truth'] = stamp, frame
            bag.write_frame(stamp, raw, frame, dict(frame=entry['index'],
                transaction_identity=entry['runtime']['transaction_identity'],
                capture_session_id=entry.get('capture_session_id', 'legacy')))
    write_video(root, times, manifest['arguments']['fps'])
    write_json(root/'manifest.json', manifest)
    from inspect_stereo_sequence import audit_sequence
    write_json(root/'audit.json', audit_sequence(root, allow_in_progress=True))
    paths = sorted(path for path in (root/'bag').rglob('*') if path.is_file())
    paths += [root/'stereo_preview.mp4', root/'audit.json']
    manifest['export'] = dict(state='complete', artifacts=[dict(
        path=str(path.relative_to(root)), sha256=stereo.sha256_file(path)) for path in paths])
    manifest['status'] = 'complete'
    manifest.pop('error', None)
    write_json(root/'manifest.json', manifest)


def preview_rgb(raw):
    rgb = cv2.cvtColor(raw, cv2.COLOR_BayerRGGB2RGB).astype(np.float32) / 65535.
    return np.rint(np.clip(rgb, 0, 1)**(1/2.2)*255).astype(np.uint8)


def write_video(root, times, fps):
    """VFR preview with taught timing, quantized to 1 ms by video time base."""
    import imageio_ffmpeg
    lines = ['ffconcat version 1.0']
    # Keep an exact final-pose sample even if it is less than a millisecond
    # after the regular grid. Only display timing is quantized; bag time is not.
    video_times = [round(float(times[0]), 3)]
    for t in times[1:]:
        video_times.append(max(round(float(t), 3), video_times[-1] + .001))
    durations = np.diff(video_times).tolist() + [1. / fps]
    for index, duration in enumerate(durations):
        lines += [f"file 'previews/{index:06d}.png'", 'option framerate 1000', f'duration {duration:.9f}']
    # Concat requires a terminal packet for the final frame's duration.
    lines += [f"file 'previews/{len(times)-1:06d}.png'", 'option framerate 1000']
    (root / 'preview.ffconcat').write_text('\n'.join(lines) + '\n')
    with (root / 'video-encode.log').open('w') as log:
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-n', '-f', 'concat',
            '-safe', '0', '-i', str(root / 'preview.ffconcat'), '-vsync', 'vfr',
            '-enc_time_base', '1:1000', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart', str(root / 'stereo_preview.mp4')],
            check=True, stdout=log, stderr=subprocess.STDOUT)


def run(args):
    output = sequence.local_output(args.output_dir)
    resume = getattr(args, 'resume', False)
    if output.exists() and not resume:
        raise ValueError('Use a fresh output directory or --resume; no overwrite')
    if resume and not output.is_dir():
        raise ValueError(f'Cannot resume missing sequence: {output}')
    document = json.loads(Path(args.path_file).read_text())
    replay.path_recording.validate_recorded_path(document)
    samples = sequence.sample_teach_path(document, args.fps)
    total = len(samples)
    if args.max_frames:
        samples = samples[:args.max_frames]
    calibration = stereo.load_calibration(args.rig_dir)
    warps = {e: stereo.lens_warp(calibration['cameras']['flir_' + e], args.overscan,
                               args.render_scale) for e in ('left', 'right')}
    width, height = max(w['width'] for w in warps.values()), max(w['height'] for w in warps.values())
    common = ['--path-file', args.path_file, '--output-dir', str(output), '--width', str(width),
        '--height', str(height), '--fps', str(args.fps), '--camera-hfov', '63',
        '--square-pixel-preserve-hfov', '--rgb-capture-source', 'viewport', '--enable-render-history',
        '--enable-auto-exposure', '--live-lighting-mode', 'realistic', '--enable-flashlight',
        '--flashlight-profile', 'beacon_physical_60', '--intensity', '1700', '--scene-light-intensity-scale', '.1']
    for path in args.user_config:
        common += ['--user-config', path]
    controls = replay.parse_args(common)
    controls.render_scale = args.render_scale
    controls.matched_beacon = args.matched_beacon
    controls.beacon_power_curve = args.beacon_power_curve
    controls.matched_beacon_asset = args.matched_beacon_asset
    power_response = stereo.beacon_power_response.load(args.beacon_power_curve) if args.beacon_power_curve else None
    config = replay.build_config(controls, document, width, height,
        2000 + 8*(args.startup_frames + len(samples)*(args.main_view_warmup_frames + args.settle_captures)))
    args.capture_binary = config.SPEAR.INSTANCE.EDITOR_EXECUTABLE
    dependencies = static._render_dependencies(args)
    implementation = {str(path): stereo.sha256_file(path)
                      for path in sorted(Path(__file__).parent.glob('*.py'))}
    identity = capture_identity(args, calibration, dependencies, implementation, power_response)
    if not output.exists():
        output.mkdir(parents=True)
    with sequence_lock(output):
        if resume:
            manifest_path = output/'manifest.json'
            try:
                manifest = json.loads(manifest_path.read_text())
            except (OSError, ValueError) as exc:
                raise ValueError(f'Cannot read sequence checkpoint: {manifest_path}') from exc
            if manifest.get('capture_identity') != identity:
                raise ValueError(f'Resume input/settings/calibration/source identity mismatch: {manifest_path}')
            if (manifest.get('contract') != 'spear.stereo_sequence.v1'
                    or manifest.get('requested_frames') != len(samples)
                    or manifest.get('source_frame_count') != total):
                raise ValueError(f'Resume trajectory contract mismatch: {manifest_path}')
            verify_saved_frames(output, manifest, samples, calibration, warps)
            if manifest.get('status') == 'complete':
                verify_export(output, manifest)
                return output
        else:
            for name in ('calibration', 'frames', 'previews'):
                (output/name).mkdir()
            shutil.copy2(Path(args.rig_dir)/'calibration/rig.json', output/'calibration/rig.json')
            shutil.copy2(args.path_file, output/'source_path.json')
            manifest = dict(contract='spear.stereo_sequence.v1', status='in_progress',
                arguments=vars(args).copy(), source_path_sha256=identity['source_path_sha256'],
                capture_identity=identity, calibration=calibration, source_frame_count=total,
                requested_frames=len(samples), diagnostic_truncation=len(samples) != total,
                exposure_us=args.exposure_us, gain_db=stereo.GAIN_DB, beacon_percent=50,
                intensity_cd=stereo.beacon_power_response.intensity(50, power_response),
                power_response=power_response, start_stamp_ns=time.time_ns(),
                render_dependencies_sha256=dependencies, implementation_sha256=implementation,
                clock='Taught trajectory time; world animation paused within each offline capture session',
                limitations=['Synthetic RGGB, not native FLIR sensor output',
                    ('Matched radial beam fitted from supplied wall captures; sensor response and absolute hardware radiometry remain uncertified'
                     if args.matched_beacon else 'Original beam profile; hardware beam/sensor radiometry uncertified'),
                    'Lumen lighting history and stochastic rendering remain present',
                    'Not static-sweep convergence acceptance; no zero-beacon differencing claim',
                    'Video is a gamma 1/2.2 display derivative; no per-frame normalization'],
                frames=[], capture_sessions=[])
            if args.integration_samples > 1:
                manifest['limitations'].append('Renderer arrays are fixed-pose sample means, not untouched RHI originals; constituents hashed but not retained')
            write_json(output/'manifest.json', manifest)
        count = len(manifest['frames'])
        referenced = {description['path'] for entry in manifest['frames']
                      for eye in entry['eyes'].values() for description in eye.values()}
        referenced.update(f'previews/{i:06d}.png' for i in range(count))
        orphaned = [path for name in ('frames', 'previews') for path in (output/name).iterdir()
                    if str(path.relative_to(output)) not in referenced]
        archive_artifacts(output, orphaned, 'uncommitted_frame', manifest)
        manifest['status'] = 'in_progress'
        manifest.pop('error', None)
        write_json(output/'manifest.json', manifest)
        try:
            if count < len(samples):
                _capture_remaining(args, output, manifest, samples, calibration, config, controls)
            verify_saved_frames(output, manifest, samples, calibration, warps)
            export_saved_frames(output, manifest, samples, calibration)
        except BaseException as exc:
            manifest['status'], manifest['error'] = 'failed', repr(exc)
            write_json(output/'manifest.json', manifest)
            raise
    return output


def _capture_remaining(args, output, manifest, samples, calibration, config, controls):
    start = len(manifest['frames'])
    session_id = uuid.uuid4().hex
    capture_session = dict(id=session_id, first_frame=start, completed_frames=0,
        world_animation='Paused within this session; engine animation/history may reset after resume')
    manifest.setdefault('capture_sessions', []).append(capture_session)
    if start:
        limitation = 'Resumed capture uses a new engine session; identical world animation/history across sessions is not asserted'
        if limitation not in manifest['limitations']:
            manifest['limitations'].append(limitation)
    write_json(output/'manifest.json', manifest)
    instance, session, textures, sampling_settings = None, None, None, None
    try:
        spear.configure_system(config=config)
        instance = spear.Instance(config=config)
        game = instance.get_game()
        with instance.begin_frame():
            pc = replay.flashlight_live.get_player_controller(game)
            manifest['main_view_controls'] = replay.flashlight_live.apply_live_runtime_render_config(game, pc, controls)
            manifest['scene_lights'] = replay.flashlight_live.scale_scene_light_intensities(game, .1)
            if args.sewer_decal_fallback:
                manifest['decal_fallback'] = lumen.apply_sewer_decal_fallback(game)
        with instance.end_frame(single_step=True):
            pass
        if args.texture_ready:
            textures = CaptureTextureReadiness(instance, game)
            textures.apply()
        if args.render_scale > 1:
            sampling_settings = StaticRenderSettings(instance, game, {'r.Shadow.Virtual.MaxPhysicalPages': 8192})
            manifest['sampling_settings'] = sampling_settings.apply()
        first_pose = samples[start]['pose']
        session = StereoCaptureSession(instance, game, calibration, controls, args.overscan)
        session.open(first_pose)
        if textures is not None:
            manifest['texture_readiness'] = textures.prepare(session, first_pose)
        session.warmup(first_pose, args.startup_frames)
        first = dict(first_pose, id='sequence')
        for _ in range(args.startup_frames):
            session.capture(first, 50, require_paused=False)
        session.set_paused(True)
        for index in range(start, len(samples)):
            sample = samples[index]
            print(f'Stereo sequence frame {index + 1}/{len(samples)}', flush=True)
            session.warmup(sample['pose'], args.main_view_warmup_frames)
            for _ in range(args.settle_captures):
                linear, record, original = session.capture(dict(sample['pose'], id='sequence'), 50)
            sampling = None
            if args.integration_samples > 1:
                linear, record, original, sampling = capture_mean(
                    session, dict(sample['pose'], id='sequence'), 50, args.integration_samples)
            entry = dict(index=index, time_seconds=sample['time_seconds'], requested_pose=sample['pose'],
                         capture_session_id=session_id, runtime=record, sampling=sampling, eyes={})
            previews = []
            for eye in ('left', 'right'):
                arrays = dict(renderer=np.asarray(original[eye], dtype='<f2'),
                              linear=np.asarray(linear[eye], dtype='<f2'))
                arrays['raw'] = stereo.rggb_from_linear(arrays['linear'], args.exposure_us)
                entry['eyes'][eye] = {}
                for kind, array in arrays.items():
                    path = output/'frames'/f'{index:06d}_{eye}_{kind}.npy'
                    with path.open('xb') as stream:
                        np.save(stream, array, allow_pickle=False)
                        stream.flush()
                        os.fsync(stream.fileno())
                    entry['eyes'][eye][kind] = dict(path=str(path.relative_to(output)),
                                                   sha256=stereo.sha256_file(path))
                previews.append(preview_rgb(arrays['raw']))
            preview = output/'previews'/f'{index:06d}.png'
            if not cv2.imwrite(str(preview), cv2.cvtColor(np.concatenate(previews, axis=1), cv2.COLOR_RGB2BGR)):
                raise RuntimeError(f'Preview write failed: {preview}')
            entry['preview'] = dict(path=str(preview.relative_to(output)), sha256=stereo.sha256_file(preview))
            entry['checkpoint_sha256'] = frame_sha256(entry)
            manifest['frames'].append(entry)
            capture_session['completed_frames'] += 1
            write_json(output/'manifest.json', manifest)
    finally:
        primary_active = sys.exc_info()[0] is not None
        errors = []
        for owned, method in ((session, 'close'), (sampling_settings, 'restore'),
                              (textures, 'restore'), (instance, 'close')):
            if owned is not None:
                try:
                    getattr(owned, method)()
                except BaseException as exc:
                    errors.append(exc)
        if errors and not primary_active:
            raise errors[0]


if __name__ == '__main__':
    run(parse_args())
