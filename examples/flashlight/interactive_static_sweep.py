"""Button-triggered, fixed-pose stereo intensity/exposure sweeps.

The live window owns the instance. A sweep temporarily owns capture actors,
pauses the world and hides the live beacon. All live state is restored on exit.
Convergence failure is preserved and reported, never relabeled as a good sweep.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np

import render_sewer_static_stereo_raw as static
from stereo_capture_session import StereoCaptureSession
from stereo_sequence_io import local_output
import sewer_capture_quality as quality
import sewer_stereo_raw as stereo
from static_render_settings import StaticRenderSettings
from static_sweep_collection import write_collection


def write_json(path, value):
    static._write(path, value)


def audit_sweep(output, allow_in_progress=False, require_lighting=True):
    """Independently reread the single-pose sweep's pixels and quality evidence."""
    output = Path(output).resolve()
    manifest = json.loads((output/'manifest.json').read_text())
    if manifest.get('contract') != 'spear.interactive_static_sweep.v1':
        raise ValueError('Not an interactive static sweep')
    allowed = ('complete', 'in_progress') if allow_in_progress else ('complete',)
    if manifest.get('status') not in allowed:
        raise ValueError('Sweep is not complete')
    if len(manifest['locations']) != 1 or manifest['light_levels_percent'] != list(stereo.LIGHT_LEVELS):
        raise ValueError('Invalid single-scene intensity matrix')
    calibration = stereo.load_calibration(output)
    for key in ('source_sha256', 'cameras', 'root_camera', 'transform_convention',
                'R_left_to_right', 'T_left_to_right_m'):
        if calibration[key] != manifest['calibration'][key]:
            raise ValueError('Packaged calibration does not match manifest')
    location = manifest['locations'][0]['id']
    keys = [(p['capture_provenance']['location'], p['capture_provenance']['power_percent'],
             p['capture_provenance']['eye']) for p in manifest['parents']]
    expected = {(location,p,e) for p in stereo.LIGHT_LEVELS for e in ('left','right')}
    if len(keys) != len(expected) or set(keys) != expected:
        raise ValueError('Incomplete or duplicate stereo parent matrix')
    quality.require_frozen(manifest)
    if require_lighting:
        if manifest.get('validation_mode', 'strict') != 'strict':
            raise ValueError('Practical capture has no strict lighting certification')
        stereo.audit_quality_evidence(output,manifest)
    warps = {eye: stereo.lens_warp(calibration['cameras']['flir_'+eye],manifest['overscan'])
             for eye in ('left','right')}
    expected_rig = stereo.stereo_eye_poses(manifest['locations'][0],calibration)
    for record in manifest['geometry_evidence']['records']:
        for name in ('left','right','light'):
            actual = record['actual_light_transform'] if name == 'light' else record['actual_eye_transforms'][name]
            delta = static.orbit.make_transform_delta(
                static.orbit.transform_desc_as_readback(expected_rig[name]),actual,.01,.01)
            if delta['translation_verdict'] != 'pass' or delta['rotation_verdict'] != 'pass':
                raise ValueError('Applied sweep rig pose differs from selected pose/calibration')
    count = 0
    transactions = {}
    for parent in manifest['parents']:
        provenance = parent['capture_provenance']
        eye,power = provenance['eye'],provenance['power_percent']
        transactions.setdefault(power,[]).append(provenance['transaction_identity'])
        frames = provenance['engine_frame_identities']
        if frames['left'] != frames['right']:
            raise ValueError('Stereo engine frame mismatch')
        count += stereo.audit_parent_record(output,parent,warps[eye])['raw_checked']
    if any(len(ids) != 2 or ids[0] != ids[1] for ids in transactions.values()):
        raise ValueError('Stereo transaction mismatch')
    if len({ids[0] for ids in transactions.values()}) != len(stereo.LIGHT_LEVELS):
        raise ValueError('Reused transaction across intensity states')
    if count != 110:
        raise ValueError('Expected 110 RAW images')
    return dict(raw_images=count, verdict='pass', hardware_calibrated=False,
                lighting_certified=require_lighting,
                scope='pixel derivation, calibrated rig pose, stereo joins, frozen time'
                      + (' and lighting stability' if require_lighting else '; lighting NOT certified'))


