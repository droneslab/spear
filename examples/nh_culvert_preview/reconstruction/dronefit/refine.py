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
 return np.r_[fun(x),(M@up-[0,0,1])*440]
a=least_squares(objective,np.load('solution.npy'),loss='soft_l1',f_scale=25,diff_step=.00005,max_nfev=200)
print(a.x,a.cost,objective(a.x).round(2))
print('solution',np.load('solution.npy'))
