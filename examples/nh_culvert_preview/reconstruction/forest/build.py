from inspect_a import *
from pathlib import Path
import struct
rng=np.random.default_rng(557)
for i,name in enumerate(['tree_small_02','jacaranda_tree']):
 g=dict(asset=dict(version='2.0',generator='Medina LOD / Poly Haven CC0'),nodes=[dict(name=name,mesh=0)],scene=0,scenes=[dict(nodes=[0])],materials=[],images=[],textures=[],accessors=[],bufferViews=[],meshes=[dict(primitives=[],name=name)])
 b=bytearray()
 def block(data):
  offset=len(b);b.extend(data);b.extend(bytes(-len(b)%4));g['bufferViews'].append(dict(buffer=0,byteOffset=offset,byteLength=len(data)));return len(g['bufferViews'])-1
 def arr(x):
  a=dict(bufferView=block(x.tobytes()),count=len(x),type=('SCALAR' if x.ndim==1 else 'VEC'+str(x.shape[1])),componentType=(5123 if x.dtype==np.uint16 else 5126))
  if a['type']=='VEC3':a.update(min=x.min(0).tolist(),max=x.max(0).tolist())
  g['accessors'].append(a);return len(g['accessors'])-1
 for j,(part,v,n,uv,f,tex) in enumerate(read(name)):
  mat=dict(name=part,pbrMetallicRoughness=dict(baseColorTexture=dict(index=j),metallicFactor=0,roughnessFactor=.85),doubleSided=True)
  if part=='leaves':
   tex='jacaranda_tree-rgba.png'
   mat.update(alphaMode='MASK',alphaCutoff=.32)
   m=[4400,11200][i]
   ids=rng.choice(len(v),m)
   c=v[ids];h=c[:,1].copy()
   u0=rng.uniform(0,6.28,m)
   a=np.column_stack([np.sin(u0),np.zeros(m),np.cos(u0)])
   b0=np.cross(a,[0.,1.,0.])
   a0=rng.uniform(-.5,1.32,m)
   z=np.cos(a0)[:,None]*b0+np.sin(a0)[:,None]*np.array([0.,1.,0.])
   a*=rng.uniform(.7,1.26,(m,1))*[.152,.565][i]
   z*=rng.uniform(.80,1.29,(m,1))*[.084,.334][i]
   v=(c[:,None,:]+a[:,None,:]*np.array([[-1],[1],[1],[-1]])+z[:,None,:]*np.array([[-1],[-1],[1],[1]])).reshape(-1,3)
   uv=np.tile(np.array([[.144,.011],[1,.011],[1,.449],[.144,.449]]),(m,1))
   n=np.cross(a,z)
   n[n[:,1]<0]*=-1;n[:,1]+=.002
   n/=np.linalg.norm(n,axis=1)[:,None];n=n.repeat(4,axis=0)
   f=(np.arange(m)[:,None]*4+np.array([0,1,2,2,3,0])).ravel()
  else:
   f=np.fromfile(name+'_'+part,'u4')
   a,f=np.unique(f,return_inverse=True)
   v,n,uv=v[a],n[a],uv[a]
  assert len(v)<65535
  g['materials'].append(mat);g['textures'].append(dict(source=j));g['images'].append(dict(bufferView=block(Path(tex).read_bytes()),mimeType='image/png' if tex.endswith('.png') else 'image/jpeg'))
  g['meshes'][0]['primitives'].append(dict(attributes=dict(POSITION=arr(v.astype('f')),NORMAL=arr(n.astype('f')),TEXCOORD_0=arr(uv.astype('f'))),indices=arr(f.astype('u2')),material=j))
  print(name,part,len(f)//3,v.min(0),v.max(0))
 g['buffers']=[dict(byteLength=len(b))]
 data=json.dumps(g,separators=(',',':')).encode();data+=b' '*(-len(data)%4)
 data=struct.pack('<4sIII4s',b'glTF',2,len(data)+len(b)+28,len(data),b'JSON')+data+struct.pack('<I4s',len(b),b'BIN\0')+b
 Path('../../site/forest/'+name+'.glb').write_bytes(data)
