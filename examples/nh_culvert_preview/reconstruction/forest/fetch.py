import json,hashlib,concurrent.futures as cf,subprocess
from pathlib import Path
meta={}
jobs=[]
for name in ['tree_small_02','jacaranda_tree']:
 d=json.load(open(name+'.json'))
 m=d['gltf']['1k']['gltf']
 meta[name]=dict(source='https://polyhaven.com/a/'+name,authors=json.load(open('assets.json'))[name]['authors'],license='CC0 1.0 https://polyhaven.com/license')
 jobs.extend([(name+'.gltf',m),*[(k,v) for k,v in m['include'].items() if k.endswith('.bin') or 'diff' in k],(name+'-alpha.png',d['leaves_alpha']['1k']['png'])])
Path('CREDITS.json').write_text(json.dumps(meta,indent=2))
def get(pair):
 k,v=pair
 p=Path(k);p.parent.mkdir(parents=True,exist_ok=True)
 if not p.exists():subprocess.run(['curl','-sfSL','--retry','2','-o',k,v['url']],check=True)
 assert hashlib.md5(p.read_bytes()).hexdigest()==v['md5']
 print(k,p.stat().st_size,flush=True)
with cf.ThreadPoolExecutor(8) as pool:list(pool.map(get,jobs))
