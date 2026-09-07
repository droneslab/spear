"""Replay a taught path as calibrated stereo RAW, ROS2 MCAP, and a preview video.

Scene animation is paused during offline replay. Dataset time follows the
taught camera trajectory, not the wall-clock duration of rendering/warm-up.
This is a Lumen sequence, not static-sweep convergence acceptance or native RAW.
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import time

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


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--path-file', required=True)
    p.add_argument('--output-dir', required=True)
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
    path.write_text(json.dumps(replay.orbit_collection.to_json_metadata_value(data),
                              sort_keys=True, indent=2, allow_nan=False) + '\n')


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
    if output.exists():
        raise ValueError('Use a fresh output directory; no overwrite')
    document = json.loads(Path(args.path_file).read_text())
    replay.path_recording.validate_recorded_path(document)
    samples = sequence.sample_teach_path(document, args.fps)
    total = len(samples)
    if args.max_frames:
        samples = samples[:args.max_frames]
    calibration = stereo.load_calibration(args.rig_dir)
    warps = {e: stereo.lens_warp(calibration['cameras']['flir_'+e], args.overscan,args.render_scale) for e in ('left','right')}
    width, height = max(w['width'] for w in warps.values()), max(w['height'] for w in warps.values())
    common = ['--path-file', args.path_file, '--output-dir', str(output), '--width', str(width),
        '--height', str(height), '--fps', str(args.fps), '--camera-hfov', '63',
        '--square-pixel-preserve-hfov', '--rgb-capture-source', 'viewport', '--enable-render-history',
        '--enable-auto-exposure', '--live-lighting-mode', 'realistic', '--enable-flashlight',
        '--flashlight-profile', 'beacon_physical_60', '--intensity', '1700', '--scene-light-intensity-scale', '.1']
    for config in args.user_config:
        common += ['--user-config', config]
    controls = replay.parse_args(common)
    controls.render_scale=args.render_scale
    controls.matched_beacon=args.matched_beacon
    controls.beacon_power_curve=args.beacon_power_curve
    controls.matched_beacon_asset=args.matched_beacon_asset
    power_response=stereo.beacon_power_response.load(args.beacon_power_curve) if args.beacon_power_curve else None
    config = replay.build_config(controls, document, width, height,
        2000 + 8 * (args.startup_frames + len(samples) * (args.main_view_warmup_frames + args.settle_captures)))
    args.capture_binary = config.SPEAR.INSTANCE.EDITOR_EXECUTABLE
    dependencies = static._render_dependencies(args)
    output.mkdir(parents=True)
    for name in ('calibration', 'frames', 'previews'):
        (output / name).mkdir()
    shutil.copy2(Path(args.rig_dir) / 'calibration/rig.json', output / 'calibration/rig.json')
    shutil.copy2(args.path_file, output / 'source_path.json')
    manifest = dict(contract='spear.stereo_sequence.v1', status='in_progress',
        arguments=vars(args), source_path_sha256=stereo.sha256_file(args.path_file),
        calibration=calibration, source_frame_count=total, requested_frames=len(samples),
        diagnostic_truncation=len(samples) != total, exposure_us=args.exposure_us,
        beacon_percent=50, intensity_cd=stereo.beacon_power_response.intensity(50,power_response),
        power_response=power_response,start_stamp_ns=time.time_ns(),
        render_dependencies_sha256=dependencies,
        implementation_sha256={str(p):stereo.sha256_file(p) for p in
            sorted(Path(__file__).parent.glob('*.py'))},
        clock='Taught trajectory time; world animation paused during offline capture',
        limitations=['Synthetic RGGB, not native FLIR sensor output',
            ('Matched radial beam fitted from supplied wall captures; sensor response and absolute hardware radiometry remain uncertified'
             if args.matched_beacon else 'Original beam profile; hardware beam/sensor radiometry uncertified'),
            'Lumen lighting history and stochastic rendering remain present',
            'Not static-sweep convergence acceptance; no zero-beacon differencing claim',
            'Video is a gamma 1/2.2 display derivative; no per-frame normalization'], frames=[])
    write_json(output / 'manifest.json', manifest)
    if args.integration_samples>1:
        manifest['limitations'].append('Renderer arrays are fixed-pose sample means, not untouched RHI originals; constituents hashed but not retained')
        write_json(output/'manifest.json',manifest)
    instance, session, textures = None, None, None
    sampling_settings=None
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
            textures=CaptureTextureReadiness(instance,game)
            textures.apply()
        if args.render_scale>1:
            sampling_settings=StaticRenderSettings(instance,game,{'r.Shadow.Virtual.MaxPhysicalPages':8192})
            manifest['sampling_settings']=sampling_settings.apply()
        session = StereoCaptureSession(instance, game, calibration, controls, args.overscan)
        session.open(samples[0]['pose'])
        if textures is not None:
            manifest['texture_readiness']=textures.prepare(session,samples[0]['pose'])
        session.warmup(samples[0]['pose'], args.startup_frames)
        first = dict(samples[0]['pose'], id='sequence')
        for _ in range(args.startup_frames):
            session.capture(first, 50, require_paused=False)
        session.set_paused(True)
        actual_poses = []
        for index, sample in enumerate(samples):
            print(f'Stereo sequence frame {index+1}/{len(samples)}', flush=True)
            session.warmup(sample['pose'], args.main_view_warmup_frames)
            for _ in range(args.settle_captures):
                linear, record, original = session.capture(dict(sample['pose'], id='sequence'), 50)
            sampling=None
            if args.integration_samples>1:
                linear,record,original,sampling=capture_mean(session,dict(sample['pose'],id='sequence'),50,args.integration_samples)
            actual = record['actual_eye_transforms']['left']
            actual_poses.append(dict(location=actual['location']['actual'], rotation=actual['rotation']['actual']))
            entry = dict(index=index, time_seconds=sample['time_seconds'], requested_pose=sample['pose'],
                         runtime=record, sampling=sampling, eyes={})
            previews = []
            for eye in ('left','right'):
                arrays = dict(renderer=np.asarray(original[eye],dtype='<f2'),
                              linear=np.asarray(linear[eye],dtype='<f2'))
                arrays['raw'] = stereo.rggb_from_linear(arrays['linear'], args.exposure_us)
                entry['eyes'][eye] = {}
                for kind,array in arrays.items():
                    p = output / 'frames' / f'{index:06d}_{eye}_{kind}.npy'
                    np.save(p,array,allow_pickle=False)
                    entry['eyes'][eye][kind] = dict(path=str(p.relative_to(output)), sha256=stereo.sha256_file(p))
                previews.append(preview_rgb(arrays['raw']))
            preview = np.concatenate(previews, axis=1)
            if not cv2.imwrite(str(output / 'previews' / f'{index:06d}.png'), cv2.cvtColor(preview,cv2.COLOR_RGB2BGR)):
                raise RuntimeError('Preview write failed')
            manifest['frames'].append(entry)
            write_json(output/'manifest.json',manifest)
        session.close()
        session = None
        if sampling_settings is not None:
            sampling_settings.restore()
            sampling_settings=None
        if textures is not None:
            textures.restore()
            textures = None
        instance.close()
        instance = None
        times = [s['time_seconds'] for s in samples]
        kinematics = sequence.trajectory_kinematics(actual_poses, times)
        with sequence.StereoBagWriter(output/'bag', calibration, args.exposure_us, 50) as bag:
            for entry,kinematics_frame in zip(manifest['frames'],kinematics):
                raw = {e:np.load(output/entry['eyes'][e]['raw']['path'],allow_pickle=False) for e in ('left','right')}
                stamp = manifest['start_stamp_ns'] + round(entry['time_seconds']*1.e9)
                entry['stamp_ns'] = stamp
                entry['ground_truth'] = kinematics_frame
                bag.write_frame(stamp,raw,kinematics_frame,dict(frame=entry['index'],
                    transaction_identity=entry['runtime']['transaction_identity']))
        write_video(output, times, args.fps)
        write_json(output/'manifest.json', manifest)
        from inspect_stereo_sequence import audit_sequence
        write_json(output/'audit.json', audit_sequence(output, allow_in_progress=True))
        manifest['status'] = 'complete'
        write_json(output/'manifest.json', manifest)
    except BaseException as exc:
        manifest['status'], manifest['error'] = 'failed', repr(exc)
        write_json(output/'manifest.json',manifest)
        raise
    finally:
        try:
            if session is not None:
                session.close()
        finally:
            try:
                if sampling_settings is not None:
                    sampling_settings.restore()
                if textures is not None:
                    textures.restore()
            finally:
                if instance is not None:
                    instance.close()
    return output


if __name__ == '__main__':
    run(parse_args())
