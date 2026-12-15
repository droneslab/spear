from pathlib import Path
import requests,concurrent.futures,hashlib,numpy as np,cv2,json
import shutil
dest=Path('site/forest')
dest.mkdir(exist_ok=True)
def get(name):
 spec=requests.get('https://api.polyhaven.com/files/'+name,timeout=28).json()
 p=Path('work/wood')
 (p/(name+'.json')).write_text(json.dumps(spec))
 m=spec['hdri']['4k']['hdr'] if name=='nature_reserve_forest' else spec['Diffuse']['1k']['jpg']
 a=requests.get(m['url'],timeout=40).content
 assert hashlib.md5(a).hexdigest()==m['md5']
 (p/Path(m['url']).name).write_bytes(a)
 if name=='nature_reserve_forest':
  t=cv2.imdecode(np.frombuffer(a,np.uint8),cv2.IMREAD_UNCHANGED)
  t=t/(np.median(t[824:1124])*4.4)
  cv2.imwrite('site/forest/trees.jpg',np.uint8(255*(t/(1+t))**.47),[1,90])
 else:(dest/('bark.jpg' if 'bark' in name else 'rock.jpg')).write_bytes(a)
shutil.copyfile('input/assets/forest_ground_05_diff_2k.jpg',dest/'soil.jpg')
with concurrent.futures.ThreadPoolExecutor(4) as e:
 list(e.map(get,['nature_reserve_forest','jolcham_oak_bark_01','rock_face_03']))
