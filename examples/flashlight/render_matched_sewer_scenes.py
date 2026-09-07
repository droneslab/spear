"""Five original authored poses, matched beacon, bounded stereo static sweeps."""
import argparse
import json
from pathlib import Path
import spear
import run as live
import sewer_stereo_raw as stereo
import render_sewer_static_stereo_raw as static
from stereo_capture_session import StereoCaptureSession
from stereo_sequence_io import local_output
from interactive_static_sweep import run_sweep
from static_sweep_collection import write_collection
from static_render_settings import StaticRenderSettings
from capture_texture_readiness import CaptureTextureReadiness
from render_lumen_raw_path import apply_sewer_decal_fallback
import sewer_capture_quality as quality


def run(output,beacon_power_curve=None,matched_beacon_asset=None):
    root=local_output(output)
    if root.exists(): raise ValueError('Fresh output required')
    root.mkdir(parents=True)
    repo=Path(__file__).resolve().parents[2]
    pose_file=repo/'examples/flashlight/sewer_static_pose_manifest.json'
    poses=json.loads(pose_file.read_text())['locations']
    controls=live.parse_args(['--editor','--editor-executable',
        '/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor',
        '--editor-uproject',str(repo/'cpp/unreal_projects/SpearSim/SpearSim.uproject'),
        '--editor-launch-mode','game','--map-path','/Game/ASewerage/Maps/Sewerage',
        '--flashlight-profile','beacon_physical_60','--enable-flashlight',
        '--live-lighting-mode','realistic','--enable-auto-exposure','--matched-beacon'])
    controls.beacon_power_curve=beacon_power_curve
    controls.matched_beacon_asset=matched_beacon_asset
    config_path=repo/'editor/sewer_source_editor_config.yaml'
    config=live.build_config(controls,user_config_files=[str(config_path)])
    args=static.parse_args(['--stage','preflight','--output-dir',str(root),
        '--user-config',str(config_path),'--capture-binary',controls.editor_executable,
        '--matched-beacon','--bilinear-probe-quality','--sewer-decal-fallback'])
    args.beacon_power_curve=beacon_power_curve
    args.matched_beacon_asset=matched_beacon_asset
    policy=static._resolved_capture_policy(args)
    report=dict(status='in_progress',pose_manifest_sha256=stereo.sha256_file(pose_file),
        requested_poses=poses,scenes=[],texture_readiness=[],scene_light_scale=.1,
        limitations=['Bounded native settling, not strict convergence certification',
            'Synthetic ideal RGGB, not native calibrated FLIR sensor response'])
    def save(): (root/'collection.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    save(); instance=session=textures=lighting=None
    try:
        spear.configure_system(config=config); instance=spear.Instance(config=config); game=instance.get_game()
        with instance.begin_frame():
            pc=live.get_player_controller(game)
            report['renderer']=live.apply_live_runtime_render_config(game,pc,controls)
            print('Scaling scene lights',flush=True)
            report['scene_lights']=live.scale_scene_light_intensities(game,.1)
            print('Applying sewer decal fallback',flush=True)
            report['decal_fallback']=apply_sewer_decal_fallback(game)
        with instance.end_frame(single_step=True): pass
        textures=CaptureTextureReadiness(instance,game); textures.apply()
        lighting=StaticRenderSettings(instance,game,quality.BILINEAR_PROBE_CVARS); lighting.apply()
        session=StereoCaptureSession(instance,game,stereo.load_calibration(static.DEFAULT_RIG),controls)
        session.open(poses[0]); session.set_paused(True)
        for pose in poses:
            print('Preparing '+pose['id'],flush=True)
            ready=textures.prepare(session,pose)
            report['texture_readiness'].append(dict(pose=pose['id'],**ready)); save()
            result=run_sweep(session,pose,root/pose['id'],policy,dataset_name='sewer_matched',
                offline_readbacks=dict(lighting=lighting.readbacks,textures=textures.readbacks),
                decal_fallback_evidence=report['decal_fallback'],validation_mode='capture')
            report['scenes'].append(dict(id=pose['id'],path=result.name)); save(); write_collection(root)
        report['status']='captured_requires_visual_review'; save()
    except BaseException as exc:
        report['status']='failed'; report['error']=repr(exc); save(); raise
    finally:
        try:
            if session is not None: session.close()
        finally:
            try:
                if lighting is not None: lighting.restore()
                if textures is not None: textures.restore()
            finally:
                if instance is not None: instance.close()
    return root


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--output-dir',required=True)
    p.add_argument('--beacon-power-curve');p.add_argument('--matched-beacon-asset')
    a=p.parse_args();print(run(a.output_dir,a.beacon_power_curve,a.matched_beacon_asset))
