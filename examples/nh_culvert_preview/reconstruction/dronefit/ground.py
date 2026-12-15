from fit import *
from scipy.ndimage import gaussian_filter
from scipy.interpolate import LinearNDInterpolator,NearestNDInterpolator
S=np.load('metric_sparse.npz')
x,y,z=S['xyz'].T; sol=np.load('metric_solution.npy')
def inside(x,y):return (x<.12)&(abs(y)<np.clip(.7-.25*x,.52,1.31))
def floor(x,y):return np.where(x>=-1.9,1.165+x*.355-y*.04,.2+np.maximum(abs(y)-1.2,0)*.2)
mask=((x>-5)&(x<4)&(abs(y)<4)&(S['error']<1.5)&(S['track_count']>=4)&~inside(x,y)&(abs(z-floor(x,y))<.49))
print(sum(mask))
pts=S['xyz'][mask]
tree=cKDTree(pts[:,:2]); q=tree.query(pts[:,:2],k=9)[1]
mask2=abs(pts[:,2]-np.median(pts[q,2],1))<.11
pts=pts[mask2]
print(len(pts))
tree=cKDTree(pts[:,:2])
xv=np.linspace(-4,3,211);yv=np.linspace(-3.5,3.5,211)
X,Y=np.meshgrid(xv,yv);m=np.stack([X,Y],2)
d,indices=tree.query(m,k=13)
confidence=np.clip(1.4-d[:,:,0]*3.3,0,1)
w=np.exp(-d**2/.07)
heights=(w*pts[indices,2]).sum(2)/np.maximum(1e-9,w.sum(2))
Z=gaussian_filter(confidence*heights+(1-confidence)*floor(X,Y),1.5)
np.savez('ground_grid',x=X,y=Y,z=Z,confidence=confidence,exclude=inside(X,Y))
size=2048
U,V=np.meshgrid(np.linspace(-4.,3.,size),np.linspace(3.5,-3.5,size))
W=cv2.resize(Z[::-1],(size,size))
P=np.stack([U,V,W],2).reshape(-1,3)
import functools
@functools.lru_cache
def reproj(name):
 uv=(project(sol,name,P)*2.4).astype('f').reshape(size,size,2)
 im=cv2.imread('high/'+name+'.jpg')
 pix=cv2.remap(im,uv,None,cv2.INTER_LINEAR)
 valid=(uv[...,0]>16)&(uv[...,0]<3824)&(uv[...,1]>16)&(uv[...,1]<2144)
 if name=='1_170':valid&=~(((uv[...,0]>1110*2.4)&(uv[...,1]>443*2.4))|((uv[...,0]<420*2.4)&(uv[...,1]<210*2.4)))
 return pix,valid
canvas=np.zeros((size,size,4),np.uint8)
for name in ['1_202','1_216','1_186','1_181','1_170']:
 rgb,valid=reproj(name)
 canvas[valid,:3]=rgb[valid];canvas[valid,3]=255
canvas[inside(U,V),3]=0
cv2.imwrite('ground.png',canvas)
cv2.imwrite('ground-check.jpg',cv2.resize(cv2.multiply(canvas[:,:,:3],cv2.cvtColor(canvas[:,:,3],cv2.COLOR_GRAY2BGR),scale=1/255.),(750,750)))
