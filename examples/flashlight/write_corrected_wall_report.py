"""Frozen corrected candidate versus reused validation; no fitting or rendering."""
import argparse
import html
import json
from pathlib import Path
import cv2
import numpy as np
from fit_physical_wall_beam import wall_points,profile,spline_profile,ring_profile
from fit_wall_response import inverse_response


def run(root):
    c=root/'calibration';output=root/'report';output.mkdir(exist_ok=False)
    geometry=json.loads((c/'regression-geometry.json').read_text())
    candidate=json.loads((c/'candidate-frozen.json').read_text())
    validation=json.loads((c/'regression-validation.json').read_text())
    (output/'evidence').symlink_to(c,target_is_directory=True)
    (output/'budget.json').symlink_to(root/'budget.json')
    entries=[]
    exponent,black=candidate['response_parameters']
    emitter=np.asarray(candidate['emitter_camera_xyz_m'])
    yy,xx=np.mgrid[0:1200:2,0:1920:2];pixels=np.column_stack([xx.ravel(),yy.ravel()])
    for record in geometry['sessions']:
        if record['split']!='validation' or not record['geometry']['accepted']:continue
        sources={(s['power'],s['exposure_us']):s['path'] for s in record['inputs']}
        on=cv2.imread(sources[100,3999],0)[::2,::2];off=cv2.imread(sources[0,3999],0)[::2,::2]
        points=wall_points(pixels,geometry['camera'],record['geometry'])
        v=points-emitter;distance=np.linalg.norm(v,axis=1);direction=v/distance[:,None]
        physical=3400*np.abs(direction@np.asarray(record['geometry']['wall_normal_camera']))/distance**2
        theta=np.degrees(np.arccos(np.clip(direction[:,2],-1,1)))
        model=candidate['selected_training_model'];scale=candidate['global_scale']
        if model=='flat_core_gaussian_transition':shape=profile(theta,candidate['core_degrees'],candidate['transition_degrees'])
        elif model=='monotonic_spline':
            p=candidate['spline']['parameters'];shape=spline_profile(theta,p);scale=np.exp(p[8])
        elif model=='radial_ring_spline':
            p=candidate['ring']['parameters'];shape=ring_profile(theta,p);scale=np.exp(p[8])
        else:raise ValueError('Unimplemented selected model')
        prediction=(((scale*physical*shape).reshape(on.shape)*3999+
            inverse_response(off,exponent,black))**(1/exponent)+black)
        prediction=np.clip(prediction,0,255)
        slug=record['session'].removeprefix('light_calib_out_')
        cv2.imwrite(str(output/f'{slug}-hardware.png'),on)
        cv2.imwrite(str(output/f'{slug}-prediction.png'),np.round(prediction).astype(np.uint8))
        entries.append(dict(name=slug,hardware=f'{slug}-hardware.png',prediction=f'{slug}-prediction.png'))
    table=''.join(f'<tr><td>{html.escape(s["session"])}</td><td>{s["corrected_signal_error"]:.1%}</td>'
        f'<td>{s["response_error"]:.1%}</td><td>{"PASS" if s["signal_gate_pass"] else "FAIL"}</td></tr>' for s in validation['sessions'])
    powers=''.join(f'<tr><td>{p}%</td><td>{v:.1%}</td><td>{v*3400:.1f}</td></tr>' for p,v in zip(
        candidate['power_response']['commands_percent'],candidate['power_response']['output_fractions']))
    page='''<!doctype html><meta charset="utf-8"><title>Corrected beacon — regression failed</title>
<style>body{background:#17191b;color:#eee;font:16px system-ui;max-width:1250px;margin:auto;padding:24px}
td,th{padding:8px;border-bottom:1px solid #555;text-align:left}a{color:#9cf}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}img{width:100%}select{font:inherit;padding:8px}</style>
<h1>Corrections integrated; hardware match still fails</h1>
<p>Candidate frozen before reused-validation regression. This is not a fresh blind test.
No new beam promoted, no new Unreal render or sewer capture. Original data and acceptance thresholds unchanged.</p>
<h2>Hardware versus analytical prediction</h2><select id="pose"></select>
<div class="grid"><div>Hardware Mono8,100%,3999µs<img id="hardware"></div>
<div>Frozen corrected model through empirical response<img id="prediction"></div></div>
<p>Common0–255 DN display, one training-derived scale. Model panels are NOT Unreal renders.
Non-wall/tag regions are shown for context but excluded by numerical masks.
Geometry uses line-based tags and the training-frozen shared layout; all four tag sheets are masked,
including projected missing detections. Missing tags are not invented as observations.</p>
<table><tr><th>Reused validation pose</th><th>Signal error≤10%</th><th>Response error≤5%</th><th>Signal gate</th></tr>'''+table+'''</table>
<p>Prior errors were8.2/13.0/21.1%; corrected errors6.3/15.3/23.0%: one improves, two worsen.
The larger errors are on the farther poses (~2.56m and3.47m normal wall distance), but this alone does
not identify a distance-law, wall-response or sensor cause. No further fit after seeing this result.</p>
<h2>Implemented software</h2><ul><li>Repeatable corrected training/shared geometry and fixed-layout validation pose recovery.</li>
<li>Monotonic measured power mapping, explicit --beacon-power-curve for stereo static/sequence capture;
embedded curve/hash; RAW and sequence auditors check mapped intensity. Legacy default remains linear.</li>
<li>Explicit existing IES selection; switching back clears cached IES and resets capture history.</li>
<li>Training comparison of smooth, monotonic and ring-capable radial profiles; extra flexibility
did not improve training CV enough to select. Runtime changes are unit-tested, not newly RHI-qualified.</li></ul>
<h2>Opt-in power mapping</h2><table><tr><th>Command</th><th>Output fraction</th><th>Nominal cd</th></tr>'''+powers+'''</table>
<p>3400cd full-power anchor; response-conditioned measurement, not certified photometry.
50% now maps to roughly2177cd when explicitly selected. This cannot fix the100% validation mismatch.</p>
<p>Still unqualified: beam edge-width/coverage gates, real-RHI new candidate, and final sewer outputs.
Do not infer acceptance from the software tests.</p>
<p><a href="evidence/candidate-frozen.json">Frozen candidate</a> ·
<a href="evidence/candidate-frozen.power.json">Power curve</a> ·
<a href="evidence/regression-validation.json">Regression results</a> ·
<a href="evidence/regression-geometry.json">Geometry evidence</a> ·
<a href="budget.json">Budget</a> · <a href="http://100.90.92.76:8774/">Prior diagnostics</a></p>
<script>const entries='''+json.dumps(entries)+''';const p=document.getElementById('pose');
entries.forEach((r,i)=>p.add(new Option(r.name,i)));function update(){const r=entries[+p.value];
['hardware','prediction'].forEach(k=>document.getElementById(k).src=r[k]);}p.onchange=update;update();</script>'''
    (output/'index.html').write_text(page);print(output)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True)
    run(p.parse_args().root)
