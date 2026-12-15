from frames import *
import subprocess, imageio_ffmpeg
Path('images').mkdir(exist_ok=True);Path('high').mkdir(exist_ok=True)
for k,r in [(2,[66,69,54,47,34,16,4]),(0,[216,202,198,194,190,186,181,175,170,165,160,155]),(1,[7,56,120,155,178])]:
 for sec in r:
  name=f'{k+1}_{sec:03d}.jpg'
  subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-loglevel','error','-threads','3','-ss',str(sec),'-i',str(files[k]),'-frames:v','1','-q:v','2','high/'+name],check=True)
  img=cv2.imread('high/'+name)
  print(name,img.shape,flush=True)
  cv2.imwrite('images/'+name,cv2.resize(img,(1600,900),interpolation=cv2.INTER_AREA),[1,95])
  ims=[]
  for f in sorted(Path('images').glob('*.jpg')):
   i=cv2.resize(cv2.imread(str(f)),(320,180),interpolation=cv2.INTER_AREA)
   cv2.putText(i,f.stem,(10,23),0,.6,(0,0,255),2)
   ims.append(i)
  while len(ims)%4:ims.append(np.zeros_like(i))
  cv2.imwrite('sheet.jpg',np.vstack([np.hstack(ims[j:j+4]) for j in range(0,len(ims),4)]))
