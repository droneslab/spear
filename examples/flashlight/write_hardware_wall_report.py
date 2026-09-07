"""Compact failed-gate handoff; hardware vs frozen analytical model, no refit."""
import argparse
import html
import json
from pathlib import Path
import cv2
import numpy as np
from fit_physical_wall_beam import wall_points, profile
from fit_wall_response import inverse_response


def run(root):
    calibration=root/'calibration'
    geometry=json.loads((calibration/'geometry-with-tags.json').read_text())
    fit=json.loads((calibration/'training-model-comparison.json').read_text())
    validation=json.loads((calibration/'validation.json').read_text())
    if fit['selected_training_model']!='flat_core_gaussian_transition':
        raise ValueError('Report needs selected model implementation, not silent substitution')
    report=root/'report';report.mkdir(exist_ok=False)
    exponent,black=fit['response_parameters']
    scale=fit['global_scale']; emitter=np.asarray(fit['emitter_camera_xyz_m'])
    reference=json.loads((calibration/'alignment-v2/manifest.json').read_text())['reference_session']
    rows=[]
    for item in geometry['sessions']:
        if item['session']!=reference and item['split']!='validation':continue
        if not item['geometry']['accepted']:continue
        paths={(p['power'],p['exposure_us']):p['path'] for p in item['inputs']}
        on=cv2.imread(paths[100,3999],0)[::2,::2]
        off=cv2.imread(paths[0,3999],0)[::2,::2]
        yy,xx=np.mgrid[0:1200:2,0:1920:2]
        pixels=np.column_stack([xx.ravel(),yy.ravel()])
        points=wall_points(pixels,geometry['camera'],item['geometry'])
        vector=points-emitter; distance=np.linalg.norm(vector,axis=1)
        direction=vector/distance[:,None]
        incidence=np.abs(direction@np.asarray(item['geometry']['wall_normal_camera']))
        theta=np.degrees(np.arccos(np.clip(direction[:,2],-1,1)))
        signal=scale*3400*incidence/distance**2*profile(theta,fit['core_degrees'],fit['transition_degrees'])
        predicted_linear=signal.reshape(on.shape)*3999+inverse_response(off,exponent,black)
        predicted=np.clip(predicted_linear**(1/exponent)+black,0,255)
        slug=item['session'].removeprefix('light_calib_out_')
        cv2.imwrite(str(report/f'{slug}-hardware.png'),on)
        cv2.imwrite(str(report/f'{slug}-model.png'),np.round(predicted).astype(np.uint8))
        difference=np.clip((predicted-on.astype(float))/64,-1,1)
        residual=np.stack([np.maximum(-difference,0),1-np.abs(difference),np.maximum(difference,0)],axis=2)
        cv2.imwrite(str(report/f'{slug}-residual.png'),np.round(residual*255).astype(np.uint8))
        rows.append(dict(label=slug,split=item['split'],hardware=f'{slug}-hardware.png',
                         model=f'{slug}-model.png',residual=f'{slug}-residual.png'))
    # Serve original saved evidence through local symlinks, no duplicated RAW.
    (report/'evidence').symlink_to(calibration,target_is_directory=True)
    (report/'budget.json').symlink_to(root/'budget.json')
    stats=''.join(f'<tr><td>{html.escape(s["session"])}</td><td>{s["corrected_signal_error"]:.1%}</td>'
                 f'<td>{s["response_error"]:.1%}</td><td>{"pass" if s["signal_gate_pass"] else "FAIL"}</td></tr>'
                 for s in validation['sessions'])
    page='''<!doctype html><meta charset="utf-8"><title>Hardware wall calibration — not accepted</title>
<style>body{font:16px system-ui;background:#151719;color:#eee;max-width:1400px;margin:24px auto;padding:16px}
img{width:100%}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}a{color:#9cf}
td,th{text-align:left;padding:8px;border-bottom:1px solid #555}select{font:inherit;padding:8px}
.warning{color:#ffc477}small{color:#bbb}</style>
<h1>Calibration checkpoint: not accepted</h1>
<p class="warning">The procedural wall works. The proposed hardware beam does not pass validation.
No new beam was installed; no five-scene or sequence recapture was launched.</p>
<h2>Hardware versus frozen analytical proposal</h2>
<p>Select pose: <select id="pose"></select></p>
<div class="grid"><div>Hardware Mono8, 100%, 3999µs<img id="hardware"></div>
<div>Analytical proposal through frozen response<img id="model"></div>
<div>Residual: red overprediction, blue underprediction<img id="residual"></div></div>
<p>Common 0–255 DN display; no per-image normalization. Model uses one training-derived scale,
fixed midpoint/aim and tag-derived wall geometry. Hardware ambient is used for the comparison.
Tags, doors and non-wall objects appear in this full-frame diagnostic but are excluded by the numeric masks.
Residual colors saturate at ±64 DN. These model panels are NOT Unreal renders.</p>
<h2>Held-out gates</h2><table><tr><th>Pose</th><th>Signal error (limit 10%)</th>
<th>Response inconsistency (limit 5%)</th><th>Signal gate</th></tr>'''+stats+'''</table>
<h2>Actual Unreal alignment render</h2>
<img style="max-width:960px" src="evidence/alignment-v2/alignment_diagnostic.png">
<p>Green outlines are hardware tag corners. Four IDs detected; RMS 0.76–1.44px,
maximum corner error 1.93px. This uses the existing v2 beam, not the proposed profile.
Fixed 400-linear-unit white point here is for geometric inspection only, not the Mono8 comparison above.</p>
<h2>What is and is not established</h2>
<p>297 inputs hashed. Seven poses pass independent planar geometry gates. A 20m neutral wall
with procedural 121.5mm tags is saved as /Game/SpearCalibration/Maps/HardwareWall_v2.
The more flexible monotonic model did not improve training cross-validation enough to select it.</p>
<p>Unresolved: shared-layout refinement; edge-width/coverage gates; power-response fitting;
new-candidate Unreal photometry; multi-pose render comparison; profile selection/cache integration;
production recaptures. Unknown Gamma/LUT, lens shading, wall reflectance and assumed optical-axis aim
remain potential confounds, not established explanations for the failed gate.</p>
<p>The plan requires stopping after this failed held-out gate. Further fitting must not silently reuse
these validation poses for tuning or reset the time budget.</p>
<p><a href="evidence/validation.json">Validation</a> · <a href="evidence/training-model-comparison.json">Training fit</a> ·
<a href="evidence/geometry-with-tags.json">Geometry and input hashes</a> ·
<a href="evidence/alignment-v2/manifest.json">RAW render manifest</a> ·
<a href="evidence/alignment-v2/alignment-audit.json">Alignment audit</a> ·
<a href="budget.json">Persistent resource ledger</a> ·
<a href="http://100.90.92.76:8772/">Previous sewer results (unchanged)</a></p>
<script>const rows='''+json.dumps(rows)+''';const menu=document.getElementById('pose');
rows.forEach((r,i)=>menu.add(new Option(r.label+' ['+r.split+']',i)));
function update(){const r=rows[+menu.value];['hardware','model','residual'].forEach(k=>document.getElementById(k).src=r[k]);}
menu.onchange=update;update();</script>'''
    (report/'index.html').write_text(page)
    print(report)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path)
    run(p.parse_args().root)
