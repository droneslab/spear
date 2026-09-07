"""Explicit, self-contained monotonic power mapping; legacy remains linear."""
import hashlib
import json
import math
from pathlib import Path
import numpy as np

CONTRACT='spear.beacon_power_response.v1'


def validate(curve):
    values=np.asarray(curve.get('output_fractions',[]),float)
    if (curve.get('contract')!=CONTRACT or values.shape!=(11,) or not np.isfinite(values).all()
        or values[0]!=0 or values[-1]!=1 or np.any(np.diff(values)<0)
        or curve.get('commands_percent')!=list(range(0,101,10)) or curve.get('center_cd')!=3400):
        raise ValueError('Invalid monotonic beacon power mapping')
    return curve


def load(path):
    data=Path(path).read_bytes();curve=validate(json.loads(data))
    return dict(curve=curve,source_sha256=hashlib.sha256(data).hexdigest())


def intensity(power,record=None):
    if not math.isfinite(power) or not 0<=power<=100:raise ValueError('Invalid power command')
    if record is None:return 34.*power
    curve=validate(record['curve'])
    digest=record.get('source_sha256','')
    if len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Power source hash missing')
    return float(curve['center_cd']*np.interp(power,curve['commands_percent'],curve['output_fractions']))


def from_training_fractions(fractions,source_hash):
    values=np.median(np.asarray(fractions,float),axis=0)
    # Pool adjacent violators, equal weights, fixes nonmonotonic sampling noise.
    blocks=[]
    for v in np.clip(values,0,1):
        blocks.append([float(v),1])
        while len(blocks)>1 and blocks[-2][0]>blocks[-1][0]:
            b=blocks.pop();a=blocks.pop();n=a[1]+b[1]
            blocks.append([(a[0]*a[1]+b[0]*b[1])/n,n])
    corrected=np.concatenate([np.full(n,v) for v,n in blocks]);corrected[0]=0;corrected[-1]=1
    return validate(dict(contract=CONTRACT,commands_percent=list(range(0,101,10)),
        output_fractions=corrected.tolist(),center_cd=3400,training_source_sha256=source_hash,
        status='candidate_not_hardware_certified',response_conditioned=True))
