# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded scene-linear sampling at one frozen pose, never across route frames."""
import hashlib
import numpy as np
from integrated_stereo_capture import require_same_state
import sewer_stereo_raw as stereo


def capture_mean(session, pose, power, samples, *, original_only=False):
    if type(samples) is not int or not 1 <= samples <= 16:
        raise ValueError('Sequence sampling requires 1..16 samples')
    sums={}; records=[]; hashes=[]
    for i in range(samples):
        options = {'pixels':'original'} if original_only else {}
        _,record,original=session.capture(pose,power,**options)
        records.append(record)
        require_same_state(records)
        hashes.append({eye:hashlib.sha256(np.ascontiguousarray(original[eye],dtype='<f2')).hexdigest()
                       for eye in ('left','right')})
        for eye in ('left','right'):
            array=np.asarray(original[eye][...,:3],dtype=np.float32)
            if not np.isfinite(array).all():raise ValueError('Nonfinite sampling input')
            if i==0:sums[eye]=array.copy()
            else:sums[eye]+=array
    mean={eye:(sums[eye]/samples).astype('<f2') for eye in sums}
    linear={eye:stereo.warp_linear_rgb(mean[eye],session.warps[eye]).astype('<f2') for eye in mean}
    evidence=dict(contract='spear.sequence_fixed_pose_mean.v1',samples=samples,
        renderer_output='float16 mean of scene-linear RHI samples; not an untouched individual readback',
        averages_across_route_frames=False,constituent_array_sha256=hashes,
        output_channels='RGB; unused renderer alpha omitted',
        constituents_retained=False,records=records,
        limitation='Constituent hashes and state are recorded; individual pixels are not retained for independent mean recomputation')
    return linear,record,mean,evidence
