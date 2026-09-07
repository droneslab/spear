"""Training-only diagnostic handoff with power curve, corner and geometry evidence."""
import argparse
import html
import json
from pathlib import Path
import numpy as np


def run(root):
    calibration=root/'calibration'
    inputs=json.loads((calibration/'training-diagnostics-final.json').read_text())
    geometry=json.loads((calibration/'geometry-aim-final.json').read_text())
    if any(s['split']!='train' for s in inputs['sessions']):raise ValueError('Training report only')
    output=root/'report';output.mkdir(exist_ok=False)
    (output/'evidence').symlink_to(calibration,target_is_directory=True)
    (output/'budget.json').symlink_to(root/'budget.json')
    powers=[]
    for i,command in enumerate(range(0,101,10)):
        values=[s['power_response'][i]['median_full_power_fraction'] for s in inputs['sessions']]
        if any(v is None for v in values):raise ValueError('Missing power evidence')
        powers.append(dict(command_percent=command,median=float(np.median(values)),
                           minimum=min(values),maximum=max(values)))
    rows=''.join(f'<tr><td>{p["command_percent"]}%</td><td>{p["median"]:.1%}</td>'
                 f'<td>{p["minimum"]:.1%}–{p["maximum"]:.1%}</td></tr>' for p in powers)
    geo_rows=''.join(f'<tr><td>{html.escape(r["session"])}</td><td>{r["observed_ids"]}</td>'
        f'<td>{r["geometry"]["reprojection_rms_px"]:.3f}</td>'
        f'<td>{r["geometry"]["maximum_corner_error_px"]:.3f}</td></tr>' for r in geometry['shared_geometry']['sessions'])
    names={'old_geometry_four':'Original four poses / old geometry',
           'original_four':'Same four poses / corrected shared geometry','all_six':'All six / corrected geometry'}
    ablation=''.join(f'<tr><td>{names[r["cohort"]]}</td><td>{r["pose_count"]}</td><td>{r["mode"]}</td>'
        f'<td>{r["mean_training_cv_error"]:.2%}</td><td>{max(f["error"] for f in r["folds"]):.2%}</td></tr>'
        for r in geometry['ablations'])
    options=''.join(f'<option value="{html.escape(s["session"])}">{html.escape(s["session"])}</option>' for s in inputs['sessions'])
    curve=' '.join(f'{50+5*p["command_percent"]:.2f},{350-300*p["median"]:.2f}' for p in powers)
    page='''<!doctype html><meta charset="utf-8"><title>Beacon training diagnostics</title>
<style>body{font:16px system-ui;background:#151719;color:#eee;max-width:1200px;margin:auto;padding:24px}
a{color:#9cf}td,th{text-align:left;padding:7px;border-bottom:1px solid #555}select{font:inherit;padding:8px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.grid img{max-width:100%}.warning{color:#ffc477}</style>
<h1>Beacon diagnostic attempt — training data only</h1>
<p>Approved limits: 30 minutes, 2 GiB, no Unreal, no new production captures.
Previous failed validation is unchanged. Nothing below certifies a new beacon profile.</p>
<h2>1. Corner detection was sometimes measuring the wrong square</h2>
<p>Red: old short-exposure detection. Green: another bracket's detection overlaid on the same image.
Some red corners lie inside the actual black border. The shifts are inconsistent with one camera motion.
Do not interpret all measured displacement as movement during the static session.</p>
<select id="pose">'''+options+'''</select><div class="grid"><div>Tag 0<img id="tag0"></div><div>Tag 2<img id="tag2"></div></div>
<p>Line-based AprilTag refinement rejects some poorly detected frames. Reliable brackets support
one shared metric layout across all six training poses. One pose contributes three tags; the missing
fourth tag is not invented as an observation. Tag size and camera intrinsics remain fixed.</p>
<table><tr><th>Training pose</th><th>Observed IDs</th><th>RMS px</th><th>Max px</th></tr>'''+geo_rows+'''</table>
<h2>2. Command percentage is not proportional to measured light output</h2>
<p>Response-corrected, light-off-subtracted ratios, relative to each session's 100% measurement.
The normalization here is appropriate for a power-transfer diagnostic; it is NOT used to pass
cross-pose brightness gates. Unknown Gamma/LUT means this is conditional on the empirical response.</p>
<svg viewBox="0 0 600 400" width="600" style="max-width:100%"><path d="M50 50V350H550" fill="none" stroke="#888"/>
<path d="M50 350L550 50" fill="none" stroke="#ddd" stroke-dasharray="7 5"/>
<polyline points="'''+curve+'''" fill="none" stroke="#6cf" stroke-width="3"/>
<text x="70" y="30" fill="white">Blue: measured median. Dashed: assumed linear command.</text>
<text x="170" y="390" fill="white">Command 0–100%; vertical output 0–100%</text></svg>
<table><tr><th>Command</th><th>Measured fraction of full</th><th>Six-pose range</th></tr>'''+rows+'''</table>
<p>Approximately 10% command →25% output; 50% →64%. This explains an intermediate-power mismatch,
but cannot explain the previous failures at 100%. Some dark frames have no reliable tags;
their smooth-wall sampling uses the stated static-session assumption, recorded per frame.</p>
<h2>3. Geometry helps; aim offset is a modest effect, not a complete fix</h2>
<p>Same frozen beam shape and response; one global scale. Each row changes only the indicated
nuisance assumption. Aim allows ±5° in two optical axes; lens allows one radial attenuation term.
Training leave-one-pose-out scores are diagnostic: beam/response were previously learned from these
training poses, so these scores are not independent hardware validation.</p>
<table><tr><th>Comparison</th><th>Poses</th><th>Mode</th><th>Mean CV error</th><th>Worst pose</th></tr>'''+ablation+'''</table>
<p>Compare the first two groups to isolate geometry on the same four poses. Do not attribute
all of the lower six-pose average to the geometry fix: that group also adds two different poses.
Simple lens shading does not improve the diagnostic score. Fitted aim is not a measured mounting angle.</p>
<h2>Next implementation pass</h2>
<p>Use robust bracket-selected tag edges/shared geometry, implement the measured monotonic power
mapping, and refit beam shape on corrected training data. Preserve the hardware rings/edge rather
than force a soft monotonic wash. Establish a new validation protocol before promotion or production
rendering; do not silently reuse the old held-out failures as tuning targets.</p>
<p class="warning">No changed production profile, RAW encoding, acceptance thresholds or validation results.
No engine job was launched in this attempt.</p>
<p><a href="evidence/training-diagnostics-final.json">Power/motion evidence and hashes</a> ·
<a href="evidence/tag-refinement.json">Refinement results</a> ·
<a href="evidence/geometry-aim-final.json">Geometry and controlled comparisons</a> ·
<a href="budget.json">Budget ledger</a> ·
<a href="http://100.90.92.76:8773/">Previous failed calibration report</a></p>
<script>const p=document.getElementById('pose');function update(){[0,2].forEach(i=>
document.getElementById('tag'+i).src='evidence/corner-overlays/'+p.value+'-tag'+i+'.png');}
p.onchange=update;update();</script>'''
    (output/'index.html').write_text(page)
    (output/'summary.json').write_text(json.dumps(dict(power_curve=powers,
        status='diagnostic_complete_not_calibrated',validation_reopened=False,
        production_changed=False),indent=2)+'\n')
    print(output)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path)
    run(p.parse_args().root)
