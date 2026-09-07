"""Bounded real-RHI alignment and v2 baseline on the saved hardware wall map."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
import spear
import run as live
import sewer_stereo_raw as stereo
from stereo_capture_session import StereoCaptureSession
from capture_texture_readiness import CaptureTextureReadiness


def camera_pose(geometry):
    # Handedness conversion: wall x/y/z -> UE y/z/-x.
    world_from_wall=np.array([[0,0,-1],[1,0,0],[0,1,0]],float)
    camera_from_wall=cv2.Rodrigues(np.asarray(geometry['wall_to_camera_rvec']))[0]
    center=-camera_from_wall.T@np.asarray(geometry['wall_to_camera_translation_m'])
    rotation=world_from_wall@camera_from_wall.T@stereo.CV_FROM_UE
    if not np.isclose(np.linalg.det(rotation),1):
        raise ValueError('Invalid camera handedness')
    return dict(location=dict(zip('xyz',map(float,100*world_from_wall@center))),
                rotation=stereo._matrix_to_ue_rotator(rotation))


def run(geometry_path,output):
    output.mkdir(exist_ok=False)
    reconstruction=json.loads(geometry_path.read_text())
    record=next(r for r in reconstruction['sessions'] if r['split']=='train' and r['geometry']['accepted'])
    pose=camera_pose(record['geometry'])
    repo=Path(__file__).resolve().parents[2]
    controls=live.parse_args(['--editor','--editor-executable',
        '/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor',
        '--editor-uproject',str(repo/'cpp/unreal_projects/SpearSim/SpearSim.uproject'),
        '--editor-launch-mode','game','--map-path','/Game/SpearCalibration/Maps/HardwareWall_v2',
        '--flashlight-profile','beacon_physical_60','--enable-flashlight',
        '--live-lighting-mode','realistic','--enable-auto-exposure'])
    controls.matched_beacon=True
    config=live.build_config(controls,user_config_files=[str(repo/'editor/sewer_source_editor_config.yaml')])
    calibration=stereo.load_calibration(Path(reconstruction['rig_path']).parents[1])
    report=dict(status='running',pose=pose,reference_session=record['session'],states=[],
        hardware_calibration_accepted=False,profile='existing_v2_baseline')
    def save():
        (output/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
    save(); instance=session=readiness=None
    try:
        spear.configure_system(config=config)
        instance=spear.Instance(config=config); game=instance.get_game()
        with instance.begin_frame():
            pc=live.get_player_controller(game)
            report['renderer']=live.apply_live_runtime_render_config(game,pc,controls)
        with instance.end_frame(single_step=True): pass
        session=StereoCaptureSession(instance,game,calibration,controls)
        session.open(pose)
        readiness=CaptureTextureReadiness(instance,game);readiness.apply()
        report['textures']=readiness.prepare(session,pose,30)
        session.set_paused(True)
        for label,power in [('alignment',100),('measurement_off',0),('measurement_on',100)]:
            if label=='measurement_off':
                with instance.begin_frame():
                    hidden=0
                    for actor in game.unreal_service.find_actors():
                        if 'CalibrationTag' in actor.get_property_value('Tags',as_value=True):
                            actor.SetActorHiddenInGame(bNewHidden=True)
                            hidden+=1
                    report['hidden_tag_actors']=hidden
                    if hidden!=256:
                        raise ValueError(f'Expected 256 tag cell actors, got {hidden}')
                with instance.end_frame(single_step=True):pass
            for _ in range(8):
                linear,runtime,original=session.capture(dict(pose,id='hardware_wall'),power)
            state=dict(label=label,power=power,runtime=runtime,eyes={})
            for eye in ('left','right'):
                paths={}
                for kind,array in [('original',original[eye]),('linear',linear[eye])]:
                    path=output/f'{label}_{eye}_{kind}.npy'
                    np.save(path,np.asarray(array,dtype='<f2'),allow_pickle=False)
                    paths[kind]=dict(path=path.name,sha256=stereo.sha256_file(path))
                rgb=np.maximum(linear[eye],0)
                preview=np.clip(rgb*2,0,1)**(1/2.2)
                cv2.imwrite(str(output/f'{label}_{eye}.png'),
                    np.round(preview[...,::-1]*255).astype(np.uint8))
                paths['preview']=f'{label}_{eye}.png'
                state['eyes'][eye]=paths
            report['states'].append(state);save()
        report['status']='captured_requires_alignment_and_photometric_audit';save()
    except BaseException as exc:
        report.update(status='failed',error=repr(exc));save();raise
    finally:
        try:
            if session is not None:session.close()
            if readiness is not None:readiness.restore()
        finally:
            if instance is not None:instance.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--geometry',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();run(a.geometry,a.output)