def capture_bounded(session, location, power):
    """Eight native pairs, no retries or integration; last pair is exported.

    The final comparison is observational, not a convergence certificate.
    """
    previous = None
    for _ in range(7):
        previous = session.capture(location, power)
    frame = session.capture(location, power)
    measurements = {eye: quality.metrics(previous[0][eye], frame[0][eye])
                    for eye in ('left', 'right')}
    return frame, dict(power_percent=power, native_pairs=8,
                       certified=False, final_pair_comparison=measurements)


def run_sweep(session, pose, output, policy, dataset_name='sim', offline_readbacks=None,
              decal_fallback_evidence=None, validation_mode='strict'):
    """Capture one arbitrary location. Caller must freeze and later restore world."""
    if validation_mode not in ('capture', 'strict'):
        raise ValueError('Unknown static validation mode')
    practical = validation_mode == 'capture'
    if practical and policy.get('native_samples_per_capture', 1) != 1:
        raise ValueError('Native sample integration requires strict mode')
    output = local_output(output)
    if output.exists():
        raise ValueError('Sweep output already exists')
    output.mkdir(parents=True)
    samples = policy.get('native_samples_per_capture', 1)
    if samples != 1:
        from integrated_stereo_capture import IntegratedStereoCapture
        session = IntegratedStereoCapture(session, output, samples)
    (output/'gate_evidence').mkdir()
    (output/'calibration').mkdir()
    rig_source = Path(session.calibration['source'])
    shutil.copy2(rig_source,output/'calibration/rig.json')
    if stereo.sha256_file(output/'calibration/rig.json') != session.calibration['source_sha256']:
        raise ValueError('Calibration changed since session initialization')
    location = dict(pose, id='scene', label='Controller-selected pose')
    manifest = dict(contract='spear.interactive_static_sweep.v1', status='in_progress',
        validation_mode=validation_mode,
        lighting_quality=dict(certified=False, status='not_certified'),
        bounded_capture_observations=[],
        dataset_name=dataset_name, locations=[location], light_levels_percent=list(stereo.LIGHT_LEVELS),
        calibration=session.calibration, overscan=session.warps['left']['overscan'],
        resolved_capture_policy=policy, parents=[],
        offline_lumen_quality_readback=offline_readbacks or {},
        runtime_decal_fallback=decal_fallback_evidence or [],
        geometry_evidence=dict(records=[]), freeze_evidence=dict(world_times=[]),
        convergence_evidence=[], repeat_evidence=[], residual_lighting_evidence=dict(records=[]),
        texture_warmup_evidence=[], limitations=['Synthetic ideal RGGB, not native FLIR acquisition',
            ('Matched radial beam fitted from supplied wall captures; sensor response and absolute hardware radiometry remain uncertified'
             if policy.get('matched_beacon') else 'Original beam profile; hardware beam/sensor radiometry uncertified'),
            'No five-category scene selection claim; this is the selected teleop pose'])
    write_json(output/'manifest.json',manifest)

    def save_pair(label, frame):
        linear,record,original = frame
        result = {}
        for eye in ('left','right'):
            result[eye] = {}
            for prefix,array in [('warped',linear[eye]),('renderer_original',original[eye])]:
                path = output/'gate_evidence'/f'{label}_{eye}_{prefix}.npy'
                np.save(path,np.asarray(array,dtype='<f2'),allow_pickle=False)
                result[eye][prefix] = str(path.relative_to(output))
                result[eye][prefix+'_sha256'] = stereo.sha256_file(path)
            if 'sample_integration' in record:
                result[eye]['sample_integration'] = record['sample_integration']
                result[eye]['runtime_record'] = record
        return result

    def settled(power, sweep):
        print(f'Static sweep: {sweep} {power}%',flush=True)
        try:
            window,stats = quality.converge(lambda:session.capture(location,power),policy)
        except quality.ConvergenceError as exc:
            manifest['failed_convergence'] = dict(power_percent=power,sweep=sweep,
                comparisons=exc.measurements,artifacts={str(i):save_pair(f'failed_{i}',f) for i,f in enumerate(exc.window)},
                runtime_records=[f[1] for f in exc.window])
            raise
        artifacts = {str(i):save_pair(f'{sweep}_{power}_{i}',f) for i,f in enumerate(window)}
        if sweep in ('ascending','descending'):
            manifest['convergence_evidence'].append(dict(location='scene',power_percent=power,sweep=sweep,
                artifacts=artifacts,runtime_records=[f[1] for f in window],**stats))
        return window[-1],artifacts['2']

    try:
        warmup = min(policy['main_view_warmup_frames'], 30) if practical else policy['main_view_warmup_frames']
        session.warmup(pose,warmup)
        manifest['texture_warmup_evidence'].append(dict(location='scene',frames=warmup))
        if practical:
            manifest['limitations'].append('Fixed settling only: temporal lighting, reverse sweep and dark recovery NOT certified')
        else:
            dark,dark_files = settled(0,'initial_dark')
        ascending = {}
        for power in stereo.LIGHT_LEVELS:
            if practical:
                print(f'Static capture: {power}% (bounded, lighting not certified)', flush=True)
                frame,observation = capture_bounded(session,location,power)
                manifest['bounded_capture_observations'].append(observation)
                files = None
            else:
                frame,files = settled(power,'ascending')
            linear,record,original = frame
            manifest['geometry_evidence']['records'].append(record)
            manifest['freeze_evidence']['world_times'].append(record['world_times'])
            ascending[power] = files
            for eye in ('left','right'):
                provenance = dict(record,eye=eye,dataset_name=f'{dataset_name}_scene',
                                  capture_runtime_evidence=record['capture_runtime_evidence'][eye])
                parent = stereo.export_parent(output,dataset_name,'scene',power,eye,linear[eye],
                                               provenance,original[eye],session.warps[eye])
                parent['capture_provenance'] = provenance
                manifest['parents'].append(parent)
            write_json(output/'manifest.json',manifest)
        for power in ([] if practical else reversed(stereo.LIGHT_LEVELS)):
            frame,files = settled(power,'descending')
            for eye in ('left','right'):
                reference = np.load(output/ascending[power][eye]['warped'],allow_pickle=False)
                m = quality.metrics(reference,frame[0][eye])
                if m['relative_mean_change'] > policy['repeat_relative_threshold'] or m['absolute_mean_change'] > policy['residual_absolute_threshold']:
                    raise ValueError(f'Reverse sweep differs at {power}%/{eye}: {m}')
            manifest['repeat_evidence'].append(dict(location='scene',power_percent=power,artifacts=files))
            if power == 0:
                manifest['residual_lighting_evidence']['records'].append(dict(location='scene',artifacts={
                    'off_reference':dark_files,'beacon_on':ascending[100],'off_transition_0':files}))
                for eye in ('left','right'):
                    if quality.metrics(dark[0][eye],frame[0][eye])['relative_mean_change'] > policy['dark_relative_threshold']:
                        raise ValueError('Dark baseline did not recover')
            write_json(output/'manifest.json',manifest)
        write_json(output/'manifest.json',manifest)
        audit = audit_sweep(output,allow_in_progress=True,require_lighting=not practical)
        manifest['status'] = 'complete'
        manifest['audit'] = audit
        manifest['lighting_quality'] = dict(certified=not practical,
            status='not_certified' if practical else 'strict_checks_passed')
        write_json(output/'manifest.json',manifest)
        stereo.write_browser(output)
    except BaseException as exc:
        manifest['status'],manifest['error'] = 'failed',repr(exc)
        write_json(output/'manifest.json',manifest)
        raise
    return output


