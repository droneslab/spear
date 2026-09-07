"""Small paired-probe diagnostics; metrics do not certify temporal realism."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np


def analyze(root):
    root=Path(root)
    m=json.loads((root/'probe.json').read_text())
    if m['status']!='captured':raise ValueError('Incomplete paired probe')
    result={}
    for label in ('baseline','stable-probes'):
        stationary=[np.load(root/label/f'stationary-{i:03d}.npy',allow_pickle=False).astype(np.float32).mean(2) for i in range(8)]
        stack=np.stack(stationary);mean=stack.mean(0)
        mask=(mean>.01)&(mean<2)
        variation=stack.std(0)[mask]/mean[mask]
        motion=[]
        for i in range(11):
            images=[cv2.resize(cv2.imread(str(root/label/f'moving-{j:03d}.png'))[:,:1920],(480,300)) for j in (i,i+1)]
            a,b=[cv2.cvtColor(im,cv2.COLOR_BGR2GRAY) for im in images]
            flow=cv2.calcOpticalFlowFarneback(b,a,None,.5,3,21,3,5,1.2,0)
            yy,xx=np.mgrid[:300,:480].astype(np.float32)
            warped=cv2.remap(a,xx+flow[:,:,0],yy+flow[:,:,1],cv2.INTER_LINEAR)
            valid=(b>10)&(b<230)&(warped>10)&(warped<230)
            valid[:5]=False;valid[-5:]=False;valid[:,:5]=False;valid[:,-5:]=False
            motion.append(float(np.percentile(abs(warped.astype(float)-b)[valid],95)))
        result[label]=dict(stationary_relative_std_median=float(np.median(variation)),
            stationary_relative_std_p95=float(np.percentile(variation,95)),
            moving_residual_p95_mean=float(np.mean(motion)),setting=m['conditions'][label]['setting'],
            integration_samples=m['conditions'][label].get('integration_samples',1),render_scale=m['conditions'][label].get('render_scale',1))
    changed=(result['baseline']['setting']['value']!=result['stable-probes']['setting']['value'] or
             result['baseline']['integration_samples']!=result['stable-probes']['integration_samples'] or
             result['baseline']['render_scale']!=result['stable-probes']['render_scale'])
    result['intervention_changed']=changed
    result['verdict']='diagnostic_only' if changed else 'NO_INTERVENTION: setting already zero; repeatability samples only, not evidence of improvement'
    result['limitations']='Single ordered A/B; moving residual includes disocclusion, view-dependent reflections and optical-flow errors. No automatic promotion.'
    (root/'analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    page='''<!doctype html><meta charset="utf-8"><title>Surface flicker A/B</title>
<style>body{background:#14191d;color:#eee;font:16px system-ui;margin:24px}img{width:49%}a{color:#9cf}pre{white-space:pre-wrap}</style>
<h1>Surface flicker: current / stable probes</h1>
<p>Check the readback verdict below: identical settings mean repeatability samples, NOT a changed-setting A/B or a fix. Each image is a stereo pair.</p>
<select id="kind"><option>moving</option><option>stationary</option></select>
<button id="play">Play / pause</button><input id="frame" type="range" min="0" max="11" value="0"><span id="n"></span>
<div><img id="a"><img id="b"></div><p>Moving playback: 10 Hz. Fixed-camera playback is a diagnostic animation, not physical capture timing.</p>
<p>Look for crawling highlights, patches of brightness, and trails behind edges. This is not a certified fix.</p>
<a href="analysis.json">Metrics</a><pre>'''+json.dumps(result,indent=2)+'''</pre>
<script>let playing=false;const k=document.getElementById('kind'),f=document.getElementById('frame');function show(){f.max=k.value==='moving'?11:7;f.value=Math.min(+f.value,+f.max);let p=k.value+'-'+String(f.value).padStart(3,'0')+'.png';a.src='baseline/'+p;b.src='stable-probes/'+p;n.textContent=f.value;}f.oninput=show;k.onchange=show;document.getElementById('play').onclick=()=>playing=!playing;setInterval(()=>{if(playing){f.value=(+f.value+1)%(+f.max+1);show();}},100);show();</script>'''
    page=page.replace('<h1>Surface flicker: current / stable probes</h1>',
        '<h1>Surface flicker: current / stable probes</h1><h2>'+result['verdict']+'</h2>')
    if result['stable-probes']['integration_samples']>1:
        page=page.replace('current / stable probes','single sample / eight-sample mean')
        page=page.replace('Check the readback verdict below: identical settings mean repeatability samples, NOT a changed-setting A/B or a fix.',
            'Left: last single sample. Right: eight samples averaged at the SAME pose; no blending across route frames. This is an experimental noise reduction, not hardware exposure integration.')
    if result['stable-probes']['render_scale']==2:
        page=page.replace('eight-sample mean','eight-sample mean + 2× spatial resolution')
    (root/'index.html').write_text(page)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root');analyze(p.parse_args().root)
