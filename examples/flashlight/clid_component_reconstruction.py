# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Compare held-out direct simulator renders with compact light components."""

import argparse
import csv
import hashlib
from html import escape
from http.server import ThreadingHTTPServer
import importlib
import json
import math
from pathlib import Path
import sys
import time
from urllib.parse import unquote, urlsplit

import cv2
import numpy as np

import clid_parent_checkpoint as parents
import clid_sensor_response as response


KEYS = ('A', 'F', 'C1', 'C2')
FIT_POWERS = (0, 30, 70, 100)
HELDOUT_POWERS = (10, 20, 40, 50, 60, 80, 90)
EXPOSURES = (250, 1000, 4000, 16667, 66667)


def packed_signal(rgb):
    image = np.asarray(rgb, dtype=np.float32)
    value = np.stack((image[0::2,0::2,0], image[0::2,1::2,1],
                      image[1::2,0::2,1], image[1::2,1::2,2]))
    return np.maximum(value, 0)*np.float32(4096.0/65535.0)


def fit_components(anchors, corrected=True):
    ambient = anchors[0].astype(np.float32)
    flash = anchors[100].astype(np.float32) - ambient
    if corrected:
        powers = np.array([0.3, 0.7], dtype=np.float64)
        weights = powers*(1.0 - powers)
        design = np.column_stack((weights, weights*(2.0*powers - 1.0)))
        residuals = np.stack([ anchors[p] - ambient - np.float32(p/100.0)*flash for p in (30, 70) ])
        correction = (np.linalg.inv(design)@residuals.reshape(2, -1)).reshape(residuals.shape).astype(np.float32)
        return dict(zip(KEYS, (ambient, flash, correction[0], correction[1])))
    else:
        return dict(zip(KEYS, (ambient, flash, np.zeros_like(ambient), np.zeros_like(ambient))))


def psnr(reference, reconstructed, data_range):
    difference = reference.astype(np.float64) - reconstructed.astype(np.float64)
    mse = float(np.mean(difference*difference))
    if mse == 0:
        return None
    else:
        return float(10.0*math.log10(data_range*data_range/mse))


def shared_renderer(root):
    root = Path(root).resolve()
    sys.path.insert(0, str(root))
    renderer = importlib.import_module('Utilities.clid_renderer')
    if Path(renderer.__file__).resolve() != root/'Utilities/clid_renderer.py':
        raise ValueError('Shared renderer resolved from a different checkout')
    return renderer


def write_json(path, value):
    print(f'Writing {path}', flush=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def write_image(path, rgb):
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f'Writing {path}', flush=True)
    if not cv2.imwrite(str(path), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 3]):
        raise ValueError(f'Could not write {path}')


def load_checked(path, digest):
    if parents.sha256_file(path) != digest:
        raise ValueError(f'Input checksum mismatch: {path}')
    return np.load(path, allow_pickle=False)


