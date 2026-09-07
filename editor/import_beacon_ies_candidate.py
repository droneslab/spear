"""Unreal Python commandlet: import one NEW candidate profile, never overwrite."""
import hashlib
import json
import os
import re
from pathlib import Path

import unreal

source=Path(os.environ['SPEAR_IES_SOURCE']).resolve()
evidence=Path(os.environ['SPEAR_IES_EVIDENCE']).resolve()
if evidence==Path('/mnt/share/nas') or Path('/mnt/share/nas') in evidence.parents:
    raise RuntimeError('NAS is read-only')
if evidence.exists() or not source.is_file():
    raise RuntimeError('Fresh evidence and existing IES source required')
asset_name=os.environ.get('SPEAR_IES_ASSET_NAME','BeaconMatchedCandidate_v1')
if not re.fullmatch(r'BeaconMatchedCandidate_v[1-9][0-9]*',asset_name):
    raise RuntimeError('Only versioned candidate asset names are allowed')
asset_path='/Game/SpearCalibration/'+asset_name
if unreal.EditorAssetLibrary.does_asset_exist(asset_path):
    raise RuntimeError('Refusing to overwrite existing calibration asset')
task=unreal.AssetImportTask()
task.set_editor_property('filename',str(source))
task.set_editor_property('destination_path','/Game/SpearCalibration')
task.set_editor_property('destination_name',asset_name)
task.set_editor_property('automated',True)
task.set_editor_property('replace_existing',False)
task.set_editor_property('save',True)
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
asset=unreal.EditorAssetLibrary.load_asset(asset_path)
if not isinstance(asset,unreal.TextureLightProfile):
    raise RuntimeError('Import did not produce TextureLightProfile')
report=dict(status='imported_candidate_not_runtime_validated',asset=asset.get_path_name(),
    source=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
    brightness=asset.get_editor_property('brightness'),
    texture_multiplier=asset.get_editor_property('texture_multiplier'))
evidence.parent.mkdir(parents=True,exist_ok=True)
evidence.write_text(json.dumps(report,indent=2)+'\n')
unreal.log('SPEAR_IES_IMPORT '+json.dumps(report))
