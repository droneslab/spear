# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Content scouting with the production renderer policy and calibrated depth."""

import contextlib
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

import clid_auto_discovery as discovery
import clid_auto_pilot as pilot
import clid_scene_content as content
from static_render_settings import StaticRenderSettings


def policy_identity(policy):
    return hashlib.sha256(json.dumps(policy,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


class ContentScout:
    def __init__(self, session, config, checks, rejected_views=None):
        self.session = session
        self.config = config
        self.checks = checks
        self.rejected_views = list(rejected_views or [])

    def __call__(self, candidate):
        import render_recorded_path as replay
        import stereo_capture_session as stereo_session
        session = self.session
        if session.sensor is None:
            session.open(candidate['pose'])
        else:
            w = session.warp
            desc = stereo_session._desc(candidate['pose'],w['width'],w['height'],session.volumes)
            replay.run_live_viewport_warmup(session.instance,session.pawn,session.pc,desc,
                                           session.flashlight,session.spot,session.command,8)
        transactions = []
        for unused in range(3):
            rendered = session(candidate)
            transactions.append(rendered['provenance']['transaction_identity'])
        if rendered['provenance']['depth_validation']['accepted'] is not True:
            return rendered
        rgb,depth = rendered['rgb'],rendered['depth_meters']
        assessment = content.content_assessment(
            rgb,depth,intrinsics=session.warp['target_K'],
            distortion=session.calibration['cameras']['flir_left']['D'],
            policy=self.config['content_policy'])
        valid = depth[np.isfinite(depth) & (depth > 0)]
        median = float(np.median(valid)) if valid.size else None
        if median is None or not self.config['minimum_scene_depth_m'] <= median <= self.config['maximum_scene_depth_m']:
            assessment = dict(assessment,passed=False,reason='scene_distance_outside_campaign_proxy_range')
        view = dict(candidate,descriptor=discovery.dense_descriptor(depth),
                    view_signature=discovery._image_signature(rgb))
        if any(discovery._same_view(view,other) for other in self.rejected_views):
            assessment = dict(assessment,passed=False,reason='matches_previously_rejected_wall_view')
        rendered['content_validation'] = assessment
        identifier = candidate['id']
        linear_path = session.output/f'{identifier}-linear-rgb.npy'
        print(f'Writing {linear_path}',flush=True)
        np.save(linear_path,np.asarray(rgb,dtype=np.float16),allow_pickle=False)
        # Preview exposure is independent, explicitly labeled, and never used
        # for photometric matching or to change the captured linear pixels.
        brackets = [(250,0,1/3.0113834658232648),(1000,6,1.7193062561272137/3.0113834658232648),(4000,12,1)]
        ranked = []
        for exposure,gain,relative in brackets:
            codes = np.maximum(rgb,0)*4096*exposure/4000.0*relative
            clip = float(np.mean(np.max(codes,axis=2) >= 65535))
            middle = float(np.median(codes.mean(axis=2)))
            ranked.append((50*clip + abs(np.log2((middle + 1)/5000)),exposure,gain,codes))
        unused,exposure,gain,codes = min(ranked,key=lambda row:row[0])
        image = np.round(255*np.power(np.clip(codes/65535,0,1),1/2.2)).astype(np.uint8)
        image = cv2.cvtColor(image,cv2.COLOR_RGB2BGR)
        image = cv2.copyMakeBorder(image,0,24,0,0,cv2.BORDER_CONSTANT,value=(20,25,30))
        cv2.putText(image,f'SCOUT P50 E{exposure}us G{gain}dB | fixed DN/65535 gamma2.2',
                    (5,image.shape[0] - 8),cv2.FONT_HERSHEY_SIMPLEX,0.35,(230,235,240),1,cv2.LINE_AA)
        preview = session.output/f'{identifier}-content.jpg'
        print(f'Writing {preview}',flush=True)
        if not cv2.imwrite(str(preview),image):
            raise OSError(f'Unable to write scout preview: {preview}')
        rendered['preview_path'] = str(preview)
        rendered['provenance'].update({
            'content_contract':content.CONTRACT,'content_policy_sha256':policy_identity(self.config['content_policy']),
            'renderer_overrides':self.checks['renderer_overrides'],
            'auxiliary_P50_settling_captures':3,'auxiliary_transactions':transactions,
            'main_view_warmup_frames_per_pose':8,'linear_rgb_path':str(linear_path),
            'linear_rgb_sha256':pilot.parents.sha256_file(linear_path),
            'preview_exposure_us':exposure,'preview_gain_db':gain,
            'preview_is_independently_selected_display_exposure':True,
        })
        return rendered


@contextlib.contextmanager
def runtime(config, environment, editor, rejected_views=None):
    with pilot.runtime(config,environment,editor,scout=True) as (instance,game,session,calibration,checks):
        overrides = {'r.Shadow.Virtual.MaxPhysicalPages':8192}
        overrides.update(config['renderer_overrides'])
        settings = StaticRenderSettings(instance,game,overrides)
        try:
            readbacks = settings.apply()
            checks['renderer_overrides'] = {'requested':overrides,'readbacks':readbacks}
            yield instance,game,ContentScout(session,config,checks,rejected_views),calibration,checks
        finally:
            settings.restore()
