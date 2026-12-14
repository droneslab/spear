# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Fixed-light route video. Only expose a finalized, verified movie."""
import contextlib
import json
import subprocess
import cv2
import imageio_ffmpeg

from route_studio import library, runtime
import component_sequence_pipeline as pipeline


class Cancelled(Exception):
    pass


def prepare(store,row,job,progress):
    route=runtime.document(store,row)
    identity=runtime.survey_identity(store,row,route)
    if not row.get("validation",{}).get("passed") or route['sha256']!=job['arguments']['route_sha256'] or row['validation'].get('route_sha256')!=route['sha256']:
        raise ValueError('Route changed. Validate and prepare this revision again.')
    source=next((entry for entry in library.catalog(store) if entry.get('route_id')==row['id']
                 and entry.get('sha256')==row['sha256']),None)
    sequence=library.load(source) if source else None
    count=len(route['samples'])
    if sequence and (sequence.manifest['route']['sha256']!=route['sha256'] or len(sequence.frames)!=count):
        raise ValueError('Recorded sequence does not match route')
    key=pipeline.digest(dict(route=route['sha256'],identity=identity,source=source and source['id'],
                             recipe='fixed50_crop900_v1'))
    folder=store.root/'previews'/key
    folder.mkdir(exist_ok=True)
    video=folder/'preview.mp4'
    receipt=folder/'preview.json'
    if receipt.exists() and video.exists():
        cached=json.loads(receipt.read_text())
        if cached.get('video_sha256')==pipeline.parents.sha256_file(video):
            return cached
    work=folder/'preview.partial.mp4'
    frames=[]
    def check():
        if store.get('jobs',job['id']).get('stop_requested'):
            raise Cancelled('Preparation stopped')
    check()
    with contextlib.ExitStack() as stack:
        capture_rgb=ev=None
        for i,sample in enumerate(route['samples']):
            check()
            file=folder/f'{i:06d}.png'
            exposure=file.with_suffix('.json')
            if file.exists() and (sequence or exposure.exists()):
                if not sequence:
                    ev=json.loads(exposure.read_text())['exposure_ev']
            else:
                if sequence:
                    raw=library.read(sequence,i,'left_reference')
                    display=library.renderer().display_bayer(raw)
                    image=cv2.resize(display,(960,600),interpolation=cv2.INTER_AREA)[:,30:930]
                else:
                    if capture_rgb is None:
                        progress(dict(phase='Opening preview camera',completed=i,total=count))
                        capture_rgb=stack.enter_context(runtime.preview_camera(route,folder,50))
                    rgb=capture_rgb(sample['pose'])[:,30:930]
                    display,ev,_=runtime.preview_display(rgb,ev,route['fps'])
                    image=display[:,:,::-1]
                temp=file.with_suffix('.tmp.png')
                if image.shape!=(600,900,3) or not cv2.imwrite(str(temp),image):
                    raise IOError(str(temp))
                if not sequence:
                    exposure.write_text(json.dumps(dict(exposure_ev=ev)))
                temp.replace(file)
            frames.append(dict(index=i,timestamp_ns=sample['timestamp_ns'],exposure_ev=ev))
            if i%10==0 or i+1==count:
                progress(dict(phase='Preparing route frames',completed=i+1,total=count))
    check()
    progress(dict(phase='Encoding route video',completed=count,total=count))
    argv=[imageio_ffmpeg.get_ffmpeg_exe(),'-loglevel','error','-y','-framerate',str(route['fps']),
          '-i',str(folder/'%06d.png'),'-an','-c:v','libx264','-threads','4','-preset','fast',
          '-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(work)]
    with (folder/'ffmpeg.log').open('a') as log:
        with subprocess.Popen(argv,stdout=log,stderr=log) as proc:
            try:
                while proc.poll() is None:
                    check()
                    try:proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:pass
            finally:
                if proc.poll() is None:proc.kill()
            if proc.returncode:raise RuntimeError('Video encoding failed. See '+str(folder/'ffmpeg.log'))
    check()
    if imageio_ffmpeg.count_frames_and_secs(str(work))[0]!=count:
        raise ValueError('Incomplete route video')
    work.replace(video)
    result=dict(status='complete',route_sha256=row['sha256'],key=key,path=str(video),identity=identity,
                fps=route['fps'],width=900,height=600,crop_left_px=30,light_percent=50,frame_count=count,frames=frames,
                video_sha256=pipeline.parents.sha256_file(video),
                exposure_mode='Saved reference · 4,000 µs · 12 dB' if sequence else 'Smoothed auto display exposure')
    pipeline.write_json(receipt,result)
    for file in folder.glob('[0-9]'*6+'.png'):
        file.unlink(missing_ok=True)
        file.with_suffix('.json').unlink(missing_ok=True)
    return result
