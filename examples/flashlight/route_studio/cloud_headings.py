# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Choose an open view for each navigator jump from the six saved depth images."""
import json
from pathlib import Path
import sys
import time

import numpy as np


def main(root):
    plan = json.loads((root/'plan.json').read_text())
    headings = []
    started = time.monotonic()
    for index in range(len(plan['stations'])):
        last = (index+1)*plan['headings']
        while not (root/'views'/f'{last-1:05d}.npz').exists():
            if time.monotonic()-started > 5400:
                raise TimeoutError('Missing input views')
            time.sleep(6)
        candidates = []
        for i in range(last-plan['headings'],last):
            with np.load(root/'views'/f'{i:05d}.npz',allow_pickle=False) as data:
                # Focus on the central field, with empty space behind 8 m
                # contributing no additional score.
                z = data['z'][30:120,50:190]
                score = np.minimum(z,8000).mean()
                candidates.append((score,json.loads(str(data['pose']))['rotation']['yaw']))
        headings.append(round(max(candidates)[1]%360,2))
        if len(headings)%20==0 or len(headings)==len(plan['stations']):
            path = root/'public/headings.json'
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(headings))
            temp.replace(path)


if __name__=='__main__':
    main(Path(sys.argv[1]))