def scene_inputs(root):
    manifest = json.loads((root/'dataset/run_manifest.json').read_text())
    selected = []
    for environment in ('sewer', 'museum', 'shopping_mall_scene'):
        rows = [ row for row in manifest['scenes'] if row['environment_id'] == environment and row['state'] == 'complete' ]
        row = rows[len(rows)//2]
        path = (root/'dataset'/row['path']).resolve()
        if not path.is_relative_to((root/'dataset').resolve()):
            raise ValueError('Scene escapes dataset root')
        selected.append((path, json.loads((path/'scene.json').read_text())))
    return selected


def summarize(rows):
    result = []
    for model in ('two_anchor_fp16', 'four_component_fp16'):
        for environment in ('all', 'sewer', 'museum', 'shopping_mall_scene'):
            selected = [ r for r in rows if r['model'] == model and r['held_out']
                         and (environment == 'all' or r['environment'] == environment) ]
            value = {'model':model, 'environment':environment, 'comparisons':len(selected)}
            for name in ('raw_psnr_db', 'rgb_psnr_db', 'rgb_ssim', 'linear_relative_rmse_percent'):
                values = [ r[name] for r in selected if r[name] is not None ]
                value[name] = dict(zip(('min','median','max'), map(float, np.percentile(values, [0,50,100])))) if values else None
            result.append(value)
    return result


def run(args):
    from skimage.metrics import structural_similarity

    cv2.setNumThreads(2)
    output = Path(args.output).resolve()
    plan = json.loads((output/'plan.json').read_text())
    if (output/'results.json').exists():
        raise ValueError('Results already exist; choose a fresh experiment directory')
    root = Path(args.dataset_root).resolve()
    renderer = shared_renderer(args.vslam_root)
    calibration = {'power_response':{'commanded':[0.0,1.0], 'effective':[0.0,1.0]},
                   'reference':{'exposure_us':4000},
                   'response':{'bayer_alpha':dict.fromkeys(('R','G1','G2','B'), 1.0)}}
    start = time.monotonic()
    rows, inputs, controls = [], [], []
    selected = scene_inputs(root)
    write_json(output/'input-selection.json', [{'path':str(p), 'scene_sha256':parents.sha256_file(p/'scene.json')} for p, _ in selected])
    print(f'Writing comparison images under {output}/images', flush=True)
    for scene_number, (scene_path, record) in enumerate(selected):
        scene_key = str(scene_number)
        store = parents.ParentCheckpoint(scene_path, record['parent_checkpoint_identity'],
                                         record['schedule']['width'], record['schedule']['height'])
        truth = { eye:{} for eye in ('left','right') }
        capture_index = { (c['power_percent'], c['exposure_us'], c['eye']):c for c in record['captures'] if c['gain_db'] == 12 }
        reference_record = None
        for power in range(0, 101, 10):
            loaded = store.load(power)
            if loaded is None:
                raise ValueError(f'Missing direct parent: {scene_path}, P{power}')
            linear, parent_record, sampling, checkpoint = loaded
            if reference_record is None:
                reference_record = parent_record
            else:
                parents.require_same_scene_state(reference_record, parent_record)
            for eye in ('left','right'):
                truth[eye][power] = packed_signal(linear[eye])
                inputs.append({'path':str(scene_path/checkpoint['path']), 'sha256':checkpoint['sha256'],
                               'eye':eye, 'eye_parent_sha256':checkpoint['eye_parent_sha256'][eye]})
                # Independently recover saved RAW using the original synthetic response.
                if power == 50:
                    capture = capture_index[(power, 4000, eye)]
                    saved = load_checked(scene_path/capture['path'], capture['sha256'])
                    regenerated = response.rggb_from_linear(linear[eye], 4000, 12)
                    if not np.array_equal(saved, regenerated):
                        raise ValueError('Original parent does not reproduce direct RAW reference')
            del loaded, linear
        for eye in ('left','right'):
            models = {}
            for corrected, name in ((False,'two_anchor_fp16'), (True,'four_component_fp16')):
                coefficients = fit_components({ p:truth[eye][p] for p in FIT_POWERS }, corrected)
                destination = output/'components'/f'{scene_key}-{eye}-{name}.npz'
                destination.parent.mkdir(exist_ok=True)
                print(f'Writing {destination}', flush=True)
                np.savez_compressed(destination, **coefficients)
                quantized = { key:value.astype(np.float16) for key,value in coefficients.items() }
                if not all(np.isfinite(v).all() for v in quantized.values()):
                    raise ValueError('Nonfinite FP16 coefficients')
                models[name] = quantized
                del coefficients
            for power in range(10, 101, 10):
                direct_signal = truth[eye][power]
                for exposure in EXPOSURES:
                    if time.monotonic() - start > plan['limits']['wall_seconds']:
                        raise TimeoutError('Experiment CPU wall budget exceeded')
                    capture = capture_index[(power, exposure, eye)]
                    direct_raw = load_checked(scene_path/capture['path'], capture['sha256'])
                    inputs.append({'path':str(scene_path/capture['path']), 'sha256':capture['sha256']})
                    ev = math.log2(exposure/4000.0)
                    # Shared response adapter control, separate from interpolation errors.
                    adapter_raw = renderer.bayer_from_linear(direct_signal*np.float32(exposure/4000.0), calibration)
                    max_error = int(np.max(np.abs(adapter_raw.astype(np.int32) - direct_raw.astype(np.int32))))
                    if max_error > 1:
                        raise ValueError(f'Response adapter differs by more than one DN: {max_error}')
                    controls.append({'scene':scene_key, 'eye':eye, 'power':power, 'exposure':exposure,
                                     'adapter_max_abs_dn':max_error})
                    direct_rgb = cv2.cvtColor(renderer.display_bayer(direct_raw), cv2.COLOR_BGR2RGB)
                    direct_rgb = cv2.resize(direct_rgb, (960,600), interpolation=cv2.INTER_AREA)
                    prefix = f'{scene_key}-{eye}-p{power}-e{exposure}'
                    direct_image = f'images/{prefix}-direct.png'
                    write_image(output/direct_image, direct_rgb)
                    target_signal = direct_signal.astype(np.float64)*(exposure/4000.0)
                    target_energy = float(np.mean(target_signal*target_signal))
                    for name, components in models.items():
                        predicted_signal = renderer.linear_bayer(components, calibration, power/100.0, ev)
                        predicted_raw = renderer.bayer_from_linear(predicted_signal, calibration)
                        predicted_rgb = cv2.cvtColor(renderer.display_bayer(predicted_raw), cv2.COLOR_BGR2RGB)
                        predicted_rgb = cv2.resize(predicted_rgb, (960,600), interpolation=cv2.INTER_AREA)
                        mse = float(np.mean((predicted_signal.astype(np.float64) - target_signal)**2))
                        relative = 100.0*math.sqrt(mse/target_energy) if target_energy > 0 else None
                        rgb_ssim = float(structural_similarity(direct_rgb, predicted_rgb, data_range=255,
                            channel_axis=2, gaussian_weights=True, sigma=1.5, use_sample_covariance=False))
                        reconstructed_image = f'images/{prefix}-{name}.png'
                        difference_image = f'images/{prefix}-{name}-difference.png'
                        write_image(output/reconstructed_image, predicted_rgb)
                        difference = np.max(np.abs(direct_rgb.astype(np.int16) - predicted_rgb.astype(np.int16)), axis=2)
                        heatmap = cv2.applyColorMap(np.minimum(difference*8,255).astype(np.uint8), cv2.COLORMAP_MAGMA)
                        write_image(output/difference_image, cv2.cvtColor(heatmap, cv2.COLOR_BGR2RGB))
                        rows.append({'scene':scene_key, 'scene_id':record['scene_id'], 'environment':record['environment_id'],
                                     'eye':eye, 'power':power, 'exposure':exposure, 'gain_db':12, 'model':name,
                                     'held_out':power in HELDOUT_POWERS,
                                     'raw_psnr_db':psnr(direct_raw, predicted_raw, 65535),
                                     'rgb_psnr_db':psnr(direct_rgb, predicted_rgb, 255), 'rgb_ssim':rgb_ssim,
                                     'linear_relative_rmse_percent':relative,
                                     'direct_clipped_fraction':float(np.mean(direct_raw == 65535)),
                                     'direct_image':direct_image, 'reconstructed_image':reconstructed_image,
                                     'difference_image':difference_image})
                print(f'{record["environment_id"]} {eye} P{power}: completed {len(rows)} comparisons', flush=True)
                write_json(output/'progress.json', {'comparisons':len(rows), 'elapsed_seconds':time.monotonic() - start})
            del models
        del truth
    if parents.sha256_file(Path(renderer.__file__)) != renderer.LOADED_SHA256:
        raise ValueError('Shared renderer changed during experiment')
    result = {'contract':plan['contract'], 'complete':True, 'plan':plan, 'calibration':calibration,
              'shared_renderer':str(Path(renderer.__file__).resolve()), 'shared_renderer_sha256':renderer.LOADED_SHA256,
              'script_sha256':parents.sha256_file(Path(__file__)), 'metrics':rows, 'summary':summarize(rows),
              'controls':{'checked_direct_arrays':len(controls), 'max_adapter_abs_dn':max(c['adapter_max_abs_dn'] for c in controls)},
              'elapsed_seconds':time.monotonic() - start}
    write_json(output/'inputs.json', inputs)
    write_json(output/'adapter-controls.json', controls)
    write_json(output/'results.json', result)
    with (output/'metrics.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    template = Path(__file__).with_name('clid_component_comparison.html').read_text()
    initial = next(r for r in rows if r['model'] == 'four_component_fp16' and r['scene'] == '0'
                   and r['eye'] == 'left' and r['power'] == 50 and r['exposure'] == 1000)
    replacements = {'DIRECT':initial['direct_image'], 'RECONSTRUCTED':initial['reconstructed_image'],
                    'DIFFERENCE':initial['difference_image'],
                    'RAW_PSNR':f"{initial['raw_psnr_db']:.2f}", 'RGB_PSNR':f"{initial['rgb_psnr_db']:.2f}",
                    'SSIM':f"{initial['rgb_ssim']:.5f}", 'LINEAR_ERROR':f"{initial['linear_relative_rmse_percent']:.3f}",
                    'REPORT':json.dumps(result, allow_nan=False).replace('<','\\u003c')}
    summary_rows = []
    for row in result['summary']:
        values = [row['environment'], row['model'], row['comparisons'],
                  f"{row['raw_psnr_db']['median']:.2f} / {row['raw_psnr_db']['min']:.2f}",
                  f"{row['rgb_ssim']['median']:.5f} / {row['rgb_ssim']['min']:.5f}",
                  f"{row['linear_relative_rmse_percent']['median']:.3f} / {row['linear_relative_rmse_percent']['max']:.3f}"]
        summary_rows.append('<tr>' + ''.join('<td>' + escape(str(v)) + '</td>' for v in values) + '</tr>')
    replacements['SUMMARY_ROWS'] = ''.join(summary_rows)
    for key,value in replacements.items():
        template = template.replace('{{' + key + '}}', value)
    print(f'Writing {output}/index.html', flush=True)
    (output/'index.html').write_text(template)
    size = sum(p.stat().st_size for p in output.rglob('*') if p.is_file())
    if size > plan['limits']['output_bytes']:
        raise ValueError('Experiment output budget exceeded')
    write_json(output/'completion.json', {'passed':True, 'comparisons':len(rows),
        'heldout_comparisons':sum(r['held_out'] for r in rows), 'output_bytes':size,
        'results_sha256':parents.sha256_file(output/'results.json'), 'elapsed_seconds':time.monotonic() - start})
    print(json.dumps(result['summary'], indent=2), flush=True)


def serve(args):
    import clid_pilot_viewer as viewer

    report = Path(args.output).resolve()
    base = viewer.handler_for(viewer.PilotStore(args.dataset_root))

    class Handler(base):
        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path in ('/comparison', '/comparison/') or parsed.path.startswith('/comparison/'):
                relative = unquote(parsed.path.removeprefix('/comparison').lstrip('/')) or 'index.html'
                if relative.endswith('/'):
                    relative += 'index.html'
                path = (report/relative).resolve()
                if not path.is_relative_to(report) or path.suffix not in ('.html','.json','.png','.jpg','.jpeg','.csv') or not path.is_file():
                    self.reply({'error':'Unknown comparison artifact'}, status=404)
                else:
                    types = {'.html':'text/html; charset=utf-8', '.json':'application/json',
                             '.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.csv':'text/csv; charset=utf-8'}
                    self.reply(path.read_bytes(), types[path.suffix])
            else:
                super().do_GET()

    cv2.setNumThreads(2)
    server = ThreadingHTTPServer((args.bind,args.port), Handler)
    print(f'Comparison viewer: http://{args.bind}:{args.port}/comparison/', flush=True)
    server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset-root', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--vslam-root', default='/home/yashturkar/Workspace/VSLAM-LAB')
    parser.add_argument('--serve', action='store_true')
    parser.add_argument('--bind', default='100.90.92.76')
    parser.add_argument('--port', type=int, default=8781)
    args = parser.parse_args()
    if args.serve:
        serve(args)
    else:
        run(args)


if __name__ == '__main__':
    main()
