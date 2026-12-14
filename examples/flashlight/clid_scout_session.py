# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Calibrated low-resolution RGB/depth scouting on a caller-owned instance."""

import hashlib
import math
from pathlib import Path
import time

import cv2
import numpy as np


def scout_warp(camera, width=480, height=300, overscan=1.12):
    source_width, source_height = camera['image_size']
    k = np.asarray(camera['K'], dtype=float).copy()
    scales = np.array([width/source_width, height/source_height])
    k[:2, :] *= scales[:, np.newaxis]
    k[0, 2] += (scales[0] - 1.0)/2.0
    k[1, 2] += (scales[1] - 1.0)/2.0
    render_width = int(math.ceil(width*overscan/2.0)*2)
    render_height = int(math.ceil(height*overscan/2.0)*2)
    render_k = k.copy()
    render_k[0, 2] += (render_width - width)/2.0
    render_k[1, 2] += (render_height - height)/2.0
    x, y = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))
    pixels = np.stack((x, y), axis=-1).reshape(-1, 1, 2)
    ideal = cv2.undistortPoints(pixels, k, np.asarray(camera['D'], dtype=float)).reshape(height, width, 2)
    map_x = (ideal[:, :, 0]*render_k[0, 0] + render_k[0, 2]).astype(np.float32)
    map_y = (ideal[:, :, 1]*render_k[1, 1] + render_k[1, 2]).astype(np.float32)
    if map_x.min() < 0 or map_y.min() < 0 or map_x.max() > render_width - 1 or map_y.max() > render_height - 1:
        raise ValueError('Scouting overscan does not contain the calibrated lens warp')
    return {'width':render_width, 'height':render_height, 'K':render_k, 'target_K':k, 'map_x':map_x, 'map_y':map_y,
            'target_width':width, 'target_height':height,
            'map_sha256':hashlib.sha256(map_x.tobytes() + map_y.tobytes()).hexdigest()}


def compare_depth_samples(samples):
    comparable = [ row for row in samples if row.get('collision_depth_m') is not None
                   and math.isfinite(row['collision_depth_m']) and 0 < row['collision_depth_m'] <= 20.0
                   and math.isfinite(row['rendered_depth_m']) and 0 < row['rendered_depth_m'] < 19.9 ]
    normalized_errors = [ abs(row['rendered_depth_m'] - row['collision_depth_m'])/(0.10 + 0.05*row['collision_depth_m']) for row in comparable ]
    good_fraction = None if not normalized_errors else float(np.mean(np.asarray(normalized_errors) <= 1.0))
    median = None if not normalized_errors else float(np.median(normalized_errors))
    accepted = bool(len(comparable) >= 3 and median <= 1.0 and good_fraction >= 0.6)
    rendered = np.asarray([ row['rendered_depth_m'] for row in samples if math.isfinite(row['rendered_depth_m']) ])
    near_plane_constant = bool(rendered.size >= 3 and np.ptp(rendered) < 1.0e-4 and 0 < np.median(rendered) <= 0.5)
    invalid_channel = bool(not rendered.size or np.all(rendered <= 0) or (near_plane_constant and not accepted))
    return {'accepted':accepted,
            'failure_kind':None if accepted else ('backend_invalid' if invalid_channel else 'local_geometry_disagreement'),
            'method':'nine_distortion_aware_pixel_rays_vs_native_linear_scene_depth',
            'tolerance':'absolute error <=0.10m+5% collision depth; >=3 correspondences; median normalized error<=1 and >=60% within tolerance',
            'comparable_samples':len(comparable), 'median_normalized_error':median,
            'fraction_within_tolerance':good_fraction, 'samples':samples}


def paired_frame(instance, begin, end=None):
    error = None
    result = None
    with instance.begin_frame():
        try:
            result = begin()
        except BaseException as caught:
            error = caught
    with instance.end_frame(single_step=True):
        if error is None and end is not None:
            result = end(result)
    if error is not None:
        raise error
    return result


