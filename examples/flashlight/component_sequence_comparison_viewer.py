# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Fixed-display previews and interactive metrics for a completed comparison."""
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np


def reference(root, manifest, index, eye):
    item = manifest['frames'][index]['artifacts'][eye + '_reference']
    path = (root/item['path']).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Reference artifact escapes dataset')
    if hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
        raise ValueError('Reference artifact checksum changed')
    value = np.load(path,allow_pickle=False)
    width,height = manifest['image_size']
    if value.dtype != np.uint16 or value.shape != (height,width):
        raise ValueError('Reference image shape or type differs')
    return value


def document(report, native_report, images):
    data = json.dumps({'comparison':report,'native':native_report,'images':images},allow_nan=False).replace('<','\\u003c')
    return '''<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SPEAR capture comparison</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{background:#09131f;color:#e7edf5;font:15px/1.6 system-ui;margin:30px auto;padding:24px;max-width:1500px;width:100%}h1{font-size:36px;line-height:1.2}h1,h2,p,code{overflow-wrap:anywhere}p,small{color:#a7bdd2}.card{background:#122235;border:1px solid #294159;padding:20px;border-radius:14px;margin:18px 0;min-width:0}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.viewport{overflow:hidden;border-radius:8px;aspect-ratio:8/5;background:#040b13}.viewport img{display:block;width:100%;height:100%;object-fit:contain;transform-origin:center}select,input{font:inherit;max-width:100%;background:#1c3449;color:inherit;padding:6px;border:1px solid #4b6880;border-radius:5px}label{display:inline-block;margin:6px 18px 6px 0}a{color:#91e2c3}table{border-collapse:collapse;width:100%;min-width:630px;text-align:left}th,td{padding:9px;border-bottom:1px solid #294159}.scroll{overflow-x:auto}.badge{color:#91e2c3}.bar{height:25px;background:#294159;margin:5px 0;border-radius:5px;overflow:hidden;display:flex}.collect{background:#70cdb1}.audit{background:#73a8df}.summary{white-space:pre-wrap;overflow-wrap:anywhere}button{font:inherit;background:#294159;color:inherit;border:0;border-radius:5px;padding:6px 10px}@media(max-width:750px){body{padding:14px}.grid{grid-template-columns:1fr}.card{padding:15px}h1{font-size:29px}}</style>
<p>SPEAR · COMPONENT SEQUENCE PERFORMANCE</p><h1>Capture comparison</h1><p id="scope"></p><p id="paths"></p>
<section class="card"><h2>Native runtime</h2><div id="performance"></div></section>
<section class="card"><h2>Direct stereo reference</h2><label>Candidate position <select id="position"></select></label><label>Eye <select id="eye"><option value="left">Left</option><option value="right">Right</option></select></label><label>Shared zoom <input id="zoom" type="range" min="1" max="4" value="1" step="0.25"></label><button id="reset">Reset view</button><p>Direct P50% / 4,000 µs / 12 dB. Shared DN/65535 and gamma 1/2.2 display. JPEG previews preserve a fixed display exposure. Source RAW files are unchanged.</p><div class="grid"><div><h3>Baseline render</h3><div class="viewport"><img id="baseline"></div></div><div><h3>Candidate render</h3><div class="viewport"><img id="candidate"></div></div><div><h3>Absolute CFA difference</h3><div class="viewport"><img id="difference"></div></div></div><p>Difference heatmap uses a fixed 0–128 DN scale, saturated above 128 DN. It is a display of absolute CFA code differences before demosaicing. Move over any image to synchronize the zoom centre.</p><p id="reference-metrics" class="badge"></p></section>
<section class="card"><h2>Stereo geometry</h2><p id="geometry" class="summary"></p></section>
<section class="card"><h2>All 50 reconstructed light/exposure states</h2><p>Metrics below use the selected position and eye. Direct reference previews above remain at P50% / 4 ms.</p><div class="scroll"><table><thead><tr><th>Light (%)</th><th>Exposure (µs)</th><th>RAW PSNR (dB)</th><th>Display SSIM</th><th>q95 error (DN)</th><th>Max error (DN)</th></tr></thead><tbody id="metrics"></tbody></table></div><p id="missing"></p></section><p>No automatic image-quality acceptance is implied. Native changes require comparison against repeated baseline renderer variability.</p><p><a href="comparison.json">Comparison data</a></p>
<script>const data=''' + data + ''';
const report=data.comparison,el=id=>document.getElementById(id),fmt=(v,d=3)=>typeof v==='number'&&Number.isFinite(v)?v.toFixed(d):'unavailable';
el('scope').textContent=report.scope||'Selected-position comparison';el('paths').textContent='Baseline '+report.baseline+' · candidate '+report.candidate;
for(const [offset,index] of (report.positions||[]).entries()){let option=document.createElement('option'),baselineIndex=(report.baseline_indices||report.positions)[offset];option.value=index;option.textContent=baselineIndex===index?index:index+' · baseline '+baselineIndex;el('position').append(option)}
const native=data.native;if(native?.native_runtime_tested&&native.runs?.length){let max=Math.max(...native.runs.map(r=>(r.seconds?.collect||0)+(r.seconds?.audit||0)),1);for(const run of native.runs){let text=document.createElement('p');text.textContent=run.implementation+' · collect '+fmt(run.seconds?.collect,1)+' s · audit '+fmt(run.seconds?.audit,1)+' s';let bar=document.createElement('div');bar.className='bar';for(const key of ['collect','audit']){let part=document.createElement('span');part.className=key;part.style.width=(100*(run.seconds?.[key]||0)/max)+'%';bar.append(part)}el('performance').append(text,bar)}let note=document.createElement('small');note.textContent='Green indicates collection. Blue indicates audit. These are measured native wall times for the reported pilot.';el('performance').append(note)}else{el('performance').textContent='No native runtime benchmark supplied. Image equality does not measure capture speed.'}
function update(){let index=Number(el('position').value),eye=el('eye').value,key=index+'/'+eye,files=data.images[key]||{};for(const name of ['baseline','candidate','difference']){el(name).hidden=!files[name];if(files[name])el(name).src=files[name];else el(name).removeAttribute('src')}
let ref=(report.direct_reference_comparisons||[]).find(r=>r.index===index&&r.eye===eye);el('reference-metrics').textContent=ref?'Direct reference · RAW PSNR '+(ref.byte_identical?'∞':fmt(ref.raw_psnr_db))+' dB · q95 error '+fmt(ref.absolute_dn_q95)+' DN':'Direct-reference metrics unavailable';
let g=(report.geometry||[]).find(r=>r.index===index&&r.eye===eye);el('geometry').textContent=g?'Valid coverage baseline '+fmt(g.baseline_valid_fraction*100,2)+'% · candidate '+fmt(g.candidate_valid_fraction*100,2)+'%\\nMask disagreement '+fmt(g.mask_disagreement_fraction*100,4)+'%\\nDepth absolute error q95 '+fmt(g.depth_absolute_error_q95_m,6)+' m\\nSurface-normal angle q95 '+fmt(g.normal_angle_q95_degrees,5)+'°':'Geometry metrics unavailable';
el('metrics').replaceChildren();let rows=(report.comparisons||[]).filter(r=>r.index===index&&r.eye===eye);for(const r of rows){let tr=document.createElement('tr');for(const value of [r.light_percent,r.exposure_us,r.byte_identical?'∞':fmt(r.raw_psnr_db),fmt(r.display_ssim,6),fmt(r.absolute_dn_q95),fmt(r.absolute_dn_max,0)]){let td=document.createElement('td');td.textContent=value??'unavailable';tr.append(td)}el('metrics').append(tr)}el('missing').textContent=rows.length?rows.length+' recorded states.':'No state metrics recorded for this position and eye.'}
function zoom(){let value=el('zoom').value;for(const image of document.querySelectorAll('.viewport img'))image.style.transform='scale('+value+')'}for(const box of document.querySelectorAll('.viewport'))box.onpointermove=e=>{let r=box.getBoundingClientRect(),origin=(100*(e.clientX-r.left)/r.width)+'% '+(100*(e.clientY-r.top)/r.height)+'%';for(const image of document.querySelectorAll('.viewport img'))image.style.transformOrigin=origin};el('reset').onclick=()=>{el('zoom').value=1;for(const image of document.querySelectorAll('.viewport img'))image.style.transformOrigin='center';zoom()};el('zoom').oninput=zoom;el('position').onchange=update;el('eye').onchange=update;update();</script></html>'''


