"""Small real-RHI old/new beam comparison, on a temporary neutral wall.

One editor launch; 30 warmup frames, 5 states x 8 pairs, retaining only the last
pair per state. No convergence retry and no production dataset acceptance.
"""
import argparse
import json
from pathlib import Path
import shutil

import numpy as np
import spear
import run as live
import render_recorded_path as replay
import sewer_stereo_raw as stereo
from stereo_capture_session import StereoCaptureSession
from stereo_sequence_io import local_output


def run(output):
    root=local_output(output)
    if root.exists(): raise ValueError('Fresh probe output required')
    root.mkdir(parents=True)
    calibration=stereo.load_calibration('/home/yashturkar/Downloads/camera-rig_20260816_145419')
    (root/'calibration').mkdir(); shutil.copy2(calibration['source'],root/'calibration/rig.json')
    repo=Path(__file__).resolve().parents[2]
    controls=live.parse_args(['--editor','--editor-executable',
        '/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor',
        '--editor-uproject',str(repo/'cpp/unreal_projects/SpearSim/SpearSim.uproject'),
        '--editor-launch-mode','game','--map-path','/Game/ASewerage/Maps/Sewerage',
        '--flashlight-profile','beacon_physical_60','--enable-flashlight',
        '--live-lighting-mode','realistic','--enable-auto-exposure'])
    controls.planar_target_distance_cm=300.
    controls.planar_target_thickness_cm=1.
    controls.planar_target_width_cm=800.
    controls.planar_target_height_cm=800.
    config=live.build_config(controls,user_config_files=[str(repo/'editor/sewer_source_editor_config.yaml')])
    pose=dict(location=dict(x=0.,y=0.,z=100000.),rotation=dict(pitch=0.,yaw=0.,roll=0.))
    report=dict(contract='spear.matched_beacon_wall_probe.v1',status='in_progress',
        production_accepted=False,pose=pose,states=[],
        limitations=['Neutral engine material, not a measured wall BRDF',
            'Camera-coincident approximation; actual stereo-midpoint light retained',
            'No claim that uniform-wall success proves sewer texture or temporal quality'])
    def save(): (root/'manifest.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    save(); instance=session=target=None
    try:
        spear.configure_system(config=config)
        instance=spear.Instance(config=config); game=instance.get_game()
        with instance.begin_frame():
            pc=live.get_player_controller(game)
            report['renderer']=live.apply_live_runtime_render_config(game,pc,controls)
            target,report['wall']=replay.orbit_collection.spawn_planar_calibration_target(
                game,pose['location'],pose['rotation'],controls)
        with instance.end_frame(single_step=True): pass
        session=StereoCaptureSession(instance,game,calibration,controls)
        session.open(pose); session.warmup(pose,30); session.set_paused(True)
        for mode,power in [('original',0),('original',100),('matched',0),('matched',50),('matched',100)]:
            controls.matched_beacon=mode=='matched'
            print(f'Wall probe {mode} {power}%',flush=True)
            for _ in range(8):
                linear,record,original=session.capture(dict(pose,id='wall'),power)
            state=dict(mode=mode,power=power,runtime=record,eyes={})
            for eye in ('left','right'):
                paths={}
                for kind,array in [('original',original[eye]),('linear',linear[eye])]:
                    path=root/f'{mode}_{power:03d}_{eye}_{kind}.npy'
                    np.save(path,np.asarray(array,dtype='<f2'),allow_pickle=False)
                    paths[kind]=dict(path=path.name,sha256=stereo.sha256_file(path))
                raw=stereo.rggb_from_linear(linear[eye],4000)
                preview=root/f'{mode}_{power:03d}_{eye}.png'
                preview.write_bytes(stereo._preview_png(raw)); paths['preview']=preview.name
                state['eyes'][eye]=paths
            report['states'].append(state); save()
        report['status']='captured_requires_analysis';save()
    except BaseException as exc:
        report['status']='failed';report['error']=repr(exc);save();raise
    finally:
        try:
            if session is not None: session.close()
            if target is not None and instance is not None and instance.is_running():
                with instance.begin_frame(): game.unreal_service.destroy_actor(actor=target)
                with instance.end_frame(single_step=True): pass
        finally:
            if instance is not None: instance.close()
    return root


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',required=True)
    print(run(parser.parse_args().output_dir))
