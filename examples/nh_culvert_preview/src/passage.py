# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Render a real camera move through the model, without frame interpolation."""
from pathlib import Path
import os
import bpy,sys,json,math,time
from mathutils import Vector
root=Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(root/('model/Culvert110_natural.blend' if os.environ.get('NATURAL') else 'model/Culvert110_portal.blend')),load_ui=False,use_scripts=False)
s=bpy.context.scene
dev=bpy.context.preferences.addons['cycles'].preferences
dev.compute_device_type='OPTIX'
for device in dev.get_devices_for_type('OPTIX'):
    device.use=device.type=='OPTIX'
s.cycles.device='GPU'
s.cycles.samples=9
s.cycles.adaptive_threshold=.052
s.cycles.max_bounces=6
s.cycles.use_animated_seed=False
s.cycles.use_denoising=True
s.cycles.denoiser='OPTIX'
s.render.resolution_x=1280;s.render.resolution_y=720
s.render.use_persistent_data=True
s.render.image_settings.file_format='JPEG';s.render.image_settings.quality=98
s.render.fps=18
cam=bpy.data.objects['Walk'];s.camera=cam;cam.data.lens=18.2
beam=bpy.data.objects['Inspection beam']
def fade(t):
    t=max(0,min(1,t))
    return t*t*(3-2*t)
natural=bool(os.environ.get('NATURAL'))
exterior=s.view_settings.exposure
frames=root/('work/natural/frames' if natural else 'work/passage')
frames.mkdir(parents=True,exist_ok=True)
rows=[]
for i in range(162):
    t=i/161
    x=-3.85+8.85*(t-.60*math.sin(2*math.pi*t)/(2*math.pi))
    entry=fade((x+3.85)/3.95)
    lateral=.55*(1-entry)+.027*math.sin(t*6.283)
    h=1.17-.55*entry
    cam.location=(x,lateral,h)
    delta=Vector((1,-.172*(1-entry),-.163*(1-entry)-.022+.014*math.sin(8*t)))
    cam.rotation_euler=delta.to_track_quat('-Z','Y').to_euler()
    beam.location=cam.location+cam.rotation_euler.to_matrix()@Vector((.075,.035,.01))
    beam.rotation_euler=cam.rotation_euler.copy()
    beam.data.energy=22*fade((x+2.1)/2.95)
    s.view_settings.exposure=exterior+(2.63-exterior)*fade((x+1.45)/3.32)
    path=frames/f'{i:04d}.jpg'
    rows.append(dict(frame=i,eye=list(cam.location),rotation=list(cam.rotation_euler),power=beam.data.energy,display_ev=s.view_settings.exposure))
    if path.exists() and path.stat().st_size>10000:continue
    s.render.filepath=str(path)
    bpy.ops.render.render(write_still=True)
    print('Finished view',i,time.time(),flush=True)
(root/('site/real' if natural else 'site/look')/'track.json').write_text(json.dumps(rows))
