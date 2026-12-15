# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import numpy as np
from PIL import Image, ImageDraw
unit=np.array([49.480793,7.17936659,0.]);unit/=np.linalg.norm(unit)
origin=np.array([42.6098747,-1.54273701,0])-50*unit
basis=np.stack([unit,[-unit[1],unit[0],0],[0,0,1]]).T
def get(name):
    a=np.load('work/'+name+'.npz')
    return (a['v']-origin)@basis,a['f'],np.rint(a['c'][:,:3]*255).astype('uint8')
def plot(name,views):
    im=Image.new('RGB',(1440,sum(h for _,_,_,_,_,h in views)),(12,22,32))
    d=ImageDraw.Draw(im)
    off=0
    for v,c,coords,x0,y1,h in views:
        scale=coords[2]
        x,y,z=v[:,coords[0]],v[:,coords[1]],v[:,3-sum(coords[:2])]
        xs=((x-x0)*scale).astype(int);ys=((y1-y)*scale).astype(int)
        mask=(xs>=0)&(xs<1440)&(ys>=0)&(ys<h)
        sub=np.zeros((h,1440,3),np.uint8)
        i=np.where(mask)[0];i=i[np.argsort(z[i])]
        for a in [1,0]:
            for b in [1,0]:sub[np.minimum(ys[i]+a,h-1),np.minimum(xs[i]+b,1439)]=c[i]
        im.paste(Image.fromarray(sub),(0,off))
        for x in range(x0,round(x0+1440/scale),10 if scale<=15 else 1):
            d.text(((x-x0)*scale,off+h-14),str(x))
        for y in range(y1,round(y1-h/scale),-5 if scale<=15 else -1):
            d.text((7,off+(y1-y)*scale),str(y))
        off+=h
    im.save('work/'+name+'.jpg',quality=94)
if __name__=='__main__':
    v,f,c=get('110-split')
    w,g,b=get('culvert-1')
    print('origin',origin,'axis',unit)
    for a in [v,w]:
        print(np.percentile(a,[0,1,5,25,50,75,95,99,100],0))
    print('plane',(np.load('work/Plane.npz')['v']-origin)@basis)
    x,y,z=v.T
    m=abs(y)<2
    for i in range(-4,108,2):
        s=z[m&(x>=i)&(x<i+2)]
        if len(s):print(i,len(s),np.round(np.percentile(s,[5,25,50,75,95]),2))
    plot('scan',[(v,c,[0,1,12],-5,40,940),(v,c,[0,2,12],-5,16,260),(v[m],c[m],[0,2,12],-5,16,250)])
    plot('entry',[(w,b,[0,1,140],-4,2,600),(w,b,[0,2,140],-4,2,450)])
