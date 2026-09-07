"""Compact final viewer over verified local matched-beacon capture artifacts."""
import argparse
import html
import json
from pathlib import Path
from stereo_sequence_io import local_output


def build(output,scenes,sequence,wall):
    output=local_output(output)
    if output.exists(): raise ValueError('Fresh report directory required')
    roots={name:Path(path).resolve() for name,path in [('scenes',scenes),('sequence',sequence),('wall',wall)]}
    for root in roots.values(): local_output(root)
    collection=json.loads((roots['scenes']/'collection.json').read_text())
    seq=json.loads((roots['sequence']/'manifest.json').read_text())
    wall_check=json.loads((roots['wall']/'analysis.json').read_text())
    audit=json.loads((roots['sequence']/'audit.json').read_text())
    reference=Path(__file__).resolve().parents[2]/'.control-tower/runs/stereo-sequence-full-route-20260906'
    old=json.loads((reference/'manifest.json').read_text())
    if old['source_path_sha256']!=seq['source_path_sha256'] or not (reference/'stereo_preview.mp4').is_file():
        raise ValueError('Previous flythrough reference does not match route')
    expected={'corridor','near-wall','reflective-water','clutter-pipes','larger-chamber'}
    if collection['status']!='captured_requires_visual_review' or {s['id'] for s in collection['scenes']}!=expected:
        raise ValueError('Five scenes are not ready')
    if seq['status']!='complete' or seq['diagnostic_truncation'] or len(seq['frames'])!=301:
        raise ValueError('Full reference flythrough is not ready')
    if audit.get('verdict')!='pass' or audit.get('frames')!=301 or audit.get('bag_raw_images')!=602:
        raise ValueError('Full sequence RAW/bag audit missing')
    if not wall_check['pass']: raise ValueError('Beam wall test failed')
    raw_count=0
    for scene in collection['scenes']:
        m=json.loads((roots['scenes']/scene['path']/'manifest.json').read_text())
        if m['status']!='complete' or m['audit']['verdict']!='pass': raise ValueError('Scene integrity check missing')
        raw_count+=m['audit']['raw_images']
        if not all('Candidate_v2' in p['capture_provenance'].get('matched_beacon',{}).get('asset','') for p in m['parents']):
            raise ValueError('Scene not captured with corrected matched beam')
    if raw_count!=550: raise ValueError('Static RAW matrix incomplete')
    if not all('Candidate_v2' in f['runtime'].get('matched_beacon',{}).get('asset','') for f in seq['frames']):
        raise ValueError('Sequence beam mismatch')
    output.mkdir(parents=True)
    for name,root in roots.items(): (output/name).symlink_to(root,target_is_directory=True)
    (output/'previous.mp4').symlink_to(reference/'stereo_preview.mp4')
    options=''.join(f'<option value="scenes/{s["path"]}/index.html">{html.escape(s["id"])}</option>' for s in collection['scenes'])
    page='''<!doctype html><meta charset="utf-8"><title>Sewer — matched beacon</title>
<style>body{margin:24px auto;max-width:1400px;padding:0 20px;background:#13171b;color:#e9edf1;font:16px system-ui}a{color:#91ccff}video{width:100%;max-height:680px}iframe{width:100%;height:850px;border:0}select{padding:10px;font:inherit}summary{cursor:pointer} .pair{display:flex;gap:12px}.pair img{width:49%}small{color:#b7c0c8}</style>
<h1>Sewer: matched 60° beacon</h1>
<p>Five static locations and the original 30-second flythrough. Stereo 1920 × 1200.</p>
<h2>Static scenes</h2><select id="scene">'''+options+'''</select>
<iframe id="viewer" title="Scene, exposure and light viewer"></iframe>
<h2>Same flythrough, new beacon</h2><p><button onclick="movie('sequence/stereo_preview.mp4','Matched beacon')">Matched beacon</button> <button onclick="movie('previous.mp4','Previous version')">Previous version</button> <span id="version">Matched beacon</span></p><video id="movie" controls preload="metadata" src="sequence/stereo_preview.mp4"></video>
<p><a href="sequence/stereo_preview.mp4" download>Video</a> · <a href="sequence/frames/">RAW and linear frames</a> · <a href="sequence/manifest.json">Frame metadata</a> · <a href="sequence/bag/">ROS2 bag</a></p>
<h2>What changed</h2><p>The measured radial beam replaces the old hard-edged cone. The runtime wall check preserves center brightness and matches the fitted shape within about 2.3% at the 95th percentile over the tested field. Texture compilation now finishes before capture; full used-texture residency and 16× filtering are requested.</p>
<div class="pair"><img alt="Original beam on wall" src="wall/original_100_left_1ms.png"><img alt="Matched beam on wall" src="wall/matched_100_left_1ms.png"></div>
<small>Original → matched; identical exposure and display transform.</small>
<p>The footprint can still look round: the hardware beam is roughly circular too. The change is its measured falloff, not artificial ambient fill. Nearby walls receive much more light than distant surfaces; empty air is not a wall that should glow.</p>
<h2>What RAW means here</h2><p>Untonemapped floating-point renderer images are retained. The uint16 RGGB files are ideal synthetic sensor derivatives, not native FLIR Mono8 captures. The video and sliders show display previews; they do not change those RAW files.</p>
<p>Beam shape is fitted using the supplied wall captures and tag-based wall geometry, assuming radial symmetry and the left camera. Absolute sensor response, noise and hardware radiometry are not certified. Bounded static settling is not strict lighting-convergence certification.</p>
<details><summary>Evidence and limits</summary><p>'''+str(raw_count)+''' static RAW files; 602 trajectory RAW images. Pixel / rig / timing audits are separate from visual realism review.</p>
<a href="scenes/collection.json">Scene evidence</a> · <a href="sequence/audit.json">Trajectory audit</a> · <a href="wall/index.html">Beam check</a>
<pre>'''+html.escape(json.dumps(audit,indent=2))+'''</pre></details>
<script>const s=document.getElementById('scene'),v=document.getElementById('viewer');function show(){v.src=s.value;}s.onchange=show;show();function movie(src,label){const m=document.getElementById('movie'),t=m.currentTime;m.src=src;m.onloadedmetadata=()=>{m.currentTime=Math.min(t,m.duration);};document.getElementById('version').textContent=label;}</script>'''
    (output/'index.html').write_text(page)
    return output/'index.html'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('output','scenes','sequence','wall'): p.add_argument('--'+name,required=True)
    print(build(**vars(p.parse_args())))
