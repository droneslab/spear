# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Executed in UE Python. Each finished strip is an independent checkpoint."""
import ctypes
import json
import math
import os
from pathlib import Path
import time
import traceback

import unreal

root = Path(os.environ['SPEAR_SURVEY_DIR'])
config = json.loads((root/'request.json').read_text())
editor = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
level = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
package = config['map_path']
if editor.get_editor_world().get_path_name().split('.')[0] != package:
    raise RuntimeError('Unexpected editor map')
lib = ctypes.CDLL(str(root/'scan.so'))
lib.scan.argtypes = [ctypes.c_char_p,ctypes.c_double,ctypes.c_char_p] + [ctypes.c_int]*4 + [ctypes.c_double]*2
started = time.monotonic()


def write(name, data):
    temp = root/(name+'.tmp')
    temp.write_text(json.dumps(data))
    temp.replace(root/name)


def scan():
    world = editor.get_game_world()
    name = package.split('/')[-1]
    if not world or world.get_path_name().split('.')[0].replace('UEDPIE_0_', '') != package:
        raise RuntimeError('PIE did not load the requested map')
    bounds = []
    for actor in unreal.GameplayStatics.get_all_actors_of_class(world,unreal.Actor):
        if 'GameplayDebugger' in actor.get_class().get_name():
            continue
        origin,extent = actor.get_actor_bounds(True)
        if max(extent.x,extent.y)>0:
            bounds.append((origin,extent))
    if not bounds:
        raise RuntimeError('No colliding actors found')
    low = [ math.floor(min(getattr(p,k)-getattr(e,k) for p,e in bounds)/10)-10 for k in 'xyz' ]
    high = [ math.ceil(max(getattr(p,k)+getattr(e,k) for p,e in bounds)/10)+10 for k in 'xyz' ]
    info = dict(world=world.get_path_name(),actors=len(bounds),low=low,high=high)
    if (root/'bounds.json').exists() and json.loads((root/'bounds.json').read_text())!=info:
        raise RuntimeError('Collision bounds changed. Start a fresh build.')
    write('bounds.json',info)
    width = high[0]-low[0]+1
    height = high[1]-low[1]+1
    if width*height>config['max_columns']:
        raise RuntimeError(f'{width*height:,} columns exceed the configured limit. Inspect bounds.json before raising max_columns.')
    for row in range(0,height,32):
        end = min(row+32,height)
        path = root/f'strip-{row:07d}.bin'
        if not path.exists():
            tmp = path.with_suffix('.tmp')
            status = lib.scan(bytes(tmp),config['radius_cm'],name.encode(),low[0],high[0],low[1]+row,low[1]+end-1,low[2]*10,high[2]*10)
            if status or tmp.stat().st_size%13:
                raise RuntimeError('Native strip failed: '+str(status))
            tmp.replace(path)
        write('progress.json',dict(phase='scanning',completed=end*width,total=height*width))
    write('scan-complete.json',info)


def tick(dt):
    if time.monotonic()-started<8:
        return
    unreal.unregister_slate_post_tick_callback(handle)
    try:
        scan()
    except Exception:
        write('error.json',dict(error=traceback.format_exc()))
    finally:
        level.editor_request_end_play()
        unreal.EditorPythonScripting.set_keep_python_script_alive(False)


level.editor_play_simulate()
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
handle = unreal.register_slate_post_tick_callback(tick)