def publish(output, comparisonreport, nativebenchmarkreport=None):
    from clid_component_reconstruction import shared_renderer
    output = Path(output).expanduser().resolve()
    if output.is_relative_to('/mnt/share/nas'):
        raise ValueError('Use a local comparison output directory')
    output.mkdir(parents=True,exist_ok=True)
    report_path = output/'comparison.json'
    temporary_report = report_path.with_suffix('.tmp')
    temporary_report.write_text(json.dumps(comparisonreport,indent=2,allow_nan=False) + '\n')
    temporary_report.replace(report_path)
    assets = output/'comparison-previews'
    assets.mkdir(exist_ok=True)
    renderer = shared_renderer('/home/yashturkar/Workspace/VSLAM-LAB')
    roots = {name:Path(comparisonreport[name]).expanduser().resolve() for name in ('baseline','candidate')}
    manifests = {name:json.loads((root/'manifest.json').read_text()) for name,root in roots.items()}
    images = {}
    positions = comparisonreport['positions']
    baseline_indices = comparisonreport.get('baseline_indices',positions)
    if len(baseline_indices) != len(positions):
        raise ValueError('Baseline reference mapping does not match selected positions')
    for offset,index in enumerate(positions):
        for eye in ('left','right'):
            values = {name:reference(root,manifests[name],baseline_indices[offset] if name == 'baseline' else index,eye)
                      for name,root in roots.items()}
            if values['baseline'].shape != values['candidate'].shape:
                raise ValueError('Reference dimensions differ')
            diff = np.abs(values['baseline'].astype(np.int32) - values['candidate'].astype(np.int32))
            previews = {name:renderer.display_bayer(value) for name,value in values.items()}
            previews['difference'] = cv2.applyColorMap(np.round(np.clip(diff/128,0,1)*255).astype(np.uint8),cv2.COLORMAP_TURBO)
            files = {}
            for name,image in previews.items():
                path = assets/(str(index) + '-' + eye + '-' + name + '.jpg')
                print('Writing ' + str(path),flush=True)
                temporary = path.with_suffix('.tmp.jpg')
                if not cv2.imwrite(str(temporary),image,[cv2.IMWRITE_JPEG_QUALITY,95]):
                    raise ValueError('Could not write comparison preview')
                temporary.replace(path)
                files[name] = path.relative_to(output).as_posix()
            images[str(index) + '/' + eye] = files
    path = output/'index.html'
    print('Writing ' + str(path),flush=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(document(comparisonreport,nativebenchmarkreport,images))
    temporary.replace(path)
    return path
