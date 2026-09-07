"""Export a centered radial wall-fit candidate for real-engine A/B validation.

This is a simulation input, not an accredited photometric measurement. It does
not install an asset or modify the existing beam. The fitted image-space center
is intentionally NOT treated as a measured hardware mounting rotation.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def radial_distribution(width_degrees, shape, angles):
    if not np.isfinite([width_degrees,shape]).all() or width_degrees<=0 or shape<=0:
        raise ValueError('Finite positive width and shape required')
    angles=np.asarray(angles,float)
    if not np.isfinite(angles).all() or np.any(angles<0) or np.any(angles>180):
        raise ValueError('Polar angles must be in [0,180]')
    # Zero backward output. At 90 degrees the measured candidate is already
    # negligible; taper the unobserved tail smoothly from 80 to 90 degrees.
    tail=np.clip((90-angles)/10,0,1)
    tail=tail*tail*(3-2*tail)
    return np.exp(-np.minimum((angles/width_degrees)**(2*shape),80))*tail


def ies_text(width,shape,ue_half_texel_compensation=False):
    angles=np.arange(181,dtype=float)
    # UE5.5.4 samples its 256-wide IES texture at theta/180 without a half
    # texel addition; its importer evaluates texel k at k*180/256. Pre-offset
    # by half a texel to undo the resulting angular broadening at runtime.
    offset=180/512 if ue_half_texel_compensation else 0.
    profile=radial_distribution(width,shape,np.minimum(angles+offset,180))
    candela=3400*profile/profile[0]
    theta=np.radians(angles)
    lumens=float(2*np.pi*np.trapz(candela*np.sin(theta),theta))
    lines=['IESNA:LM-63-2002','[TEST] SPEAR empirical wall-fit candidate',
        '[MANUFAC] Synthetic profile; not certified hardware photometry',
        '[LUMCAT] 3400 cd on-axis reference; centered radial symmetry assumed',
        'TILT=NONE',f'1 {lumens:.8f} 1 181 1 1 2 0 0 0','1 1 0',
        ' '.join(f'{a:.1f}' for a in angles),'0',
        ' '.join(f'{v:.8f}' for v in candela)]
    return '\n'.join(lines)+'\n'


def export(fit_file, output,ue_half_texel_compensation=False):
    output=Path(output).resolve()
    if output==Path('/mnt/share/nas') or Path('/mnt/share/nas') in output.parents:
        raise ValueError('NAS is read-only')
    if output.exists():
        raise ValueError('Fresh output required')
    source=Path(fit_file).read_bytes(); fit=json.loads(source)
    if fit.get('beam_symmetry')!='radial assumption':
        raise ValueError('Requires explicitly radial fitted model')
    cx,cy,wx,wy,shape=fit['conditional_beam']['parameters']
    if not np.isclose(wx,wy):
        raise ValueError('Candidate is not radial')
    output.mkdir(parents=True)
    text=ies_text(wx,shape,ue_half_texel_compensation)
    (output/'beacon_wall_candidate.ies').write_text(text)
    manifest=dict(contract='spear.beacon_ies_candidate.v1',status='requires_real_RHI_validation',
        fit_sha256=hashlib.sha256(source).hexdigest(),ies_sha256=hashlib.sha256(text.encode()).hexdigest(),
        center_intensity_cd=3400.,width_degrees=wx,shape=shape,
        ue55_half_texel_precompensation_degrees=180/512 if ue_half_texel_compensation else 0.,
        full_width_half_max_degrees=float(2*wx*np.log(2)**(1/(2*shape))),
        ignored_image_center_degrees=[cx,cy],
        limitations=['Radial symmetry assumption; arbitrary vertical spread removed',
            'Image center not a calibrated mount transform; candidate centered on optical axis',
            'Back hemisphere zero; smooth 80..90 degree tail is unmeasured extrapolation',
            'Must verify UE imported texture normalization and angular response before production',
            'No sensor-response curve applied to scene-linear RAW'])
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2,allow_nan=False)+'\n')
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fit',required=True,type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    parser.add_argument('--ue-half-texel-compensation',action='store_true')
    args=parser.parse_args()
    print(json.dumps(export(args.fit,args.output_dir,args.ue_half_texel_compensation),indent=2))
