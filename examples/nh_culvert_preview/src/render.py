# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
from pathlib import Path
import os
import bpy,sys,json,os,math,time
from mathutils import Matrix,Vector
root=Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(root/('model/Culvert110_natural.blend' if os.environ.get('NATURAL') else 'model/Culvert110_portal.blend')),load_ui=False,use_scripts=False)
s=bpy.context.scene
dev=bpy.context.preferences.addons['cycles'].preferences
dev.compute_device_type='OPTIX'
for device in dev.get_devices_for_type('OPTIX'):
    device.use=device.type=='OPTIX'
s.cycles.device='GPU'
s.cycles.samples=int(sys.argv[1])
s.cycles.adaptive_threshold=.012 if s.cycles.samples>16 else .06
s.render.resolution_x=int(sys.argv[2]);s.render.resolution_y=round(s.render.resolution_x*9/16)
s.render.use_persistent_data=True
params=json.load(open(root/'work/dronefit/metric_cameras.json'))
if 'Creek' in sys.argv[3:] and 'Creek' not in bpy.data.objects:
    with bpy.data.libraries.load(str(root/'model/Culvert110_woodland.blend'),link=False) as (_,data):
        data.objects=['Creek']
    s.collection.objects.link(data.objects[0])
if 'Runoff' in sys.argv[3:] and 'Runoff' not in bpy.data.objects:
    with bpy.data.libraries.load(str(root/'model/Culvert110_natural.blend'),link=False) as (_,data):
        data.objects=['Runoff']
    s.collection.objects.link(data.objects[0])
for i,name in enumerate(sys.argv[3:]):
    if name in params['extrinsics'] and name not in bpy.data.objects:
        a=params['extrinsics'][name];cam=bpy.data.objects['3_066'];cam.location=a['center'];cam.rotation_euler=Matrix(a['rotation_camera_to_world']).to_euler()
        cam.data.lens=params['f']/1600*36
    else:cam=bpy.data.objects[name.split('-')[0]]
    s.camera=cam
    light=bpy.data.objects['Inspection beam']
    inside=name.startswith(('Inside','Throat','Seam','Phone','Station5','Invert'))
    light.location=cam.location+cam.rotation_euler.to_matrix()@Vector((.08,.035,.015))
    light.rotation_euler=cam.rotation_euler.copy()
    light.data.energy=(0 if name.endswith('-off') else 6 if name.endswith('-low') else 22) if inside else 0
    s.view_settings.exposure=float(os.environ.get('EV','1.98' if os.environ.get('NATURAL') else '.72')) if not inside else float(os.environ.get('INTERIOR_EV','2.7'))
    if name=='Phone':s.view_settings.exposure=1.05 if os.environ.get('NATURAL') else 1.8
    if os.environ.get('NATURAL'):
        if os.environ.get('ANGLE'):s.world.node_tree.nodes['Sky orientation'].inputs['Rotation'].default_value[2]=float(os.environ['ANGLE'])
        if os.environ.get('SUN'):bpy.data.objects['Afternoon sun'].data.energy=float(os.environ['SUN'])
    s.render.filepath=str(root/os.environ.get('OUT','work/look')/(name+'.png'))
    t=time.monotonic()
    bpy.ops.render.render(write_still=True)
    print('Rendered',name,'in',time.monotonic()-t,flush=True)
