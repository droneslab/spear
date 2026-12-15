# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Pack the two spring shrub meshes for the woodland extension."""
from pathlib import Path
import bpy,json,numpy as np
root=Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(root/'model/Culvert110_woodland.blend'),load_ui=False,use_scripts=False)
positions=[];colors=[];faces=[];size=0
for key in ('Briar shoots','May leaf buds'):
    mesh=bpy.data.objects[key].data
    coords=np.empty((len(mesh.vertices),3),'f')
    color=np.empty((len(mesh.vertices),4),'f')
    ids=np.empty((len(mesh.loop_triangles),3),'i')
    mesh.vertices.foreach_get('co',coords.ravel())
    mesh.loop_triangles.foreach_get('vertices',ids.ravel())
    mesh.color_attributes[0].data.foreach_get('color_srgb',color.ravel())
    if key=='Briar shoots':
        color[:,2]=0.
    else:
        # Each five-vertex leaf has a pair at the petiole and centre plus a tip.
        # Keep its bent midline and transform it into a scanned leaf texture patch.
        leaf=coords.reshape(-1,5,3)
        first=leaf[:,:2].mean(1)
        last=leaf[:,4]
        half=(leaf[:,3]-leaf[:,2])*.59
        mid=leaf[:,2:4].mean(1)
        coords=np.stack([v for anchor in [first,mid,last] for v in (anchor-half,anchor+half)],axis=1).reshape(-1,3)
        ids=(np.arange(len(leaf))[:,None,None]*6+np.array([[0,1,2],[1,3,2],[2,3,4],[3,5,4]])).reshape(-1,3)
        color=np.tile(np.array([[.715,.312,1],[.715,.465,1],[.483,.312,1],[.483,.465,1],[.248,.312,1],[.248,.465,1]],'f'),(len(leaf),1))
    positions.append(coords[:,[0,2,1]]*[1,1,-1])
    colors.append(color[:,:3])
    faces.append(ids+size);size+=len(coords)
p=np.ascontiguousarray(np.vstack(positions));f=np.vstack(faces)
lo=p.min(0);scale=np.ptp(p,axis=0)/65535.
q=np.zeros((len(p),12),'u1')
q[:,:6]=np.rint((p-lo)/scale).astype('<u2').view('u1')
q[:,6:9]=np.rint(np.clip(np.vstack(colors),0,1)*255).astype('u1')
q.tofile(root/'work/briar.v')
f.astype('<u4').tofile(root/'work/briar.f')
info=dict(lo=lo.tolist(),scale=scale.tolist(),count=len(p),faces=len(f))
(root/'work/briar.json').write_text(json.dumps(info))
print(info)
