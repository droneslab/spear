import cv2,numpy as np
rgba=cv2.imread('ground.png',-1)
h,w=rgba.shape[:2]
y,x=np.mgrid[:h,:w]
bad=(((x>510*w/750)&(y<110*h/750))|((x>525*w/750)&(y>355*h/750)&(y<452*h/750)))
rgba[bad,3]=0
# alpha feather at seams. Patch for placeholder sampling beyond observed coverage only.
keep=rgba[:,:,3]>0
edge=cv2.distanceTransform(np.uint8(keep),cv2.DIST_L2,3)
alpha=np.minimum(1,edge/18)
donor=rgba[520:940,1300:1720,:3]
weight=np.uint8(255*alpha)
base=donor[(y+35)%420,(x+31)%420]
out=np.uint8(np.clip(base*(1-alpha[:,:,None])+rgba[:,:,:3]*alpha[:,:,None],0,255))
cv2.imwrite('ground_field.jpg',out,[1,96])
cv2.imwrite('ground_mask.png',weight)
cv2.imwrite('ground_field_preview.jpg',cv2.resize(out,(720,720)))
