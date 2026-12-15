# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import concurrent.futures,requests,hashlib,json
from pathlib import Path
folder=Path('input/assets')
assets={'meadow_2':['hdri'],'near_the_river_01':['hdri'],'brown_mud_rocks_01':['Diffuse','Rough','nor_gl','Displacement'],'forest_ground_05':['Diffuse','Rough','nor_gl','Displacement'],'rusty_metal_04':['Diffuse','nor_gl','Rough'],'rust_coarse_01':['Diffuse','nor_gl','Rough'],'metal_plate_02':['Diffuse','nor_gl','Rough'],'leafy_grass':['Diffuse','nor_gl','Displacement'],'brown_mud_02':['Diffuse','nor_gl','Displacement'],'river_small_rocks':['Diffuse','nor_gl','Displacement']}
meta={};jobs=[]
def get(url):
    res=requests.get(url,headers={'User-Agent':'SPEAR-Culvert-LocalStudy/1.0'},timeout=45)
    res.raise_for_status()
    return res
for key,channels in assets.items():
    path=folder/(key+'.json')
    if not path.exists():path.write_bytes(get('https://api.polyhaven.com/files/'+key).content)
    data=json.loads(path.read_text())
    meta[key]=dict(source='https://polyhaven.com/a/'+key,license='CC0 https://polyhaven.com/license',files=[])
    for name in channels:
        if name not in data:continue
        info=data[name]['2k']['hdr' if name=='hdri' else 'jpg']
        meta[key]['files'].append(info)
        jobs.append((key,info))
def fetch(job):
    key,info=job
    dst=folder/info['url'].split('/')[-1]
    if dst.exists() and hashlib.md5(dst.read_bytes()).hexdigest()==info['md5']:return
    try:
        content=get(info['url']).content
        assert hashlib.md5(content).hexdigest()==info['md5']
        dst.write_bytes(content)
        print(dst,flush=True)
    except Exception as e:print('Failed',dst,e)
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    list(pool.map(fetch,jobs))
(folder/'sources.json').write_text(json.dumps(meta,indent=2))
