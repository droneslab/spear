from fit import *
from frames import *
meta=[telemetry(v) for v in files]
allaxis=[]
for n,(R,C) in cams.items():
 i,t=map(int,n.split('_'))
 if n=='3_034':continue
 roll=meta[i-1][round(t*29.97)]
 b=np.deg2rad(roll[4])
 up=R.T@np.array([0,-np.cos(b),np.sin(b)])
 allaxis.append(up)
up=np.mean(allaxis,0);up/=np.linalg.norm(up)
print(up,R0@up,'uncertainty',np.rad2deg(np.arccos(np.clip(np.array(allaxis)@up,-1,1))).round(2))
def objective(x):
 q,M=setup(x)
 return np.r_[fun(x),(M@up-[0,0,1])*10000]
a=least_squares(objective,np.load('solution.npy'),loss='soft_l1',f_scale=25,diff_step=.00005,max_nfev=200)
print(a.x,a.cost,objective(a.x).round(2))
print('solution',np.load('solution.npy'))
x0=a.x
np.save('metric_solution.npy',x0)
q,M=setup(x0)
records=[]
for i in s.points3D.values():
 xyz=q+x0[6]*(M@(i.xyz-C0))
 records.append([*xyz,*i.color,i.error,i.track.length()])
records=np.array(records)
print(len(records),np.percentile(records[:,:3],[10,50,90],0))
np.savez('metric_sparse',xyz=records[:,:3],rgb=records[:,3:6].astype(np.uint8),error=records[:,6],track_count=records[:,7])
with open('metric_sparse.ply','w') as fh:
 fh.write(f'ply\nformat ascii 1.0\nelement vertex {len(records)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n')
 np.savetxt(fh,records[:,:6],fmt='%.5f %.5f %.5f %u %u %u')
out={}
for im in cams:
 R,C=imcam(x0,im)
 print(im,np.round(C,3),np.round(R[2],3))
 out[im]=dict(center=C.tolist(),rotation_camera_to_world=(R.T@np.diag([1,-1,-1])).tolist(),CV_world_to_cam=R.tolist())
json.dump(dict(units='metres',coords='Blender (+X into bore, +Y to left, +Z up, origin near invert)',f=f,cu=cu,cv=cv,k1=k,width=1600,height=900,extrinsics=out),open('metric_cameras.json','w'),indent=2)
for im in ['1_170','1_216','3_066','3_004']:
 img=cv2.imread('images/'+im+'.jpg')
 for i,points3 in enumerate(model(x0[7:])):
  pts=np.round(project(x0,im,points3)).astype(int)
  for u,v in pts:
   cv2.circle(img,(u,v),2,((0,240,240),(230,200,20))[i],-1)
 cv2.imwrite(im+'_match.jpg',cv2.resize(img,(1024,576)))
