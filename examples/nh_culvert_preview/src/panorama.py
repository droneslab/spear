# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Equirectangular Cycles nodes for the inspection viewer."""
import os
import bpy,sys
from pathlib import Path
from mathutils import Vector
root=Path(__file__).resolve().parents[1]
woods=bool(os.environ.get('WOODLAND'))
name='woodland' if woods else 'natural' if os.environ.get('NATURAL') else 'portal'
bpy.ops.wm.open_mainfile(filepath=str(root/'model'/f'Culvert110_{name}.blend'),load_ui=False,use_scripts=False)
s=bpy.context.scene
dev=bpy.context.preferences.addons['cycles'].preferences
dev.compute_device_type='OPTIX'
for device in dev.get_devices_for_type('OPTIX'):device.use=device.type=='OPTIX'
s.cycles.device='GPU'
natural=woods or bool(os.environ.get('NATURAL'))
if natural:s.cycles.denoiser='OPTIX'
s.cycles.samples=int(os.environ.get('PANO_SAMPLES','24'));s.cycles.adaptive_threshold=.025
s.render.resolution_x=int(os.environ.get('PANO_WIDTH','4096'))
s.render.resolution_y=s.render.resolution_x//2
exterior=s.view_settings.exposure
s.render.use_persistent_data=True
s.render.image_settings.file_format='JPEG';s.render.image_settings.quality=97
for name in sys.argv[1:]:
    cam=bpy.data.objects[name]
    s.camera=cam;cam.data.type='PANO';cam.data.panorama_type='EQUIRECTANGULAR'
    cam.rotation_euler=Vector((-1,0,0) if name=='Creek' else (1,0,0)).to_track_quat('-Z','Y').to_euler()
    light=bpy.data.objects['Inspection beam']
    light.location=cam.location+cam.rotation_euler.to_matrix()@Vector((.08,.035,.015))
    light.rotation_euler=cam.rotation_euler.copy()
    light.data.energy=0 if name in ("3_066","Entry","Runoff","Creek") else 22
    if name=='Phone':s.view_settings.exposure=exterior-.72 if woods else 1.05 if natural else 1.8
    elif light.data.energy>0:s.view_settings.exposure=2.7
    else:s.view_settings.exposure=exterior
    cam.data.dof.use_dof=False
    s.render.filepath=str(root/os.environ.get('OUT','site/real' if natural else 'site/look')/(name+'-sphere.jpg'))
    bpy.ops.render.render(write_still=True)
