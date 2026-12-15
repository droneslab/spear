# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""CPU-only orthographic triangle raster and horizon bake for the inlet and creek."""
import bpy
import numpy as np
from scipy.ndimage import gaussian_filter
from pathlib import Path
from PIL import Image
import ctypes,subprocess,time

root=Path(__file__).resolve().parents[1]
work=root/'work/shadow'; work.mkdir(exist_ok=True,parents=True)
dest=root/'site/shadow';dest.mkdir(exist_ok=True,parents=True)
N=4096; H=2048
src=r'''
#include <cmath>
#include <algorithm>
using namespace std;
constexpr int N=4096,H=2048;
constexpr float xp=11.5f,yp=8.5f,S=17.f;
extern "C" void raster(int faces,float *v,int* idx,int* loops,float *uv,int alpha,unsigned char* opacity,int type,float* sun,float* canopy,float* zen,float* under) {
    for(int tri=0;tri<faces;tri++){
        int offset=tri*3;
        float *a=v+3*idx[offset], *b=v+3*idx[offset+1], *c=v+3*idx[offset+2];
        for(int pass=0;pass<2;pass++){
            if(pass && type==2)continue;
            int n=pass?H:N;
            float scale=n/S;
            auto X=[&](float* p){return (p[0]+xp+(pass?0:.20f*p[2]))*scale-.5f;};
            auto Y=[&](float* p){return (p[1]+yp-(pass?0:.42f*p[2]))*scale-.5f;};
            float ax=X(a),ay=Y(a),bx=X(b),by=Y(b),cx=X(c),cy=Y(c);
            int xmin=max(0,(int)ceil(min({ax,bx,cx}))),xmax=min(n-1,(int)floor(max({ax,bx,cx})));
            int ymin=max(0,(int)ceil(min({ay,by,cy}))),ymax=min(n-1,(int)floor(max({ay,by,cy})));
            if(xmin>xmax||ymin>ymax)continue;
            float den=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax);
            if(abs(den)<1e-7f)continue;
            float* target=pass?(type==1?under:zen):(type==2?canopy:sun);
            for(int y=ymin;y<=ymax;y++)for(int x=xmin;x<=xmax;x++){
                float j=((x-ax)*(cy-ay)-(y-ay)*(cx-ax))/den;
                float k=((bx-ax)*(y-ay)-(by-ay)*(x-ax))/den;
                if(j<0||k<0||j+k>1)continue;
                float z=a[2]+j*(b[2]-a[2])+k*(c[2]-a[2]);
                int q=y*n+x;
                if(target[q]>=z)continue;
                if(alpha){
                    float *f=uv+loops[offset]*2,*g=uv+loops[offset+1]*2,*h=uv+loops[offset+2]*2;
                    int tx=(int)floor((f[0]*(1-j-k)+g[0]*j+h[0]*k)*alpha)&(alpha-1);
                    int ty=(int)floor((f[1]*(1-j-k)+g[1]*j+h[1]*k)*alpha)&(alpha-1);
                    if(opacity[ty*alpha+tx]<143)continue;
                }
                target[q]=z;
            }
        }
    }
}

extern "C" void ambient(float* z,float* vegetation,float* out){
    const int dirs=12,samples=10;
    int offsets[dirs][samples];float dist[dirs][samples];
    int steps[samples]={1,2,4,7,11,17,27,42,67,115};
    for(int i=0;i<dirs;i++){
      float a=6.2831853f*(i+.1f)/dirs;
      for(int j=0;j<samples;j++){
       int dx=round(cos(a)*steps[j]),dy=round(sin(a)*steps[j]);
       offsets[i][j]=dy*H+dx;
       dist[i][j]=hypot(dx,dy)*S/H;
      }
    }
    #pragma omp parallel for num_threads(8)
    for(int y=0;y<H;y++)for(int x=0;x<H;x++){
      int q=y*H+x;
      float base=z[q],blocked=0;
      if(base<-.5f){out[q]=1;continue;}
      for(int i=0;i<dirs;i++){
        float occ=0,leaf=0;
        for(int j=0;j<samples;j++){
          if(x<steps[j]||x>=H-steps[j]||y<steps[j]||y>=H-steps[j])break;
          int p=q+offsets[i][j];
          float d=dist[i][j];
          float dz=max(0.f,z[p]-base-.004f);
          float ao=dz*dz/(d*d+dz*dz);
          occ=max(occ,ao/(1.f+1.6f*d));
          float dl=max(0.f,vegetation[p]-base-.009f);
          leaf+=dl*dl/(d*d+dl*dl)/(1.f+4.f*d);
        }
        blocked+=occ+(1.f-occ)*min(.58f,leaf*.112f);
      }
      out[q]=max(.14f,1.f-1.36f*blocked/dirs);
    }
}
'''
subprocess.run(['g++','-O3','-fopenmp','-shared','-fPIC','-x','c++','-','-o',str(work/'raster.so')],input=src.encode(),check=True)
lib=ctypes.CDLL(str(work/'raster.so'))
def pointer(x):return ctypes.c_void_p(x.ctypes.data)
sun,canopy,zen,under=[np.full((n,n),-1,'f') for n in (N,N,H,H)]
targets=[pointer(a) for a in (sun,canopy,zen,under)]
bpy.ops.wm.open_mainfile(filepath=str(root/'model/Culvert110_woodland.blend'),load_ui=False,use_scripts=False)
dg=bpy.context.evaluated_depsgraph_get()
arrays={};alpha={}
def get_alpha(m):
    if m.name in alpha:return alpha[m.name]
    for n in m.node_tree.nodes:
        if n.type=='TEX_IMAGE' and n.image and ('alpha' in n.image.filepath or m.name.startswith(('leaves','branches'))):
            w,h=n.image.size
            assert w==h and w and not (w&(w-1))
            rgba=np.empty((h,w,4),'f')
            n.image.pixels.foreach_get(rgba.ravel())
            a=rgba[:,:,0 if 'alpha' in n.image.filepath else 3]
            print(m.name,'coverage',np.mean(a>.56))
            alpha[m.name]=np.uint8(np.clip(a*255,0,255))
            return alpha[m.name]
    alpha[m.name]=None
