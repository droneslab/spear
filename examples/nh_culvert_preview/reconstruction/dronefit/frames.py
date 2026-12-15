from pathlib import Path
import numpy as np, re,cv2
root=Path('/mnt/share/nas/per/INSPECTOR/Canals-Media-WFR++/DJI_202505091310_002')
files=sorted(root.glob('*.MP4'))
def telemetry(file):
 result=[]
 for line in file.with_suffix('.SRT').read_text().splitlines():
  if 'latitude' not in line:continue
  result.append([float(re.search(x+r': ([-\d.]+)',line).group(1)) for x in ('latitude','longitude','rel_alt','gb_yaw','gb_pitch','gb_roll')])
 result=np.array(result);result[:,0]=(result[:,0]-43.210264)*111132;result[:,1]=(result[:,1]+78.534552)*81400
 return result
if __name__=='__main__':
 for i,file in enumerate(files):
  tr=telemetry(file)
  print(i,np.round(tr.min(0),1),np.round(tr.max(0),1)); print('\n'.join(f'{t/30:5.1f} '+str(np.round(tr[t],1)) for t in range(0,len(tr),300)))
