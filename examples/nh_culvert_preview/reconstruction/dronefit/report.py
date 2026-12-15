from fit import *
x=np.load('metric_solution.npy')
for cm,path in ctl.items():
 R,C=imcam(x,cm)
 wp=project(x,cm,model(x[7:])[1])
 delta=cKDTree(wp).query(path)[0]
 print(cm,'rim median, 90th in px',np.percentile(delta,[50,90]))
 if cm=='3_066':continue
 p0,p1=[np.array(i) for i in ([(790,747),(1180,534)] if cm=='1_216' else [(915,786),(1031,552)])]
 for pix in p0,p1:
  uv=(pix-[cu,cv])/f;ray=R.T@np.r_[uv/(1+k*uv.dot(uv)),1]
  print('apron lip projected at z=.08 m',C+ray*(.08-C[2])/ray[2])
print('triangulation angles')
pt=np.array([i.xyz for i in s.points3D.values()])
for im in ['1_216','1_170','3_069','3_004']:
 xyz=q if False else setup(x)[0]+x[6]*((pt-C0)@setup(x)[1].T)
 m=(abs(xyz[:,0])<3)&(abs(xyz[:,1])<2)
 a=pt[m]-C0;b=pt[m]-cams[im][1]
 angle=np.rad2deg(np.arccos((a*b).sum(1)/(np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1))))
 print(im,'baseline',np.linalg.norm((cams[im][1]-C0)*x[6]),np.median(angle))