class StaticSweepController:
    def __init__(self, instance, game, args, config, live_spot):
        self.instance,self.game,self.args,self.live_spot = instance,game,args,live_spot
        self.output = local_output(args.static_sweep_dir)
        self.output.mkdir(parents=True,exist_ok=True)
        self.calibration = stereo.load_calibration(args.static_rig_dir)
        config_dir = self.output/'sessions'/datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
        config_dir.mkdir(parents=True)
        config_path = config_dir/'resolved_config.yaml'
        config_path.write_text(config.dump())
        policy_args = static.parse_args(['--stage','preflight','--output-dir',str(self.output),
            '--user-config',str(config_path),'--capture-binary',config.SPEAR.INSTANCE.EDITOR_EXECUTABLE]
            + (['--temporal-ao-quality'] if getattr(args, 'static_offline_quality', False) else [])
            + (['--sewer-decal-fallback'] if getattr(args, 'sewer_decal_fallback', False) else []))
        policy_args.matched_beacon=getattr(args,'matched_beacon',False)
        policy_args.beacon_power_curve=getattr(args,'beacon_power_curve',None)
        policy_args.matched_beacon_asset=getattr(args,'matched_beacon_asset',None)
        self.policy = static._resolved_capture_policy(policy_args)
        samples = getattr(args, 'static_samples', 1)
        if getattr(args, 'static_validation_mode', 'capture') == 'capture' and samples != 1:
            raise ValueError('--static-samples > 1 requires --static-validation-mode strict')
        if samples != 1:
            if not 2 <= samples <= 512:
                raise ValueError('Static sampling requires 1 or 2..512 samples')
            self.policy['native_samples_per_capture'] = samples
            # Three independent blocks, not overlapping moving averages. The
            # numerical thresholds stay unchanged; bound diagnostic disk use.
            self.policy['lumen_settle_captures'] = 3
            self.policy['max_settle_captures'] = 8
            source = Path(__file__).with_name('integrated_stereo_capture.py')
            self.policy['implementation_sha256'][str(source)] = stereo.sha256_file(source)
        self.policy['render_dependencies_sha256'] = static._render_dependencies(policy_args, config=config)
        self.policy['live_config_sha256'] = hashlib.sha256(config.dump().encode()).hexdigest()
        self.policy['implementation_sha256'][str(Path(__file__))] = stereo.sha256_file(__file__)
        settings_source = Path(__file__).with_name('static_render_settings.py')
        self.policy['implementation_sha256'][str(settings_source)] = stereo.sha256_file(settings_source)
        self.counter = 0

    def capture(self, viewport_desc):
        pose = dict(location={k.lower():v for k,v in viewport_desc['camera_location'].items()},
                    rotation={k.lower():v for k,v in viewport_desc['camera_rotation'].items()})
        self.counter += 1
        name = datetime.now(timezone.utc).strftime('scene_%Y%m%d_%H%M%S_%f')
        output = self.output/name
        session = StereoCaptureSession(self.instance,self.game,self.calibration,self.args)
        settings = StaticRenderSettings(self.instance, self.game, self.policy.get('offline_lumen_cvars', {}))
        previous_light = None
        try:
            with self.instance.begin_frame():
                if self.live_spot is not None:
                    previous_light = dict(intensity=self.live_spot.get_property_value('Intensity',as_value=True),
                        visible=self.live_spot.get_property_value('bVisible',as_value=True))
                    self.live_spot.SetIntensity(NewIntensity=0.)
                    self.live_spot.SetVisibility(bNewVisibility=False,bPropagateToChildren=True)
            with self.instance.end_frame(single_step=True):
                pass
            readbacks = settings.apply()
            session.open(pose)
            session.set_paused(True)
            result = run_sweep(session,pose,output,self.policy,offline_readbacks=readbacks,
                validation_mode=getattr(self.args, 'static_validation_mode', 'capture'),
                decal_fallback_evidence=getattr(self.args, 'runtime_decal_fallback_evidence', []))
        finally:
            try:
                session.close()
            finally:
                try:
                    settings.restore()
                finally:
                    with self.instance.begin_frame():
                        if previous_light is not None:
                            self.live_spot.SetIntensity(NewIntensity=previous_light['intensity'])
                            self.live_spot.SetVisibility(bNewVisibility=previous_light['visible'],bPropagateToChildren=True)
                    with self.instance.end_frame(single_step=False):
                        pass
        # The simulator has been restored before any collection-page work.
        # A viewer failure must not relabel an already verified capture as bad.
        try:
            write_collection(self.output)
        except (OSError, ValueError) as exc:
            print(f'Sweep saved; collection viewer could not refresh: {exc}', flush=True)
        return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Independently audit a completed interactive stereo sweep')
    parser.add_argument('output',type=Path)
    parser.add_argument('--pixels-only', action='store_true',
                        help='Verify pixels, rig, stereo joins and frozen time without certifying lighting')
    audit_args = parser.parse_args()
    print(json.dumps(audit_sweep(audit_args.output,require_lighting=not audit_args.pixels_only),indent=2))
