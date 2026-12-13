# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Read only audited Studio outputs or explicitly configured legacy captures."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import threading

import cv2
import numpy as np

import clid_parent_checkpoint as parents
from clid_component_reconstruction import shared_renderer
from spear_component_sequence import ComponentSequence, artifact
from route_studio.ledger import settings


def catalog(store):
    entries = list(settings(store.root)['imports'])
    for job in store.all('jobs'):
        if job['kind']!='collect' or job['status']!='complete':
            continue
        row = job['result']['managed']['sequences'][0]
        if row.get('audit_passed'):
            args = job['arguments']
            entries.append(dict(id=job['id'],name=row['environment'].title()+' · '+args['route_id'],
                                path=row['output'],audit=row['audit_report'],route_id=args['route_id'],
                                sha256=args.get('route_sha256'),batch_id=args.get('batch_id')))
    return entries


@lru_cache(maxsize=4)
def _open(directory, audit, revision):
    sequence = ComponentSequence(directory,verify_indices=[])
    report = json.loads(Path(audit).read_text())
    if 'sequences' in report:
        # The original Sewer verifier used default JSON separators.
        encoded = json.dumps(sequence.manifest,sort_keys=True)
        count_key = 'verified_positions'
        matches = report['sequences']
    else:
        encoded = parents.canonical_json(sequence.manifest)
        count_key = 'verified_frames'
        matches = [report]
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    if not any(r.get('complete') and r.get(count_key)==len(sequence.frames)
               and r.get('manifest_semantic_sha256')==digest for r in matches):
        raise ValueError('Sequence manifest does not match its completed audit')
    return sequence


def revision(path):
    stat = path.stat()
    return stat.st_mtime_ns,stat.st_size,stat.st_ino


def load(entry):
    root,audit = Path(entry['path']),Path(entry['audit'])
    sequence = _open(root,audit,(revision(root/'manifest.json'),revision(audit)))
    if entry.get('sha256') and entry['sha256']!=sequence.manifest['route']['sha256']:
        raise ValueError('Collected route differs from batch selection')
    return sequence


def detail(entry):
    sequence=load(entry)
    m=sequence.manifest
    return dict(**entry,frames=len(sequence.frames),image_size=m['image_size'],schedule=m['schedule'],
                geometry=m['geometry'],route=m['route'],calibration=m['calibration'],audit_passed=True)


@lru_cache(maxsize=4)
def components(sequence,index,eye,file_revision):
    return sequence.components(index,eye)


@lru_cache(maxsize=1)
def renderer():
    return shared_renderer('/home/yashturkar/Workspace/VSLAM-LAB')


def read(sequence,index,key):
    item=sequence.frames[index]['artifacts'][key]
    path=artifact(sequence.root,item['path'])
    if parents.sha256_file(path)!=item['sha256']:
        raise ValueError('Frame artifact checksum mismatch')
    return np.load(path,allow_pickle=False)


def coefficients(sequence,index,eye):
    item=sequence.frames[index]['artifacts'][eye+'_components']
    return components(sequence,index,eye,revision(artifact(sequence.root,item['path'])))


def direct(sequence,index,eye,power,exposure):
    from clid_sensor_response import rggb_from_linear
    if power==50 and exposure==4000:
        return read(sequence,index,eye+'_reference')
    for kind in ('anchor','qa'):
        key=f'{eye}_{kind}_P{power}'
        if key in sequence.frames[index]['artifacts']:
            return rggb_from_linear(read(sequence,index,key),exposure,12)
    return None


def statistics(entry,index,params):
    from component_sequence_pipeline import qa_statistics
    with render_lock:
        seq=load(entry)
        side=params.get('eye','left')
        if side=='stereo':
            side='left'
        power=int(params.get('light',50))
        exposure=int(params.get('exposure',4000))
        if not 0<=index<len(seq.frames) or side not in ('left','right') or power not in seq.manifest['schedule']['powers_percent'] or exposure not in seq.manifest['schedule']['exposures_us']:
            raise ValueError('Unsupported sample')
        values=coefficients(seq,index,side)
        predicted=renderer().synthetic_bayer(values,seq.manifest['response'],power/100,np.log2(exposure/4000))
        ref=direct(seq,index,side,power,exposure)
        depth=read(seq,index,side+'_depth')
        valid=depth[(depth>0)&(depth<=20)]
        small={ k:v[:,::12,::12] for k,v in values.items() }
        curve=[ float(renderer().synthetic_bayer(small,seq.manifest['response'],p/100,np.log2(exposure/4000)).mean()/65535*100) for p in seq.manifest['schedule']['powers_percent'] ]
        return dict(eye=side,clipped=float((predicted==65535).mean()*100),dark=float((predicted<655).mean()*100),
                    qa=qa_statistics(ref,predicted,renderer()) if ref is not None else None,
                    depth_histogram=np.histogram(valid,bins=20,range=(0,20))[0].tolist(),brightness=curve)


