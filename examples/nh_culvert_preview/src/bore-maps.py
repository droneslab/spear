# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Pack the same 6.144 m × 3.77 m cylindrical PBR maps as the Cycles model.
Height field slopes are dimensionless, using the bump node's 0.52 strength."""
from pathlib import Path
Path("site/bore").mkdir(exist_ok=True)
import cv2,numpy as np
cv2.setNumThreads(3)
root=Path('work/natural/maps')
for key in ['zinc','liner']:
    albedo=cv2.imread(str(root/f'{key}_color.png'))
    relief=cv2.imread(str(root/f'{key}_bump.png'),0).astype('f')/255.
    rough=cv2.imread(str(root/f'{key}_rough.png'),0).astype('f')/255.
    a=.52*(.0038 if key=='zinc' else .004)
    gy,gx=np.gradient(relief*a,1.2*np.pi/relief.shape[0],6.144/relief.shape[1])
    # Concentrate quantization around zero. The signed slopes describe the normal
    # in the axial and circumferential tangent directions respectively.
    data=np.stack([rough,.5+gy*1.82,.5+gx*1.82],axis=2)
    cv2.imwrite('site/bore/'+key+'-surf.webp',np.uint8(np.clip(data,0,1)*255),[cv2.IMWRITE_WEBP_QUALITY,87])
    cv2.imwrite('site/bore/'+key+'-base.jpg',albedo,[cv2.IMWRITE_JPEG_QUALITY,94])
