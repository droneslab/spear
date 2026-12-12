# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""CPU capture replay, explicit native benchmark plans and dataset comparison."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import shlex
import sys
import time

import numpy as np


def write_json(path, value):
    print(f'Writing {path}', flush=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def record(index):
    return {'location':'replay', 'power_percent':50, 'rig_pose':{},
            'actual_eye_transforms':{}, 'actual_light_transform':{},
            'actual_light_properties':{}, 'actual_intensity_cd':50,
            'actual_intensity_units':'Candelas', 'actual_inner_half_angle_degrees':26,
            'actual_outer_half_angle_degrees':30, 'effective_projection':{},
            'engine_frame_identities':{'left':index, 'right':index},
            'transaction_identity':index,
            'world_times':{eye:{'state':'verified', 'actual':0.0} for eye in ('left','right')}}


class ReplaySession:
    def __init__(self, buffers, warps):
        self.buffers, self.warps, self.index = buffers, warps, 0

    def capture(self, pose, power, *, pixels='linear'):
        import sewer_stereo_raw as stereo
        originals = {}
        for eye, buffer in self.buffers.items():
            if pixels != 'discard':
                originals[eye] = buffer.copy()
                originals[eye][0,0,:3] = self.index/16.0
        linear = None
        if pixels == 'linear':
            linear = {eye:stereo.warp_linear_rgb(originals[eye], self.warps[eye]) for eye in originals}
        self.index += 1
        return linear, record(self.index), originals


def same_replay_outputs(baseline, candidate):
    for part in (0,2):
        for eye in ('left','right'):
            if baseline[part][eye].tobytes() != candidate[part][eye].tobytes():
                raise ValueError('CPU replay pixels changed')
    if baseline[1] != candidate[1] or baseline[3] != candidate[3]:
        raise ValueError('CPU replay provenance changed')


def replay(output, rig, repeats=3):
    import cv2
    import sewer_stereo_raw as stereo
    from sequence_sampling import capture_mean
    cv2.setNumThreads(2)
    calibration = stereo.load_calibration(rig)
    warps = {eye:stereo.lens_warp(calibration['cameras']['flir_' + eye], 1.12, 2) for eye in ('left','right')}
    random = np.random.default_rng(74)
    buffers = {eye:random.random((warp['height'],warp['width'],4), dtype=np.float32).astype('<f2') for eye,warp in warps.items()}
    timings = {'baseline':[], 'optimized':[]}
    for repeat in range(repeats):
        results = {}
        modes = (False,True) if repeat%2 == 0 else (True,False)
        for optimized in modes:
            name = 'optimized' if optimized else 'baseline'
            started = time.perf_counter()
            results[name] = capture_mean(ReplaySession(buffers, warps), {}, 50, 8, original_only=optimized)
            timings[name].append(time.perf_counter() - started)
        same_replay_outputs(results['baseline'], results['optimized'])
    report = {'contract':'spear.component_cpu_benchmark.v1', 'native_runtime_tested':False,
              'scope':'Synthetic FP16 buffers with real calibration and generated frozen-world records. CPU copies, lens correction, hashing and integration only. GPU rendering, readback and disk writes excluded.',
              'samples':8, 'repeats':repeats, 'native_output_size':[1920,1200],
              'render_scale':2, 'byte_identical_pixels_and_evidence':True,
              'seconds':timings, 'median_seconds':{k:statistics.median(v) for k,v in timings.items()}}
    report['median_cpu_speedup'] = report['median_seconds']['baseline']/report['median_seconds']['optimized']
    write_json(output/'cpu-benchmark.json', report)
    return report


def normal_angles(baseline, candidate, valid):
    a = baseline[valid].astype(np.float64)
    b = candidate[valid].astype(np.float64)
    denominator = np.linalg.norm(a,axis=-1)*np.linalg.norm(b,axis=-1)
    angles = np.degrees(np.arccos(np.clip(np.sum(a*b,axis=-1)/np.maximum(denominator,1.e-12),-1,1)))
    angles[np.all(a == b,axis=-1) & (denominator > 0)] = 0
    return angles


def comparison(baseline, candidate, indices=None):
    from spear_component_sequence import ComponentSequence
    from clid_component_reconstruction import psnr
    import cv2
    from clid_component_reconstruction import shared_renderer
    baseline_root, candidate_root = Path(baseline).resolve(), Path(candidate).resolve()
    baseline_manifest = json.loads((baseline_root/'manifest.json').read_text())
    candidate_manifest = json.loads((candidate_root/'manifest.json').read_text())
    old_route, new_route = baseline_manifest['route'], candidate_manifest['route']
    old_frames, new_frames = baseline_manifest['frames'], candidate_manifest['frames']
    indices = list(range(len(new_frames))) if indices is None else list(indices)
    if not indices or any(type(i) is not int or i < 0 or i >= len(new_frames) for i in indices):
        raise ValueError('Invalid comparison indices')
    subset = old_route['sha256'] != new_route['sha256']
    if subset:
        mapping = new_route.get('source_frame_indices', [])
        if new_route.get('source_route_sha256') != old_route['sha256'] or len(mapping) != len(new_route['samples']):
            raise ValueError('Comparison requires the same immutable route or an explicit source subset')
        if any(type(i) is not int or i < 0 or i >= len(old_frames) for i in mapping):
            raise ValueError('Invalid source frame mapping')
    else:
        if len(old_frames) != len(new_frames):
            raise ValueError('Comparison requires matching frame counts')
        mapping = list(range(len(new_frames)))
    baseline_indices = [mapping[i] for i in indices]
    old = ComponentSequence(baseline_root,verify_indices=baseline_indices)
    new = ComponentSequence(candidate_root,verify_indices=indices)
    if old.manifest != baseline_manifest or new.manifest != candidate_manifest:
        raise ValueError('Comparison manifest changed while selecting frames')
    for index in indices:
        original = mapping[index]
        a, b = old.frames[original], new.frames[index]
        if a['pose'] != b['pose']:
            raise ValueError('Mapped pose differs')
        if subset:
            source_sample, candidate_sample = old_route['samples'][original], new_route['samples'][index]
            if (a['pose'] != source_sample['pose'] or b['pose'] != candidate_sample['pose'] or a['timestamp_ns'] != source_sample['timestamp_ns'] or b['timestamp_ns'] != candidate_sample['timestamp_ns']
                or candidate_sample['index'] != index or source_sample['index'] != original or b['timestamp_ns'] != round(index*1.e9/new_route['fps'])):
                raise ValueError('Mapped frame does not bind its route pose or timestamp')
        elif a['timestamp_ns'] != b['timestamp_ns']:
            raise ValueError('Pose or timestamp differs')
    from skimage.metrics import structural_similarity
    renderer = shared_renderer('/home/yashturkar/Workspace/VSLAM-LAB')
    rows, geometry_rows, references = [], [], []
    for index in indices:
        original = mapping[index]
        for eye in ('left','right'):
            old_values, new_values = old.components(original,eye), new.components(index,eye)
            load = lambda sequence,name:np.load(sequence.root/sequence.frames[original if sequence is old else index]['artifacts'][eye + '_' + name]['path'],allow_pickle=False)
            ra,rb = load(old,'reference'),load(new,'reference')
            reference_equal = np.array_equal(ra,rb)
            references.append({'index':index,'baseline_index':original,'eye':eye,'light_percent':50,'exposure_us':4000,'gain_db':12,
                               'byte_identical':reference_equal,'raw_psnr_db':None if reference_equal else float(psnr(ra,rb,65535)),
                               'absolute_dn_q95':float(np.quantile(abs(ra.astype(np.int32)-rb.astype(np.int32)),.95))})
            za,zb = load(old,'depth'),load(new,'depth')
            ma,mb = load(old,'valid').astype(bool),load(new,'valid').astype(bool)
            na,nb = load(old,'normals').astype(np.float32),load(new,'normals').astype(np.float32)
            joint = ma & mb
            angles = normal_angles(na,nb,joint)
            geometry_rows.append({'index':index,'baseline_index':original,'eye':eye,'baseline_valid_fraction':float(ma.mean()),'candidate_valid_fraction':float(mb.mean()),'mask_disagreement_fraction':float(np.mean(ma != mb)),
                                  'depth_absolute_error_q95_m':float(np.quantile(abs(za[joint]-zb[joint]),.95)) if joint.any() else None,
                                  'normal_angle_q95_degrees':float(np.quantile(angles,.95)) if joint.any() else None})
            for power in range(10,101,10):
                for exposure in (250,1000,4000,16667,66667):
                    ev = float(np.log2(exposure/4000.0))
                    a = renderer.synthetic_bayer(old_values,old.manifest['response'],power/100,ev)
                    b = renderer.synthetic_bayer(new_values,new.manifest['response'],power/100,ev)
                    display = lambda x:cv2.resize(renderer.display_bayer(x),(960,600),interpolation=cv2.INTER_AREA)
                    diff = abs(a.astype(np.int32) - b.astype(np.int32))
                    equal = np.array_equal(a,b)
                    rows.append({'index':index,'baseline_index':original,'eye':eye,'light_percent':power,'exposure_us':exposure,
                                 'byte_identical':equal,'raw_psnr_db':None if equal else float(psnr(a,b,65535)),
                                 'display_ssim':float(structural_similarity(display(a),display(b),data_range=255,channel_axis=2,gaussian_weights=True,sigma=1.5,use_sample_covariance=False)),
                                 'absolute_dn_q95':float(np.quantile(diff,.95)), 'absolute_dn_max':int(diff.max())})
    return {'contract':'spear.component_comparison.v1','positions':indices,'baseline_indices':baseline_indices,'source_route_sha256':old_route['sha256'],'comparisons':rows,
            'manifest_header_verification':'all_frames',
            'artifact_verification':{'baseline':{'scope':old.verification_scope,'indices':old.verified_indices},'candidate':{'scope':new.verification_scope,'indices':new.verified_indices}},
            'output_size':old.manifest['image_size'],'direct_reference_comparisons':references,'geometry':geometry_rows,'baseline':str(old.root),'candidate':str(new.root),'display':'Shared VSLAM display_bayer fixed transform, RGB resized to 960x600. RAW unchanged.',
            'psnr_identical_convention':'null RAW PSNR with byte_identical=true denotes infinite PSNR',
            'all_pixels_identical':all(r['byte_identical'] for r in rows),
            'scope':'All 50 reconstructed states for both eyes at selected positions. No new native renders or automatic quality acceptance.'}


def native_plan(routes, output):
    from component_sequence_pipeline import load_route
    plans = []
    for route_path in routes:
        route = load_route(route_path)
        count = len(route['samples'])
        indices = sorted(set(int(round(i)) for i in np.linspace(0,count-1,min(12,count))))
        start = max(0,(count - min(30,count))//2)
        plans.append({'route':str(Path(route_path).resolve()),'route_sha256':route['sha256'],
                      'representative_indices':indices,'continuous_indices':list(range(start,start + min(30,count))),
                      'note':'Use identical route coordinates for baseline and candidate. Capture representative indices as separate fixed-pose pilots, never connect nonadjacent points without collision validation.'})
    report = {'contract':'spear.component_benchmark_plan.v1','executed':False,'routes':plans,
              'recipe':{'render_scale':2,'samples':8,'viewport_warmup':30,'off_warmup':64},
              'required_runs':['baseline','CPU optimized','asynchronous storage','native render-only warmup','native integration when available'],
              'required_measurements':['stage wall time','end-to-end audit time','GPU utilization','CPU utilization','peak RAM','peak VRAM','storage bytes','RAW PSNR','fixed-display SSIM','stereo geometry differences'],
              'quality_acceptance':'Byte-identical deterministic CPU outputs. Compare native differences against repeated baseline variability. No automatic numerical quality threshold is introduced.'}
    write_json(output/'native-benchmark-plan.json', report)
    return report


def native_plugin_sha256(pipeline):
    path = pipeline.parents[2]/'cpp/unreal_projects/SpearSim/Binaries/Linux/libUnrealEditor-SpUnrealTypes.so'
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def native(routes, output, baseline_source, warmup_mode='readback', positions=30, start_index=None, max_seconds=7200):
    from component_sequence_pipeline import load_route,digest
    if len(routes) != 1:
        raise ValueError('A native benchmark accepts exactly one explicit route')
    if not baseline_source:
        raise ValueError('A native benchmark requires an explicit baseline source snapshot')
    if warmup_mode not in ('readback','render-only') or positions < 1 or max_seconds <= 0:
        raise ValueError('Invalid native benchmark configuration')
    original = load_route(routes[0])
    count = len(original['samples'])
    if positions > count:
        raise ValueError('Native benchmark exceeds available route positions')
    start = max(0,(count - positions)//2) if start_index is None else start_index
    if start < 0 or start + positions > count:
        raise ValueError('Native benchmark range is outside the route')
    route = copy.deepcopy(original)
    route.pop('sha256')
    route['samples'] = route['samples'][start:start + positions]
    for i,sample in enumerate(route['samples']):
        sample['index'] = i
        sample['timestamp_ns'] = round(i*1.e9/route['fps'])
    route['duration_seconds'] = positions/route['fps']
    route['source_route_sha256'] = original['sha256']
    route['source_frame_indices'] = list(range(start,start + positions))
    route['preview_paths'] = []
    points = [np.asarray([sample['pose']['location'][key] for key in 'xyz']) for sample in route['samples']]
    route['motion_summary'] = {'distance_m':float(sum(np.linalg.norm(b - a) for a,b in zip(points,points[1:]))/100),
                               'turn_samples':sum(sample.get('motion') == 'turn' for sample in route['samples']),
                               'speed_mps_is_nominal_maximum':True}
    route['sha256'] = digest(route)
    source = Path(baseline_source).expanduser().resolve()
    baseline = source/'examples/flashlight/component_sequence_pipeline.py'
    if not baseline.is_file():
        baseline = source/'component_sequence_pipeline.py'
    candidate = Path(__file__).resolve().parent/'component_sequence_pipeline.py'
    if not baseline.is_file():
        raise ValueError('Baseline source snapshot lacks the capture pipeline')
    for name in ('baseline','candidate'):
        if (output/name).exists():
            raise ValueError('Native benchmark capture directories must be fresh')
    path = output/'benchmark-route.json'
    write_json(path,route)
    runs = []
    began = time.perf_counter()
    for name,pipeline in (('baseline',baseline),('candidate',candidate)):
        folder = output/name
        argv = [sys.executable,str(pipeline),'collect','--route',str(path),'--output',str(folder),'--max-seconds',str(max_seconds)]
        if name == 'candidate':
            argv += ['--warmup-mode',warmup_mode]
        # Apply the same independent verification to both implementations.
        audit = [sys.executable,str(candidate),'audit','--output',str(folder)]
        phases = {}
        for phase,command in (('collect',argv),('audit',audit)):
            print(shlex.join(command),flush=True)
            write_json(output/'native-status.json',{'status':'running','implementation':name,'phase':phase,'command':command,'route_sha256':route['sha256']})
            started = time.perf_counter()
            try:
                with (output/(name + '-' + phase + '.log')).open('w') as stream:
                    from component_sequence_measurements import ResourceMonitor
                    with ResourceMonitor(output/(name + '-' + phase + '-resources.jsonl')):
                        subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT,check=True)
            except BaseException as error:
                write_json(output/'native-status.json',{'status':'failed','implementation':name,'phase':phase,'error':str(error)})
                raise
            phases[phase] = time.perf_counter() - started
        runs.append({'implementation':name,'source':str(pipeline),'seconds':phases})
    try:
        comparison_started = time.perf_counter()
        comparison_report = comparison(output/'baseline',output/'candidate')
        comparison_seconds = time.perf_counter() - comparison_started
        write_json(output/'comparison.json',comparison_report)
    except BaseException as error:
        write_json(output/'native-status.json',{'status':'failed','phase':'comparison','error':str(error)})
        raise
    report = {'contract':'spear.component_native_benchmark.v1','native_runtime_tested':True,'route_sha256':route['sha256'],
              'source_route_sha256':original['sha256'],'source_frame_indices':route['source_frame_indices'],
              'positions_per_run':positions,'candidate_warmup_mode':warmup_mode,'runs':runs,
              'comparison_seconds':comparison_seconds,
              'audit_scope':'Same independent committed-data auditor for both implementations',
              'native_plugin_sha256':{name:native_plugin_sha256(source) for name,source in (('baseline',baseline),('candidate',candidate))},
              'total_wall_seconds':time.perf_counter() - began,'comparison':str(output/'comparison.json'),
              'quality_accepted':False,'limitation':'Requires review against repeated baseline renderer variability. Benchmark completion alone does not accept image quality.'}
    write_json(output/'native-benchmark.json',report)
    from component_sequence_comparison_viewer import publish
    publish(output,comparison_report,report)
    write_json(output/'native-status.json',{'status':'complete','report':str(output/'native-benchmark.json'),'quality_accepted':False})
    return report


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--route',nargs='+')
    parser.add_argument('--output',required=True)
    parser.add_argument('--mode',default='replay')
    parser.add_argument('--baseline-source')
    parser.add_argument('--warmup-mode',default='readback')
    parser.add_argument('--positions',type=int,default=30)
    parser.add_argument('--start-index',type=int)
    parser.add_argument('--max-seconds',type=float,default=7200)
    parser.add_argument('--rig',default='/home/yashturkar/Downloads/camera-rig_20260816_145419')
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--baseline')
    parser.add_argument('--candidate')
    parser.add_argument('--indices')
    args = parser.parse_args(argv)
    if args.mode not in ('replay','compare','plan','native') or args.repeats < 1:
        raise ValueError('Invalid benchmark mode or repeats')
    output = Path(args.output).expanduser().resolve()
    if output.is_relative_to('/mnt/share/nas'):
        raise ValueError('NAS is read-only')
    output.mkdir(parents=True,exist_ok=True)
    if args.mode == 'replay':
        result = replay(output,args.rig,args.repeats)
    elif args.mode == 'compare':
        if not args.baseline or not args.candidate:
            raise ValueError('Comparison requires baseline and candidate datasets')
        indices = None if args.indices is None else [int(v) for v in args.indices.split(',')]
        result = comparison(args.baseline,args.candidate,indices)
        write_json(output/'comparison.json', result)
        from component_sequence_comparison_viewer import publish
        publish(output,result)
    elif args.mode == 'plan':
        if not args.route:
            raise ValueError('Native benchmark plan requires routes')
        result = native_plan(args.route,output)
    else:
        if not args.route:
            raise ValueError('Native benchmark requires an explicit route')
        result = native(args.route,output,args.baseline_source,args.warmup_mode,args.positions,args.start_index,args.max_seconds)
    print(json.dumps({k:v for k,v in result.items() if k != 'comparisons'},indent=2),flush=True)


if __name__ == '__main__':
    main()