def image(sequence,index,eye,mode,power,exposure,limit,native=False):
    if mode in ('relight','error','direct'):
        values=coefficients(sequence,index,eye)
        raw=renderer().synthetic_bayer(values,sequence.manifest['response'],power/100,float(np.log2(exposure/4000)))
        if mode!='relight':
            ref=direct(sequence,index,eye,power,exposure)
            if ref is None:
                raise ValueError('No direct image at this setting. Try 50% at 4000 µs or 30%, 70%, 100%.')
            if mode=='error':
                error=cv2.absdiff(raw,ref)
                return cv2.applyColorMap(np.minimum(error,255).astype(np.uint8),cv2.COLORMAP_INFERNO)
            raw=ref
        bgr=renderer().display_bayer(raw)
    elif mode in ('A','F','C1','C2'):
        value=coefficients(sequence,index,eye)[mode].astype(np.float32).mean(axis=0)
        signed=np.sign(value)*np.log1p(np.abs(value)*100)/np.log(101)
        bgr=cv2.applyColorMap(np.clip(128+127*signed,0,255).astype(np.uint8),cv2.COLORMAP_TWILIGHT_SHIFTED)
        bgr=cv2.resize(bgr,tuple(sequence.manifest['image_size']),interpolation=cv2.INTER_NEAREST)
    elif mode=='sweep':
        values={ k:v[:,::10,::10] for k,v in coefficients(sequence,index,eye).items() }
        rows=[]
        for e in sequence.manifest['schedule']['exposures_us']:
            rows.append(np.hstack([ renderer().render(values,sequence.manifest['response'],p/100,np.log2(e/4000)) for p in sequence.manifest['schedule']['powers_percent'] ]))
        return np.vstack(rows)
    elif mode=='reference':
        bgr=renderer().display_bayer(read(sequence,index,eye+'_reference'))
    elif mode=='depth':
        z=read(sequence,index,eye+'_depth')
        bgr=cv2.applyColorMap(np.clip(z*(255/limit),0,255).astype(np.uint8),cv2.COLORMAP_TURBO)
        bgr[z<=0]=0
    elif mode=='valid':
        bgr=cv2.cvtColor(read(sequence,index,eye+'_valid')*255,cv2.COLOR_GRAY2BGR)
    elif mode=='normals':
        normals=read(sequence,index,eye+'_normals').astype(np.float32)
        bgr=np.clip((normals[:,:,::-1]+1)*127.5,0,255).astype(np.uint8)
        bgr[read(sequence,index,eye+'_valid')==0]=0
    else:
        raise ValueError('Unknown sequence modality')
    return bgr if native else cv2.resize(bgr,(960,600),interpolation=cv2.INTER_AREA)


# Keep decompression and full-resolution Bayer computation off the API loop.
render_lock=threading.Lock()


def frame(entry,index,params):
    with render_lock:
        sequence=load(entry)
        schedule=sequence.manifest['schedule']
        power=int(params.get('light',50))
        exposure=int(params.get('exposure',4000))
        eye=params.get('eye','stereo')
        mode=params.get('mode','relight')
        limit=int(params.get('range',10))
        if (not 0<=index<len(sequence.frames) or eye not in ('left','right','stereo') or not 1<=limit<=20
            or power not in schedule['powers_percent'] or exposure not in schedule['exposures_us']):
            raise ValueError('Invalid frame or display settings')
        eyes=('left','right') if eye=='stereo' else (eye,)
        native=params.get('native')=='1'
        images=[ image(sequence,index,side,mode,power,exposure,limit,native) for side in eyes ]
        if params.get('compare')=='1':
            power_b=int(params['lightB'])
            exp_b=int(params['exposureB'])
            if power_b not in schedule['powers_percent'] or exp_b not in schedule['exposures_us']:
                raise ValueError('Invalid comparison settings')
            images=[np.vstack([np.hstack(images),np.hstack([image(sequence,index,side,'relight',power_b,exp_b,limit,native) for side in eyes])])]
        if native:
            ok,data=cv2.imencode('.png',np.hstack(images))
            if not ok:
                raise ValueError('PNG encoding failed')
            return data.tobytes()
        ok,data=cv2.imencode('.jpg',np.hstack(images),[cv2.IMWRITE_JPEG_QUALITY,93])
        if not ok:
            raise ValueError('Unable to encode sequence preview')
        return data.tobytes()
