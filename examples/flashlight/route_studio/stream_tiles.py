# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Prepare lossless, content-addressed transport copies of RGB-D tiles."""
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np


def prepare(folder):
    manifest=(folder/'cloud.json').read_bytes()
    survey=json.loads(manifest)
    if not survey['complete']:
        raise ValueError('Wait for the completed survey')
    for tile in survey['tiles']:
        for suffix,key in [('.low','low'),('','count')]:
            source=folder/(tile['name']+suffix+'.bin')
            points=np.fromfile(source,dtype=np.uint8).reshape(-1,10)
            if len(points)!=tile[key]:
                raise ValueError('Point count mismatch for '+str(source))
            # Group like bytes before compression. Keep the original padding,
            # coordinates and colors so the GPU buffer is byte-identical.
            packed=gzip.compress(points.T.tobytes(),compresslevel=3,mtime=0)
            name=source.name+'.'+hashlib.sha256(packed).hexdigest()[:24]+'.gz'
            target=folder/name
            temp=target.with_suffix('.tmp')
            temp.write_bytes(packed)
            temp.replace(target)
            tile[key+'_file']=name
            if key=='count':
                xyz=points[:,:6].view('<i2')
                origin=np.asarray(survey.get('origin_m',[0,0,0]))
                tile['bounds']=[ (corner/100+origin).tolist() for corner in (xyz.min(0),xyz.max(0)) ]
    survey['transport']='byte-planes-v1'
    file=folder/'stream.json'
    print('Writing',file,flush=True)
    temp=file.with_suffix('.tmp')
    temp.write_text(json.dumps(survey,separators=(',',':')))
    temp.replace(file)


if __name__=='__main__':
    import sys
    for directory in sys.argv[1:]:
        prepare(Path(directory))
