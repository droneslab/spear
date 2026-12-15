# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import bpy
from mathutils import Vector
from pathlib import Path
import numpy as np
p=Path(__file__).resolve().parents[1]/'model/Culvert110_review.blend'
bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)
s=bpy.context.scene
dg=bpy.context.evaluated_depsgraph_get()
print('Meshes',len([o for o in s.objects if o.type=='MESH']),'faces',sum(len(o.data.polygons) for o in s.objects if o.type=='MESH'))
print('Layer groups',[(name,len(c.objects)) for name,c in bpy.data.collections.items()])
failures=0
for h in (.25,.60,.9):
    for z in (-.18,0,.18):
        hit,loc,normal,idx,obj,mat=s.ray_cast(dg,(-3,z,h),(1,0,0),distance=72)
        failures+=int(hit)
        print(h,z,'hit',hit,obj and obj.name,tuple(loc))
d=[]
for x in np.linspace(.05,65.96,275):
    for angle in np.linspace(0,2*np.pi,16,endpoint=False):
        ray=Vector((0,np.cos(angle),np.sin(angle)))
        centre=Vector((x,0,.6))
        hit,loc,n,i,o,m=s.ray_cast(dg,centre,ray,distance=1.)
        if not hit: print('Hole',x,angle)
        else:d.append((loc-centre).length)
print('Radial first hits (incl. bed)',len(d),np.percentile(d,[0,1,10,50,99,100]))


assert not failures and len(d)==4400 and min(d)>.48
