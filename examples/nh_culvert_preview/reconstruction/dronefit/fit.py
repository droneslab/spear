from one import *
from scipy.spatial.transform import Rotation
import pycolmap as p
s=p.Reconstruction('sfm/0')
images={im.name[:-4]:im for im in s.images.values()}
name='3_066'
cams={k:(i.cam_from_world().rotation.matrix(),i.projection_center()) for k,i in images.items()}
R0,C0=cams[name]
f,cu,cv,k=s.cameras[1].params
print(f,cu,cv,k)
ctl={'3_066':wing,'1_216':np.array([[760,607],[697,461],[650,356],[629,274],[632,186],[658,130],[704,91],[760,76],[870,98],[984,145],[1083,208],[1182,286],[1282,358],[1325,402]]),'1_170':np.array([[875,728],[823,683],[765,632],[705,566],[658,494],[629,420],[646,351],[686,316],[746,310],[830,322],[934,358],[1008,394],[1083,420]])}
def model(shape):
 hw,bh,le,shift,parab,top=shape
 a=np.arange(700)*np.pi*2/700
 v=np.stack([a*0,np.sin(a)*.60,.60+np.cos(a)*.60],1)
 u=np.linspace(0,1,500)**2
 r=.60;h=top-bh*(parab*u+(1-parab)*u*u)
 w=np.stack([-u*le+shift,((r*r-np.maximum(0,h-.60)**2).clip(0)**.5+hw*u),h],1)
 return v,np.r_[w,w*[1,-1,1]]
def setup(x):
 q=x[:3]
 a,b,c=x[3:6]
 rot=Rotation.from_rotvec([0.,0.,c]).as_matrix()@pose([*q,a,b,f])[0]
 M=rot.T@R0
 return q,M
def imcam(x,im):
 q,M=setup(x)
 return cams[im][0]@M.T,q+x[6]*(M@(cams[im][1]-C0))
def project(x,im,points):
 R,C=imcam(x,im)
 uv=(points-C)@R.T
 z=uv[:,2]
 uv=uv[:,:2]/z[:,None]
 return np.array([cu,cv])+uv*f*(1+k*np.sum(uv*uv,axis=1)[:,None])
def fun(x):
 v,w=model(x[7:])
 rr=[cKDTree(project(x,name,v)).query(rim)[0] *.45, (x[7:]-[.46,.93,2.08,.12,.65,1.2])*[300,130,40,15,10,600], [x[5]*200,(x[4]+.195)*150]]
 for im,targets in ctl.items():
  wp=project(x,im,w)
  rr.extend([cKDTree(wp).query(targets)[0],wp[-1]-targets[-1]])
 return np.concatenate(rr)
if __name__=='__main__':
 x0=np.array([-3.1,.95,.9,-.53,-.12,0,.60,.46,.93,2.08,.15,.62,1.2])
 for scale in [90,30,12]:
  res=least_squares(fun,x0,loss='soft_l1',f_scale=scale,max_nfev=100,diff_step=3.e-4)
  x0=res.x
  print(x0, res.cost, np.round(fun(x0),1))
 np.save('solution',x0)
 q,M=setup(x0)
 pt=np.array([i.xyz for i in s.points3D.values()])
 col=np.array([i.color for i in s.points3D.values()])
 xyz=q+x0[6]*((pt-C0)@M.T)
 np.savez('cloud',xyz=xyz,rgb=col)
 out={}
 for im in cams:
  R,C=imcam(x0,im)
  print(im,np.round(C,3),np.round(R[2],3))
  out[im]=dict(center=C.tolist(),rotation_camera_to_world=(R.T@[ [1,0,0],[0,-1,0],[0,0,-1]]).tolist())
 json.dump(dict(f=f,cu=cu,cv=cv,k1=k,extrinsics=out),open('cameras.json','w'),indent=2)
