# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Streamable geometry for the detail zone. No private imagery or cameras in the output."""
from pathlib import Path
import numpy as np,json,bpy
from scipy.ndimage import maximum_filter,gaussian_filter
from PIL import Image
from plants_web import pack_plants
root=Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(root/'model/Culvert110_natural.blend'),load_ui=False,use_scripts=False)
entries={}
dg=bpy.context.evaluated_depsgraph_get()
for ob in bpy.context.scene.objects:
    if ob.get('asset') or ob.type not in ('MESH','CURVE'): continue
    o=ob.evaluated_get(dg)
    m=o.to_mesh()
    if not m.materials or not len(m.polygons):continue
    mat=m.materials[0].name
    if mat in ['zinc','liner'] or ob.name.startswith(('Collar','Joint wear')):continue
    key={'earth':'ground','left':'left','right':'right','mud':'mud','Runoff | water 1.333':'water'}.get(mat,'object')
    if m.color_attributes:key='grass'
    if ob.name.startswith(('Hedgerow','Hanging fibre')):key='grass'
    v=np.zeros((len(m.vertices),3),'f')
    m.vertices.foreach_get('co',v.ravel())
    M=np.array(o.matrix_world)
    v=(v@M[:3,:3].T+M[:3,3]).astype('f')
    f=np.zeros((len(m.loop_triangles),3),'i')
    m.loop_triangles.foreach_get('vertices',f.ravel())
    bound=4.98 if key=='water' else 6
    f=f[np.all(v[:,0][f]<bound,axis=1)]
    if not len(f):o.to_mesh_clear();continue
    col=np.zeros((len(v),4),'f')
    if m.color_attributes:
        m.color_attributes[0].data.foreach_get('color_srgb',col.ravel())
    else:
        col[:,:3]=np.clip(np.array(m.materials[0].diffuse_color[:3])**(1/2.2),0,1)
    if key=='ground':
        col[:,0]=v[:,0]/7+4/7
        col[:,1]=(3.5-v[:,1])/7
    elif key in ('left','right','mud'):
        uv=m.uv_layers[0].data
        vi=np.empty(len(uv),'i')
        tex=np.empty((len(uv),2),'f')
        m.loops.foreach_get('vertex_index',vi);uv.foreach_get('uv',tex.ravel())
        col[vi,:2]=tex
        col[:,1]=1-col[:,1]
    ids,rev=np.unique(f,return_inverse=True)
    entries.setdefault(key,[]).append((v[ids],rev.reshape(-1,3),col[ids]))
    o.to_mesh_clear()
# Approximate the directional sun shadow by height samples in a slanted light frame.
n=1800
def shadowcoords(p):
    q=p[:,:2]+p[:,2:3]*np.array([[.2,-.42]])
    return np.clip(((q+5.4)*165).astype(int),0,n-1).T
h=np.full((n,n),-2.,'f')
for k,batches in entries.items():
    if k=='water':continue
    for v,f,c in batches:
        x,y=shadowcoords(v);np.maximum.at(h,(x,y),v[:,2])
        if k in ('left','right','ground'):
            xyz=v[f].mean(1)
            np.maximum.at(h,tuple(shadowcoords(xyz)),xyz[:,2])
pack_plants(h,shadowcoords)
h=gaussian_filter(maximum_filter(h,5),1.)
Image.fromarray(np.uint8(np.clip(h.T/4,0,1)*255)).save(root/'site/bank/depth.png')
info={}
for key,batches in entries.items():
    verts=[];faces=[];colors=[];count=0
    for v,f,c in batches:
        verts.append(v);colors.append(c);faces.append(f+count);count+=len(v)
    v=np.concatenate(verts);c=np.concatenate(colors);f=np.concatenate(faces)
    x,y=shadowcoords(v)
    shade=np.clip((h[x,y]-v[:,2]-.037)*6,0,1)
    p=np.stack([v[:,0],v[:,2],-v[:,1]],1)
    lo=p.min(0);scale=np.maximum(np.ptp(p,axis=0),.0001)/65535
    q=np.zeros((len(p),12),'u1')
    q[:,:6]=np.rint((p-lo)/scale).astype('<u2').view('u1')
    q[:,6:9]=np.rint(np.clip(c[:,:3],0,1)*255).astype('u1')
    q[:,9]=np.rint(255*shade).astype('u1')
    q.tofile(root/('work/'+key+'.v'));f.astype('<u4').tofile(root/('work/'+key+'.f'))
    info[key]=dict(lo=lo.tolist(),scale=scale.tolist(),count=len(v),faces=len(f))
    print(key,len(v),len(f))
    if key in ('left','right','mud','ground'):
        if key=='ground':path=root/'work/dronefit/ground_field.jpg'
        else:path=root/'work/natural/maps'/(key+'_color.png')
        Image.open(path).convert('RGB').save(root/('site/'+key+'.jpg'),quality=93)
(root/'work/extra.json').write_text(json.dumps(dict(meshes=info)))