def data(m):
    v=np.empty((len(m.vertices),3),'f')
    m.vertices.foreach_get('co',v.ravel())
    tris=m.loop_triangles
    f=np.empty((len(tris),3),'i')
    layer=np.empty(len(tris),'i')
    tris.foreach_get('vertices',f.ravel())
    tris.foreach_get('material_index',layer)
    loops=np.empty_like(f);tris.foreach_get('loops',loops.ravel())
    tex=np.empty((len(m.loops),2),'f')
    if m.uv_layers:m.uv_layers.active.data.foreach_get('uv',tex.ravel())
    pieces=[]
    for i in np.unique(layer):
        mat=m.materials[i]
        if mat.name in ('Foam','Runoff | water 1.333','liner'):continue
        kind=0
        if mat.name.startswith(('grass','weed','nettle','dandelion','Hedgerow','Fine sedges','Water grass','May leaf')):kind=1
        if mat.name.startswith(('leaves','branches','trunk','Creek bark','Briar shoots')):kind=2
        a=get_alpha(mat) if m.uv_layers and mat.node_tree else None
        pieces.append((f[layer==i],loops[layer==i],kind,a))
    return v,tex,pieces
since=time.time()
for i,ob in enumerate(bpy.context.scene.objects):
    if ob.type not in ('MESH','CURVE') or ob.hide_render:continue
    if ob.type=='CURVE':
        o=ob.evaluated_get(dg);m=o.to_mesh()
        local,tex,pieces=data(m);o.to_mesh_clear()
    else:
        if ob.data not in arrays:arrays[ob.data]=data(ob.data)
        local,tex,pieces=arrays[ob.data]
    mat=np.asarray(ob.matrix_world,dtype='f')
    world=np.ascontiguousarray(local@mat[:3,:3].T+mat[:3,3])
    for f,l,t,a in pieces:
        lib.raster(len(f),pointer(world),pointer(f),pointer(l),pointer(tex),len(a) if a is not None else 0,pointer(a) if a is not None else None,t,*targets)
    if i%1000==0:print('bake',i,round(time.time()-since,2))
for name,a in zip(('sun','canopy','zen','under'),(sun,canopy,zen,under)):
    print(name,np.percentile(a,[0,10,50,90,100]))
    np.save(work/(name+'.npy'),a)
ao=np.empty_like(zen)
lib.ambient(pointer(zen),pointer(under),pointer(ao))
np.save(work/'ao.npy',ao)
print('AO',np.percentile(ao,[0,10,50,90,100]))
# Softening the crown shadows in proportion to their typical separation from the stream.
cover=np.zeros_like(canopy)
for a,b,s in ((-.5,2.,2.5),(2.,6.,5.),(6.,30.,10.)):
    cover+=gaussian_filter(np.float32((canopy>a)&(canopy<=b)),s)
def save(name,r,g,b):
    data=np.stack([r,g,b],axis=2)
    Image.fromarray(data).save(dest/(name+'.webp'),lossless=True,method=3)
    print('saved',name,(dest/(name+'.webp')).stat().st_size)
def pack(x):
    d=np.uint16(np.clip(np.rint((x+1)*512),0,4095))
    return d>>4,(d&15)*17
def u8(x):return np.uint8(np.clip(np.rint(255*x),0,255))
save('sun',*[np.uint8(v) for v in pack(sun)],u8(1.-cover*.87))
save('ao',u8(gaussian_filter(ao,.86)),u8((zen+1)/6),u8((under+1)/6))
print('done',time.time()-since)