class LowresScoutSession:
    def __init__(self, instance, game, calibration, controls, output, width=480, height=300, warp=None):
        self.instance, self.game = instance, game
        self.calibration, self.controls = calibration, controls
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.warp = scout_warp(calibration['cameras']['flir_left'], width, height) if warp is None else warp
        if self.warp['target_width'] != width or self.warp['target_height'] != height:
            raise ValueError('Cached scout warp dimensions differ')
        self.sensor, self.components, self.descs = None, [], []
        self.flashlight, self.spot = None, None
        self.pc, self.pawn, self.initial_paused = None, None, None
        self.volumes = []
        self.count = 0

    def validate_depth(self, candidate, depth, grid=(0.2,0.5,0.8)):
        import clid_sim_capture as capture
        w = self.warp
        height, width = depth.shape
        pixels = np.asarray([ (round(x*(width - 1)), round(y*(height - 1)))
                              for y in grid for x in grid ], dtype=np.float64)
        ideal = cv2.undistortPoints(pixels.reshape(-1,1,2), w['target_K'],
                                   np.asarray(self.calibration['cameras']['flir_left']['D'],dtype=float)).reshape(-1,2)
        origin = np.asarray([ candidate['pose']['location'][axis] for axis in 'xyz' ])
        forward, right, up = capture.RecordedPathRuntimeEvidence._pose_axes(candidate['pose'])
        def query():
            samples = []
            for pixel, direction_xy in zip(pixels, ideal):
                direction = forward + right*direction_xy[0] - up*direction_xy[1]
                result = capture._line_trace(self.game, origin, origin + direction*2000.0)
                hit = capture._hit_point_from_trace(result)
                collision = None if hit is None else float(np.dot(hit - origin,forward)/100.0)
                samples.append({'pixel_xy':pixel.tolist(), 'rendered_depth_m':float(depth[int(pixel[1]),int(pixel[0])]),
                                'collision_depth_m':collision})
            return compare_depth_samples(samples)
        return paired_frame(self.instance, query)

    def open(self, pose):
        import matched_beacon
        import render_recorded_path as replay
        import sewer_stereo_raw as stereo
        import stereo_capture_session as stereo_session
        orbit = replay.orbit_collection
        self.command = orbit.LightCommand(True, 1700.0, 0.0, 0.0)
        w = self.warp
        def setup():
            self.pc = replay.flashlight_live.get_player_controller(self.game)
            self.pawn = self.pc.K2_GetPawn()
            current = self.game.rendering_service.get_current_viewport_desc(only_get_pose=False)
            self.volumes = list(current.get('post_process_volumes', []))
            desc = stereo_session._desc(pose, w['width'], w['height'], self.volumes)
            self.sensor, self.descs, self.components = orbit.setup_camera_sensor(
                game=self.game, width=w['width'], height=w['height'], initial_viewport_desc=desc,
                production_raw=True, component_descs_override=orbit.PRODUCTION_RAW_CAPTURE_COMPONENT_DESCS,
                stable_name='Debug/CLIDAutoScout')
            depth = self.components[1]
            depth.terminate_sp_funcs()
            depth.Terminate()
            depth.CaptureSource = 'SCS_SceneDepth'
            depth.NumChannelsPerPixel = 1
            depth.ChannelDataType = 'Float32'
            depth.bOverrideTextureRenderTargetFormat = True
            depth.TextureRenderTargetFormat = 'RTF_R32f'
            depth.bOverrideTextureRenderTargetSRGB = True
            depth.bTextureRenderTargetSRGB = False
            depth.bOverrideTextureRenderTargetForceLinearGamma = True
            depth.bTextureRenderTargetForceLinearGamma = True
            depth.bOverrideTextureRenderTargetGamma = True
            depth.TextureRenderTargetGamma = 1.0
            depth.PostProcessBlendWeight = 0.0
            depth.Initialize()
            depth.initialize_sp_funcs()
            self.components[0].ConfigureLumenRawLinearCapture()
            for component in self.components:
                stereo_session._configure_projection(component, w)
            self.initial_paused = bool(self.components[0].GetRuntimeCaptureWorldPaused())
            self.components[0].SetCaptureWorldPaused(Paused=True)
            rig = stereo.stereo_eye_poses(pose, self.calibration)
            self.flashlight, self.spot = orbit.spawn_flashlight(
                game=self.game, location=rig['light']['location'], rotation=rig['light']['rotation'],
                args=self.controls, command=self.command, stable_name='Debug/CLIDAutoScoutBeacon')
            if getattr(self.controls, 'matched_beacon', False):
                matched_beacon.apply(self.game, self.spot, getattr(self.controls, 'matched_beacon_asset', None) or matched_beacon.ASSET)
        paired_frame(self.instance, setup)
        desc = stereo_session._desc(pose, w['width'], w['height'], self.volumes)
        replay.run_live_viewport_warmup(self.instance, self.pawn, self.pc, desc,
                                       self.flashlight, self.spot, self.command, 30)

    def capture_rgbd(self, pose):
        import render_recorded_path as replay
        import sewer_stereo_raw as stereo
        import stereo_capture_session as stereo_session
        orbit = replay.orbit_collection
        if self.sensor is None:
            self.open(pose)
        w = self.warp
        desc = stereo_session._desc(pose, w['width'], w['height'], self.volumes)
        rig = stereo.stereo_eye_poses(pose, self.calibration)
        def capture_begin():
            replay.align_structured_scene_capture(
                game=self.game, camera_sensor=self.sensor, camera_components=self.components,
                component_descs=self.descs, viewport_desc=desc, width=w['width'], height=w['height'],
                apply_post_process_volumes=False)
            self.components[0].ConfigureLumenRawLinearCapture()
            for component in self.components:
                stereo_session._configure_projection(component, w)
            self.flashlight.K2_SetActorLocationAndRotation(NewLocation=rig['light']['location'],
                NewRotation=rig['light']['rotation'], bSweep=False, bTeleport=True)
            orbit.set_light_enabled(self.spot, self.command)
            orbit.capture_scene(camera_components=self.components, component_descs=self.descs,
                                disable_render_history=True)
        def readback(unused):
            result = replay.read_capture_component_data(component_descs=self.descs)
            result['evidence'] = stereo_session._capture_evidence(self.components[0], w)
            result['identities'] = [ int(component.GetRuntimeCaptureTransactionIdentity()) for component in self.components ]
            return result
        data = paired_frame(self.instance, capture_begin, readback)
        if len(set(data['identities'])) != 1:
            raise RuntimeError('Scouting RGB and depth transaction identity differs')
        rgb = cv2.remap(np.asarray(data['rgb'][:, :, :3], dtype=np.float32), w['map_x'], w['map_y'], cv2.INTER_LINEAR)
        depth = orbit.depth_to_meters(data=data['depth_meters'])/100.0
        depth = cv2.remap(depth, w['map_x'], w['map_y'], cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=float('nan'))
        if not np.isfinite(rgb).all() or rgb.shape[:2] != depth.shape:
            raise ValueError('Scouting pixels are nonfinite or RGB/depth shapes disagree')
        return rgb,depth,data['identities'][0]

    def __call__(self, candidate):
        started = time.monotonic()
        pose = candidate['pose']
        rgb,depth,identity = self.capture_rgbd(pose)
        w = self.warp
        validation = self.validate_depth(candidate, depth)
        identifier = candidate.get('id') or hashlib.sha256(str(pose).encode()).hexdigest()[:16]
        filename = self.output/f'{identifier}.jpg'
        display = np.power(np.clip(rgb*4096.0/65535.0, 0, 1), 1.0/2.2)
        print(f'Writing {filename}', flush=True)
        if not cv2.imwrite(str(filename), cv2.cvtColor(np.round(display*255).astype(np.uint8), cv2.COLOR_RGB2BGR)):
            raise OSError(f'Unable to save {filename}')
        depth_path = self.output/f'{identifier}-depth.npy'
        np.save(depth_path, depth, allow_pickle=False)
        self.count += 1
        return {'depth_meters':depth, 'rgb':rgb, 'preview_path':str(filename),
                'provenance':{'contract':'spear.clid_calibrated_scout.v1', 'depth_units':'meter',
                              'depth_convention':'calibrated optical-axis depth, unaligned to real ZED',
                              'depth_capture_source':'SCS_SceneDepth;RTF_R32f;Float32x1;UE centimeters divided by100',
                              'depth_validation':validation,
                              'lens_map_sha256':w['map_sha256'], 'transaction_identity':identity,
                              'pose_sha256':hashlib.sha256(str(pose).encode()).hexdigest(),
                              'target_shape':list(depth.shape), 'raw_depth_path':str(depth_path),
                              'scout_seconds':time.monotonic() - started,
                              'display':'P50%;4ms;12dB synthetic reference;fixed codes/65535 gamma1/2.2;scouting only'}}

    def close(self):
        if self.sensor is None:
            return
        def restore():
            if self.initial_paused is not None:
                self.components[0].SetCaptureWorldPaused(Paused=self.initial_paused)
        def cleanup(unused):
            for component in self.components:
                component.terminate_sp_funcs()
                component.Terminate()
            self.game.unreal_service.destroy_actor(actor=self.sensor)
            if self.flashlight is not None:
                self.game.unreal_service.destroy_actor(actor=self.flashlight)
        paired_frame(self.instance, restore, cleanup)
        self.sensor, self.components, self.descs = None, [], []
        self.flashlight, self.spot = None, None
