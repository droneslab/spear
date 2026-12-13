# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Reusable calibrated stereo scene-linear capture on an existing SPEAR instance.

Owns only its temporary capture actors. It never closes the caller's instance.
Lighting convergence and output acceptance remain responsibilities of the
workflow; one successful readback is not proof of static-scene convergence.
"""
import json
import math
import time
import numpy as np
import beacon_power_response
import render_lumen_raw_path as lumen
import render_recorded_path as replay
import sewer_stereo_raw as stereo
import sewer_capture_quality as quality
import matched_beacon

orbit = replay.orbit_collection

def _desc(pose, width, height, volumes):
    return {"viewport_size_x": width, "viewport_size_y": height,
            "camera_location": pose["location"], "camera_rotation": pose["rotation"],
            "is_perspective": True, "fov_degrees": 63., "fov_x_degrees": 63.,
            "fov_y_degrees": math.degrees(2 * math.atan(math.tan(math.radians(63 / 2)) * height / width)),
            "aspect_ratio": width / height, "ortho_width": None,
            "post_process_volumes": list(volumes)}


def _configure_projection(component, warp):
    k = warp["K"]
    component.ConfigureCalibratedOffAxisProjection(
        FxPixels=float(k[0, 0]), FyPixels=float(k[1, 1]),
        CxPixels=float(k[0, 2]), CyPixels=float(k[1, 2]),
        ImageWidth=warp["width"], ImageHeight=warp["height"], NearPlaneCm=10.)
    read = orbit.read_runtime_method(component, ("GetRuntimeCalibratedOffAxisProjectionValid",))
    if read.get("state") != "verified" or read.get("actual") is not True:
        raise ValueError("Calibrated off-axis projection did not verify at runtime")
    return read


def _capture_evidence(component, warp, require_paused=True, render_only=False, batch=False, mean_index=None):
    snapshot = json.loads(component.clid_evidence()['info']) if batch else None

    def read(method):
        if snapshot is None:
            return orbit.read_runtime_method(component, (method,))
        return dict(state='verified', method=method, actual=snapshot[method])

    if batch:
        evidence = dict(contract_version=lumen.VERSION, readbacks={k:read(v) for k,v in lumen.METHODS.items()})
        if read('GetRuntimeCompletedCaptureHasPixels')['actual'] is not (not render_only):
            raise ValueError('Batched capture output mode mismatch')
        if mean_index is not None:
            if snapshot['mean_samples'] != mean_index + 1:
                raise ValueError('Unexpected native accumulation count')
            evidence['mean_samples'] = snapshot['mean_samples']
    else:
        evidence = lumen.collect_evidence(component)
    if render_only:
        pixel_state = read('GetRuntimeCompletedCaptureHasPixels')
        values = lumen.validate_render_only_evidence(evidence, warp['width'], warp['height'], 63., pixel_state)
        evidence['output_kind'] = 'render_only'
        evidence['completed_has_pixels'] = pixel_state
    else:
        values = lumen.validate_evidence(evidence, warp["width"], warp["height"], 63.)
    projection = read("GetRuntimeCalibratedOffAxisProjectionValid")
    paused = read("GetRuntimeCaptureWorldPaused")
    world_time = read("GetRuntimeCaptureWorldTimeSeconds")
    effective_csv = read("GetRuntimeEffectiveProjectionMatrixCsv")
    effective_width = read("GetRuntimeEffectiveProjectionWidth")
    effective_height = read("GetRuntimeEffectiveProjectionHeight")
    if projection.get("actual") is not True or (require_paused and paused.get("actual") is not True):
        raise ValueError("Projection/frozen-world runtime gate failed")
    csv = effective_csv.get("actual", "")
    matrix = np.asarray([float(value) for value in csv.split(",")], dtype=float)
    if matrix.size != 16:
        raise ValueError("Effective FSceneView projection was not latched for completed capture")
    matrix = matrix.reshape(4, 4)
    requested = stereo.unreal_projection_matrix(warp["K"], warp["width"], warp["height"])
    if not any(np.allclose(matrix, candidate, atol=2.e-5, rtol=0)
               for candidate in stereo.rhi_projection_candidates(requested)):
        raise ValueError("Effective FSceneView projection differs from requested calibration")
    if effective_width.get("actual") != warp["width"] or effective_height.get("actual") != warp["height"]:
        raise ValueError("Effective FSceneView readback size mismatch")
    effective = {"requested_K": np.asarray(warp["K"]).tolist(),
                 "matrix": matrix.tolist(), "matrix_space": "RHI-adjusted clip space",
                 "readback_size": [warp["width"], warp["height"]],
                 "fov_x_degrees": math.degrees(2 * math.atan(warp["width"] / (2 * warp["K"][0, 0]))),
                 "fov_y_degrees": math.degrees(2 * math.atan(warp["height"] / (2 * warp["K"][1, 1]))),
                 "unused_component_fov_angle_degrees": 63.0}
    return evidence, values, projection, world_time, effective


class StereoCaptureSession:
    def __init__(self, instance, game, calibration, controls, overscan=1.12):
        # get_game() initializes engine-service frame state; it is not a plain
        # accessor and must not be called again inside an active workflow.
        self.instance, self.game = instance, game
        self.calibration, self.controls = calibration, controls
        self.warps = {e: stereo.lens_warp(calibration['cameras']['flir_' + e], overscan,
                                       getattr(controls,'render_scale',1))
                      for e in ('left', 'right')}
        self.sensors, self.components, self.descs = {}, {}, {}
        self.flashlight, self.spot = None, None
        self.command = orbit.LightCommand(True, 0., 0., 0.)
        self.initial_paused = None
        self.pc, self.pawn, self.volumes = None, None, []
        self.owns_actors = True
        self.matched_profile = None
        self.power_response = None
        self.power_response_path = None
        self.profile_selection = None
        self.timing_callback = None
        self.last_capture_timing = {}

    def _select_beacon_profile(self):
        """Called inside a frame. Return whether capture history must reset."""
        enabled=bool(getattr(self.controls,'matched_beacon',False))
        asset=getattr(self.controls,'matched_beacon_asset',None) or matched_beacon.ASSET
        selection=asset if enabled else None
        if selection==self.profile_selection:return False
        if enabled:
            self.matched_profile=matched_beacon.apply(self.game,self.spot,asset)
        else:
            self.spot.SetIESTexture(NewValue=None)
            self.spot.SetOuterConeAngle(NewOuterConeAngle=30.)
            self.spot.SetInnerConeAngle(NewInnerConeAngle=26.)
            self.matched_profile=None
        self.profile_selection=selection
        return True

    def _capture_timing(self, name, started):
        seconds = time.perf_counter() - started
        self.last_capture_timing[name] = seconds
        callback = getattr(self, 'timing_callback', None)
        if callback is not None:
            callback(name, seconds)

    def capture(self, location, power, require_paused=True, *, pixels='linear', mean_index=None):
        batch = getattr(self, 'batch_evidence', False)
        if mean_index is not None and (not batch or not 0 <= mean_index < 8 or
                pixels != ('original' if mean_index == 7 else 'render_only')):
            raise ValueError('Invalid GPU mean capture request')
        if pixels not in ('linear', 'original', 'discard', 'render_only'):
            raise ValueError('Unknown stereo capture output mode')
        total_started = time.perf_counter()
        self.last_capture_timing = {}
        started = total_started
        if not math.isfinite(power) or not 0 <= power <= 100:
            raise ValueError('Beacon power must be finite and between 0 and 100')
        instance, game, calibration = self.instance, self.game, self.calibration
        warps, sensors, components, descs = self.warps, self.sensors, self.components, self.descs
        flashlight, spot, volumes = self.flashlight, self.spot, self.volumes
        left_pose = {"location": location["location"], "rotation": location["rotation"]}
        rig = stereo.stereo_eye_poses(left_pose, calibration)
        curve_path=getattr(self.controls,'beacon_power_curve',None)
        if curve_path!=self.power_response_path:
            self.power_response=beacon_power_response.load(curve_path) if curve_path else None
            self.power_response_path=curve_path
        requested_cd=beacon_power_response.intensity(power,self.power_response)
        eye_desc = {}
        begin_error = None
        with instance.begin_frame():
            try:
                profile_changed=self._select_beacon_profile()
                for eye in ("left", "right"):
                    warp = warps[eye]
                    eye_desc[eye] = _desc(rig[eye], warp["width"], warp["height"], volumes)
                    replay.align_structured_scene_capture(game, sensors[eye], [components[eye]], descs[eye],
                        eye_desc[eye], warp["width"], warp["height"], apply_post_process_volumes=False)
                    components[eye].ConfigureLumenRawLinearCapture()
                    _configure_projection(components[eye], warp)
                command = orbit.LightCommand(True, requested_cd, 0., 0.)
                flashlight.K2_SetActorLocationAndRotation(NewLocation=rig["light"]["location"],
                    NewRotation=rig["light"]["rotation"], bSweep=False, bTeleport=True)
                orbit.set_light_enabled(spot, command)
                self._capture_timing('configuration', started)
                started = time.perf_counter()
                if mean_index == 0:
                    for component in components.values():
                        component.begin_clid_mean()
                render_options = {'render_only':True} if pixels == 'render_only' else {}
                orbit.capture_scene([components["left"], components["right"]], disable_render_history=profile_changed,
                    component_descs=[descs["left"][0], descs["right"][0]], **render_options)
                self._capture_timing('render_submission', started)
            except BaseException as error:
                begin_error = error
        started = time.perf_counter()
        with instance.end_frame(single_step=True):
            if begin_error is None:
                self._capture_timing('frame_wait', started)
                started = time.perf_counter()
                rendered = {}
                for eye in ('left', 'right'):
                    if pixels == 'render_only':
                        completion = orbit.read_runtime_method(components[eye], ('CompleteCLIDRenderOnlyCapture',))
                        if completion.get('state') != 'verified' or completion.get('actual') is not True:
                            raise ValueError('Native render-only completion did not verify')
                    else:
                        data = components[eye].read_pixels()['arrays']['data']
                        if pixels != 'discard':
                            rendered[eye] = data.copy()
                self._capture_timing('completion_wait' if pixels == 'render_only' else 'readback', started)
                started = time.perf_counter()
                evidence_options = {'render_only':True} if pixels == 'render_only' else {}
                if batch:
                    evidence_options.update(batch=True, mean_index=mean_index)
                evidence = {eye: _capture_evidence(components[eye], warps[eye], require_paused, **evidence_options)
                            for eye in ("left", "right")}
                actual_eye = {eye: orbit.read_world_transform(sensors[eye])
                              for eye in ("left", "right")}
                actual_light = orbit.read_world_transform(flashlight)
                actual_photometry = {
                    "intensity": spot.get_property_value("Intensity", as_value=True),
                    "units": spot.get_property_value("IntensityUnits", as_value=True),
                    "inner": spot.get_property_value("InnerConeAngle", as_value=True),
                    "outer": spot.get_property_value("OuterConeAngle", as_value=True)}
                light_properties = {key: spot.get_property_value(key, as_value=True)
                                    for key in quality.LIGHT_PROPERTIES}
                quality.require_light(light_properties)
                matched_readback=matched_beacon.readback(spot,*self.matched_profile) if self.matched_profile else None
        if begin_error is not None:
            raise begin_error
        self._capture_timing('evidence', started)
        started = time.perf_counter()
        values = {eye: evidence[eye][1] for eye in evidence}
        if values["left"]["capture_transaction_identity"] != values["right"]["capture_transaction_identity"]:
            raise ValueError("Stereo eyes were not captured in one transaction")
        if values["left"]["engine_frame_identity"] != values["right"]["engine_frame_identity"]:
            raise ValueError("Stereo eyes were not rendered in one engine frame")
        linear = None
        if pixels == 'linear':
            linear = {eye: stereo.warp_linear_rgb(rendered[eye], warps[eye]) for eye in rendered}
        self._capture_timing('warp', started)
        started = time.perf_counter()
        pose_deltas = {eye: orbit.make_transform_delta(
            orbit.transform_desc_as_readback(rig[eye]), actual_eye[eye], .01, .01)
            for eye in ("left", "right")}
        light_delta = orbit.make_transform_delta(
            orbit.transform_desc_as_readback(rig["light"]), actual_light, .01, .01)
        if any(delta[axis] != "pass" for delta in list(pose_deltas.values()) + [light_delta]
               for axis in ("translation_verdict", "rotation_verdict")):
            raise ValueError("Applied stereo/light transform runtime readback failed")
        record = {"location": location["id"], "power_percent": power,
                  "actual_light_properties": light_properties,
                  "actual_intensity_cd": actual_photometry["intensity"],
                  "actual_intensity_units": actual_photometry["units"],
                  "actual_inner_half_angle_degrees": actual_photometry["inner"],
                  "actual_outer_half_angle_degrees": actual_photometry["outer"],
                  "transaction_identity": values["left"]["capture_transaction_identity"],
                  "engine_frame_identities": {e: values[e]["engine_frame_identity"] for e in values},
                  "rig_pose": rig, "actual_eye_transforms": actual_eye,
                  "actual_light_transform": actual_light, "transform_deltas": pose_deltas,
                  "light_transform_delta": light_delta,
                  "projection_runtime": {e: evidence[e][2] for e in evidence},
                  "capture_runtime_evidence": {e: evidence[e][0] for e in evidence},
                  "effective_projection": {e: evidence[e][4] for e in evidence},
                  "world_times": {e: evidence[e][3] for e in evidence}}
        if matched_readback is not None:
            if self.power_response is not None:
                matched_readback['center_candela_per_percent']=None
                matched_readback['power_mapping']='explicit_power_response'
            record['matched_beacon']=matched_readback
        if self.power_response is not None:
            record['power_response']=self.power_response
        matched_beacon.require_cones(record)
        if (not math.isclose(float(record["actual_intensity_cd"]), requested_cd, abs_tol=1.e-3)
                or "candela" not in str(record["actual_intensity_units"]).lower()):
            raise ValueError("Physical light runtime photometry did not match the requested level/profile")

        self.command = command
        self._capture_timing('validation', started)
        self._capture_timing('total', total_started)
        return linear, record, rendered

    @classmethod
    def attach(cls, instance, game, calibration, controls, warps, sensors, components,
               descs, flashlight, spot, volumes):
        """Reuse a caller-owned rig without taking ownership of its lifecycle."""
        self = cls.__new__(cls)
        self.instance, self.game = instance, game
        self.calibration, self.controls, self.warps = calibration, controls, warps
        self.sensors, self.components, self.descs = sensors, components, descs
        self.flashlight, self.spot, self.volumes = flashlight, spot, volumes
        self.command = orbit.LightCommand(True, 0., 0., 0.)
        self.owns_actors, self.initial_paused = False, None
        self.pc, self.pawn = None, None
        self.matched_profile = None
        self.power_response = None
        self.power_response_path = None
        self.profile_selection = None
        self.timing_callback = None
        self.last_capture_timing = {}
        return self

    def open(self, left_pose):
        if self.components:
            raise RuntimeError('Stereo session is already open')
        try:
            with self.instance.begin_frame():
                self.pc = replay.flashlight_live.get_player_controller(self.game)
                self.pawn = self.pc.K2_GetPawn()
                live = self.game.rendering_service.get_current_viewport_desc(only_get_pose=False)
                self.volumes = list(live.get('post_process_volumes', []))
                rig = stereo.stereo_eye_poses(left_pose, self.calibration)
                for eye in ('left', 'right'):
                    w = self.warps[eye]
                    desc = _desc(rig[eye], w['width'], w['height'], self.volumes)
                    sensor, descs, components = orbit.setup_camera_sensor(self.game, w['width'], w['height'],
                        desc, production_raw=True,
                        component_descs_override=[orbit.PRODUCTION_RAW_CAPTURE_COMPONENT_DESCS[0]],
                        stable_name=f'Debug/InteractiveStereo{eye.title()}')
                    self.sensors[eye], self.descs[eye], self.components[eye] = sensor, descs, components[0]
                    components[0].ConfigureLumenRawLinearCapture()
                    _configure_projection(components[0], w)
                self.initial_paused = bool(self.components['left'].GetRuntimeCaptureWorldPaused())
                self.flashlight, self.spot = orbit.spawn_flashlight(game=self.game,
                    location=rig['light']['location'], rotation=rig['light']['rotation'],
                    args=self.controls, command=self.command, stable_name='Debug/InteractiveStereoBeacon')
            with self.instance.end_frame(single_step=True):
                pass
        except BaseException:
            self.close()
            raise
        return self

    def set_paused(self, paused):
        with self.instance.begin_frame():
            self.components['left'].SetCaptureWorldPaused(Paused=bool(paused))
        with self.instance.end_frame(single_step=True):
            actual = self.components['right'].GetRuntimeCaptureWorldPaused()
        if actual is not bool(paused):
            raise ValueError('Requested pause state did not verify')

    def warmup(self, left_pose, frames):
        if frames < 1:
            raise ValueError('Main-view texture warmup must be positive')
        if self.pc is None:
            with self.instance.begin_frame():
                self.pc = replay.flashlight_live.get_player_controller(self.game)
                self.pawn = self.pc.K2_GetPawn()
            with self.instance.end_frame(single_step=True):
                pass
        w = self.warps['left']
        desc = _desc(left_pose, w['width'], w['height'], self.volumes)
        replay.run_live_viewport_warmup(self.instance, self.pawn, self.pc, desc,
                                        self.flashlight, self.spot, self.command, frames)

    def close(self):
        if not self.owns_actors or not self.sensors:
            return
        with self.instance.begin_frame():
            if self.initial_paused is not None and self.components:
                next(iter(self.components.values())).SetCaptureWorldPaused(Paused=self.initial_paused)
        with self.instance.end_frame(single_step=True):
            for component in self.components.values():
                component.terminate_sp_funcs()
                component.Terminate()
            for sensor in self.sensors.values():
                self.game.unreal_service.destroy_actor(actor=sensor)
            if self.flashlight is not None:
                self.game.unreal_service.destroy_actor(actor=self.flashlight)
        self.sensors.clear()
        self.components.clear()
        self.flashlight, self.spot = None, None
