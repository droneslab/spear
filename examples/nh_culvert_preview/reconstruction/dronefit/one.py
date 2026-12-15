import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import cKDTree
import cv2,json
rim=np.array([[289,402],[286,432],[295,467],[312,495],[346,542],[382,568],[422,587],[638,545],[666,517],[702,481],[717,449],[721,414],[714,370],[692,319],[667,279],[625,251],[505,218],[378,259],[326,329]])
wing=np.array([[166,712],[171,528],[193,405],[227,341],[271,295],[333,260],[432,239],[513,217],[580,224],[674,244],[784,271],[918,330],[1063,410],[1212,493],[1323,562],[1411,608]])
def points(p):
 x,y,z,yaw,pitch,f,hw,bh,le=p
 a=np.linspace(0,2*np.pi,512)
 v=np.stack([a*0,np.sin(a)*.60,.60+np.cos(a)*.60],1)
 u=np.linspace(0,1,256)
 r=.60;h=r+.60-(.50*u+.43*u**2)*bh
 w=np.stack([-u*le,((r*r-np.maximum(0,h-.60)**2).clip(0)**.5+hw*u),h],1)
 return v,np.r_[w,w*[1,-1,1]]
def pose(p):
 x,y,z,yaw,pitch,f=p[:6]
 c,s=np.cos(yaw),np.sin(yaw)
 t,u=np.cos(pitch),np.sin(pitch)
 rot=np.array([[s,-c,0],[u*c,u*s,-t],[c*t,s*t,u]])
 return rot,np.array([x,y,z]),np.array([[f,0,800],[0,f,450],[0,0,1.]])
def project(p,q):
 R,C,K=pose(p)
 xyz=(q-C)@R.T@K.T
 return xyz[:,:2]/xyz[:,2,None]
def fun(p):
 v,w=points(p)
 rp,wp=project(p,v),project(p,w)
 return np.r_[cKDTree(rp).query(rim)[0],cKDTree(wp).query(wing)[0],(wp[-1]-wing[-1]),(p[5]-1070)*.2,(np.rad2deg(p[4])+11.2)*5,(p[6]-.46)*150,(p[7]-1)*80,(p[8]-2.08)*120]
if __name__=='__main__':
 p0=[-3.1,-.65,1.05,-.06,-.2,1070,.46,1,2.08]
 a=least_squares(fun,p0,loss='soft_l1',f_scale=10,diff_step=1e-4,max_nfev=100)
 print(a.x,a.cost,fun(a.x))
 print(pose(a.x))
 print(project(a.x,points(a.x)[1])[[0,64,128,192,255,320,384,448,511]])
