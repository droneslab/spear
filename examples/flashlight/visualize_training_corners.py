"""Evidence overlays for exposure-dependent AprilTag corner errors."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np


def run(diagnostic,output):
    data=json.loads(diagnostic.read_text());output.mkdir(exist_ok=False)
    for s in data['sessions']:
        if s['split']!='train':raise ValueError('Training only')
        source=next(p['path'] for p in s['source_hashes'] if p['power']==100 and p['exposure_us']==3999)
        frame=cv2.cvtColor(cv2.imread(source,0),cv2.COLOR_GRAY2BGR)
        baseline={t['tag_id']:np.asarray(t['corners_px']) for t in s['reference_tags']}
        selected={t['tag_id']:np.asarray(t['corners_px']) for t in
            max(s['motion'],key=lambda m:m['max_corner_displacement_px'])['tags']}
        for tag,points in baseline.items():
            cv2.polylines(frame,[points.round().astype(np.int32)],True,(0,0,255),2)
            if tag in selected:cv2.polylines(frame,[selected[tag].round().astype(np.int32)],True,(0,255,0),2)
            x0,y0=np.maximum(np.floor(points.min(axis=0)-30),0).astype(int)
            x1,y1=np.minimum(np.ceil(points.max(axis=0)+30),[1920,1200]).astype(int)
            cv2.imwrite(str(output/f'{s["session"]}-tag{tag}.png'),
                cv2.resize(frame[y0:y1,x0:x1],None,fx=3,fy=3,interpolation=cv2.INTER_NEAREST))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--diagnostic',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.diagnostic,a.output)
