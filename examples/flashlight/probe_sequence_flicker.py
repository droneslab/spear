"""Bounded paired sampling probe; not a production dataset or calibration."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
import spear
import run as live
import render_sewer_static_stereo_raw as static
import render_lumen_raw_path as lumen
import sewer_stereo_raw as stereo
import stereo_sequence_io as sequence
from render_stereo_sequence import preview_rgb
from stereo_capture_session import StereoCaptureSession
from static_render_settings import StaticRenderSettings
from capture_texture_readiness import CaptureTextureReadiness
from sequence_sampling import capture_mean


def run(output, curve, accumulation=False, spatial=False, reuse_baseline=None):
    output=sequence.local_output(output)
    output.mkdir(exist_ok=False)
    repo=Path(__file__).resolve().parents[2]
    source=repo/'.control-tower/runs/stereo-sequence-full-route-20260906/source_path.json'
    samples=sequence.sample_teach_path(json.loads(source.read_text()),10)[230:242]
    controls=live.parse_args(['--editor','--editor-executable',
        '/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor',
        '--editor-uproject',str(repo/'cpp/unreal_projects/SpearSim/SpearSim.uproject'),
        '--editor-launch-mode','game','--map-path','/Game/ASewerage/Maps/Sewerage',
        '--flashlight-profile','beacon_physical_60','--enable-flashlight',
        '--live-lighting-mode','realistic','--enable-auto-exposure','--matched-beacon'])
    controls.beacon_power_curve=curve
    config=live.build_config(controls,user_config_files=[str(repo/'editor/sewer_source_editor_config.yaml')])
    report=dict(status='in_progress',source_sha256=stereo.sha256_file(source),
        source_indices=list(range(230,242)),samples=samples,power_percent=50,exposure_us=4000,
        conditions={},limitations=['One ordered A/B; history and stochastic variation remain confounders',
        'No production acceptance; only left linear pixels retained with stereo display previews'])
    if reuse_baseline:
        previous=sequence.local_output(reuse_baseline)
        prior=json.loads((previous/'probe.json').read_text())
        if prior['source_sha256']!=report['source_sha256'] or prior['samples']!=samples or len(prior['conditions']['baseline']['frames'])!=20:
            raise ValueError('Baseline route or frame count mismatch')
        report['conditions']['baseline']=prior['conditions']['baseline']
        report['baseline_reused_from']=str(previous)
        (output/'baseline').symlink_to(previous/'baseline',target_is_directory=True)
    def save(): (output/'probe.json').write_text(json.dumps(report,indent=2)+'\n')
    save()
    instance=session=textures=settings=None
    try:
        spear.configure_system(config=config);instance=spear.Instance(config=config);game=instance.get_game()
        with instance.begin_frame():
            pc=live.get_player_controller(game)
            report['renderer']=live.apply_live_runtime_render_config(game,pc,controls)
            report['lights']=live.scale_scene_light_intensities(game,.1)
            report['decals']=lumen.apply_sewer_decal_fallback(game)
        with instance.end_frame(single_step=True):pass
        textures=CaptureTextureReadiness(instance,game);textures.apply()
        session=StereoCaptureSession(instance,game,stereo.load_calibration(static.DEFAULT_RIG),controls)
        pose=dict(samples[0]['pose'],id='probe')
        session.open(pose);report['texture_readiness']=textures.prepare(session,pose)
        session.set_paused(True)
        name='r.Lumen.ScreenProbeGather.StochasticInterpolation'
        with instance.begin_frame(): initial=live.try_read_console_variable_int(game,name)
        with instance.end_frame(single_step=True):pass
        if not accumulation and (not initial.get('readback_ok') or initial.get('value')==0):
            raise ValueError('No distinct intervention: interpolation unavailable or already zero; do not collect duplicate conditions')
        for label in (('stable-probes',) if reuse_baseline else ('baseline','stable-probes')):
            settings=StaticRenderSettings(instance,game,{'r.Shadow.Virtual.MaxPhysicalPages':8192} if spatial and label=='stable-probes' else {})
            settings.apply()
            if spatial and label=='stable-probes':
                session.close()
                controls.render_scale=2
                session=StereoCaptureSession(instance,game,stereo.load_calibration(static.DEFAULT_RIG),controls)
                session.open(pose);session.set_paused(True)
            if label=='stable-probes' and not accumulation:
                settings.values[name]=0;settings.apply()
            with instance.begin_frame(): read=live.try_read_console_variable_int(game,name)
            with instance.end_frame(single_step=True):pass
            count=8 if accumulation and label=='stable-probes' else 1
            report['conditions'][label]=dict(setting=read,integration_samples=count,render_scale=getattr(controls,'render_scale',1),shadow_pool=settings.readbacks,frames=[])
            directory=output/label;directory.mkdir()
            session.warmup(pose,30)
            for _ in range(30):session.capture(pose,50)
            cases=[('stationary',i,pose) for i in range(8)]+[
                ('moving',i,dict(s['pose'],id='probe')) for i,s in enumerate(samples)]
            for kind,index,current in cases:
                session.warmup(current,30)
                for _ in range(6):linear,record,_=session.capture(current,50)
                sampling=None
                if count>1:linear,record,_,sampling=capture_mean(session,current,50,count)
                stem=f'{kind}-{index:03d}'
                file=directory/(stem+'.npy');np.save(file,np.asarray(linear['left'],dtype='<f2'),allow_pickle=False)
                rgb=np.concatenate([preview_rgb(stereo.rggb_from_linear(linear[e].astype('<f2'),4000)) for e in ('left','right')],axis=1)
                if not cv2.imwrite(str(directory/(stem+'.png')),cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)):raise ValueError('Preview write failed')
                report['conditions'][label]['frames'].append(dict(kind=kind,index=index,
                    linear_sha256=stereo.sha256_file(file),runtime=record,sampling=sampling))
                save();print(label,stem,flush=True)
            settings.restore();settings=None
        report['status']='captured';save()
    except BaseException as exc:
        report['status']='failed';report['error']=repr(exc);save();raise
    finally:
        try:
            if settings is not None:settings.restore()
            if session is not None:session.close()
            if textures is not None:textures.restore()
        finally:
            if instance is not None:instance.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);p.add_argument('--curve',required=True)
    p.add_argument('--accumulation',action='store_true')
    p.add_argument('--spatial',action='store_true')
    p.add_argument('--reuse-baseline')
    a=p.parse_args();run(a.output,a.curve,a.accumulation,a.spatial,a.reuse_baseline)
