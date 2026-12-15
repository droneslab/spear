from pathlib import Path
import hashlib,concurrent.futures as C,subprocess,json
root=Path('input/assets/plants')
assets='grass_medium_01 grass_medium_02 nettle_plant weed_plant_02 dandelion_01 dry_branches_medium_01'.split()
M=json.load(open('input/assets/models.json'))
def get(url,p):
 p.parent.mkdir(parents=True,exist_ok=True)
 if not p.exists():subprocess.run(['curl','-fsSL','--retry','1','--max-time','55','-A','Culvert110-local visual research, image-texture review',url,'-o',str(p)],check=True)
def metadata(name):
 p=root/name/'files.json'
 get('https://api.polyhaven.com/files/'+name,p)
 d=json.loads(p.read_text())['blend']['1k']['blend']
 return [(name,k,v) for k,v in [(d['url'].split('/')[-1],d)]+list(d.get('include',{}).items())]
def fetch(t):
 name,k,v=t
 p=root/name/k
 try:
  get(v['url'],p)
  assert hashlib.md5(p.read_bytes()).hexdigest()==v['md5']
  print('ok',p)
 except Exception as e:print('ERROR',e,p)
with C.ThreadPoolExecutor(7) as exe:
 tasks=[t for g in exe.map(metadata,assets) for t in g]
 print('total MB',sum(v['size'] for _,_,v in tasks)/1e6)
 list(exe.map(fetch,tasks))
(root/'CREDITS.json').write_text(json.dumps(dict(license='CC0 1.0',source='https://polyhaven.com/license',assets={k:dict(source='https://polyhaven.com/a/'+k,authors=M[k]['authors']) for k in assets}),indent=2))
