import numpy as np,json
def read(name):
 g=json.load(open(name+'.gltf'));b=open(name+'.bin','rb').read()
 def get(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']]
  return np.frombuffer(b,{5123:'u2',5125:'u4',5126:'f4'}[a['componentType']],offset=v['byteOffset'],count=v['byteLength']//(2 if a['componentType']==5123 else 4)).reshape(a['count'],-1)
 for p in g['meshes'][0]['primitives']:
  m=g['materials'][p['material']];base=m['pbrMetallicRoughness']['baseColorTexture']
  tex=g['images'][g['textures'][base['index']]['source']]['uri']
  a=p['attributes'];uv=get(a['TEXCOORD_'+str(base.get('texCoord',0))])
  if 'extensions' in base:
   e=base['extensions']['KHR_texture_transform'];uv=(uv*e['scale']+e['offset']).astype('f')
  yield m['name'].split('_')[-1],get(a['POSITION']),get(a['NORMAL']),uv,get(p['indices']).reshape(-1,3),tex
if __name__=='__main__':
 for n in ['tree_small_02','jacaranda_tree']:
  for part,v,nm,uv,f,tex in read(n):
   print(part,tex)
   if part=='leaves':
    print(np.round(uv[:23],3),f[:20])
