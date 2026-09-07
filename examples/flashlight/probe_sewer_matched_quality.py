"""Bounded matched-beam texture and dark temporal A/B; no production acceptance."""
import argparse
import json
from pathlib import Path
import shutil
import numpy as np
import spear
import run as live
import sewer_stereo_raw as stereo
import sewer_capture_quality as quality
from stereo_capture_session import StereoCaptureSession
from stereo_sequence_io import local_output
from static_render_settings import StaticRenderSettings
from render_lumen_raw_path import apply_sewer_decal_fallback


def run(output):
    root=local_output(output)
    if root.exists(): raise ValueError('Fresh output required')
    root.mkdir(parents=True)
    repo=Path(__file__).resolve().parents[2]
    calibration=stereo.load_calibration('/home/yashturkar/Downloads/camera-rig_20260816_145419')
    (root/'calibration').mkdir(); shutil.copy2(calibration['source'],root/'calibration/rig.json')
    poses=json.loads((repo/'examples/flashlight/sewer_static_pose_manifest.json').read_text())['locations']
    pose=next(p for p in poses if p['id']=='near-wall')
    controls=live.parse_args(['--editor','--editor-executable',
        '/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor',
        '--editor-uproject',str(repo/'cpp/unreal_projects/SpearSim/SpearSim.uproject'),
        '--editor-launch-mode','game','--map-path','/Game/ASewerage/Maps/Sewerage',
        '--flashlight-profile','beacon_physical_60','--enable-flashlight',
        '--live-lighting-mode','realistic','--enable-auto-exposure','--matched-beacon'])
    config=live.build_config(controls,user_config_files=[str(repo/'editor/sewer_source_editor_config.yaml')])
    report=dict(status='in_progress',pose=pose,states=[],production_accepted=False,
        scene_light_scale=.1,limits='Three presets, 8 settling pairs then 12 dark pairs each; retain endpoints only')
    def save(): (root/'manifest.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    def keep(label,linear,original,record):
        entry=dict(runtime=record,eyes={})
        for eye in ('left','right'):
            paths={}
            for kind,a in [('linear',linear[eye]),('original',original[eye])]:
                if not np.isfinite(a).all(): raise ValueError('Nonfinite pixels')
                path=root/f'{label}_{eye}_{kind}.npy'; np.save(path,np.asarray(a,dtype='<f2'),allow_pickle=False)
                paths[kind]=dict(path=path.name,sha256=stereo.sha256_file(path))
            path=root/f'{label}_{eye}.png'; path.write_bytes(stereo._preview_png(stereo.rggb_from_linear(linear[eye],4000)))
            paths['preview']=path.name; entry['eyes'][eye]=paths
        return entry
    instance=session=settings=None
    save()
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
        session=StereoCaptureSession(instance,game,calibration,controls)
        print('Opening stereo capture and warming near-wall view',flush=True)
        session.open(pose); session.warmup(pose,30); session.set_paused(True)
        textures={'r.Streaming.FullyLoadUsedTextures':1,'r.MaxAnisotropy':16}
        for name,values in [('baseline',{}),('resident',textures),
                            ('resident_temporal',dict(textures,**quality.BILINEAR_PROBE_CVARS))]:
            print('Quality probe '+name,flush=True)
            settings=StaticRenderSettings(instance,game,values)
            state=dict(name=name,settings=settings.apply(),previous_settings=dict(settings.previous))
            for _ in range(8): linear,record,original=session.capture(pose,100)
            state['bright']=keep(name+'_bright',linear,original,record)
            for _ in range(8): session.capture(pose,0)
            previous=None; state['dark_changes']=[]
            for index in range(12):
                linear,record,original=session.capture(pose,0)
                if previous is not None:
                    state['dark_changes'].append({e:quality.metrics(previous[e],linear[e]) for e in ('left','right')})
                if index in (0,11): state['dark_'+str(index)]=keep(name+'_dark_'+str(index),linear,original,record)
                previous={e:a.copy() for e,a in linear.items()}
            settings.restore(); settings=None
            report['states'].append(state); save()
        report['status']='captured_requires_visual_review'; save()
    except BaseException as exc:
        report['status']='failed'; report['error']=repr(exc); save(); raise
    finally:
        try:
            if settings is not None: settings.restore()
        finally:
            try:
                if session is not None: session.close()
            finally:
                if instance is not None: instance.close()
    return root


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--output-dir',required=True)
    print(run(p.parse_args().output_dir))
