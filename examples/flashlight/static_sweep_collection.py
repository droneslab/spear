"""Build a local scene chooser over existing interactive-sweep viewers.

This reads small manifests only. It neither audits nor modifies capture pixels.
Run again after adding scenes; per-scene exposure/light controls stay unchanged.
"""
import argparse
import html
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import quote


MARKER = '<!-- spear.static_sweep_collection.v1 -->'
CONTRACT = 'spear.interactive_static_sweep.v1'


def write_collection(directory):
    root = Path(directory).resolve()
    nas = Path('/mnt/share/nas')
    if root == nas or nas in root.parents:
        raise ValueError('NAS is read-only; choose a local collection')
    if not root.is_dir():
        raise ValueError('Collection directory does not exist')
    if (root/'manifest.json').exists():
        raise ValueError('Choose the collection parent, not an individual capture')
    target = root/'index.html'
    if target.is_symlink() or (target.exists() and MARKER not in target.read_text()):
        raise ValueError('Refusing to overwrite an unrelated index.html')
    options, unavailable = [], []
    for scene in sorted(root.iterdir()):
        if scene.is_symlink() or not scene.is_dir():
            continue
        manifest_path = scene/'manifest.json'
        if manifest_path.is_symlink() or not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text())
        except (ValueError, OSError):
            unavailable.append(f'{scene.name}: unreadable manifest')
            continue
        if not isinstance(manifest, dict) or manifest.get('contract') != CONTRACT:
            continue
        audit = manifest.get('audit')
        audit = audit if isinstance(audit, dict) else {}
        viewer = scene/'index.html'
        ready = (manifest.get('status') == 'complete' and audit.get('verdict') == 'pass'
                 and audit.get('raw_images') == 110 and viewer.is_file() and not viewer.is_symlink())
        if not ready:
            unavailable.append(f"{scene.name}: {manifest.get('status', 'unknown')}; viewer/audit not ready")
            continue
        url = quote(scene.name, safe='') + '/index.html'
        label = scene.name
        if manifest.get('validation_mode') == 'capture':
            label += ' — lighting NOT certified'
        options.append(f'<option value="{html.escape(url, quote=True)}">{html.escape(label)}</option>')
    details = ''.join(f'<li>{html.escape(item)}</li>' for item in unavailable)
    page = '''<!doctype html><meta charset="utf-8"><title>Static stereo scenes</title>
''' + MARKER + '''
<style>body{margin:0;background:#111;color:#eee;font:16px system-ui}header{padding:16px 24px}
select{max-width:100%;padding:8px}p,details{font-size:13px;color:#bbb}
iframe{width:100%;height:85vh;border:0}a{color:#9cf}</style>
<header><label>Captured scene <select id="scene">''' + ''.join(options) + '''</select></label>
 <a id="open" target="_blank" rel="noopener" hidden>Open scene separately</a>
<p>Listed scenes have a recorded passing 110-RAW integrity audit. This index does not re-audit files.
Practical captures do not certify lighting convergence, repeatability or dark recovery.
Synthetic ideal sensor; hardware radiometry is not certified. Each scene records its beam profile.
Exposure and light sliders below change the selected preview, not the RAW data.</p>
''' + (f'<details><summary>{len(unavailable)} unavailable captures</summary><ul>{details}</ul></details>' if unavailable else '') + '''
<p id="empty" hidden>No completed scene viewers yet. Rebuild this index after capture finishes.</p>
</header><iframe id="viewer" title="Selected stereo scene" hidden></iframe>
<script>
const choice=document.getElementById('scene'),viewer=document.getElementById('viewer'),link=document.getElementById('open');
function update(){const ready=choice.options.length>0;viewer.hidden=link.hidden=!ready;
document.getElementById('empty').hidden=ready;choice.disabled=!ready;
if(ready){viewer.src=choice.value;link.href=choice.value;}}
choice.addEventListener('change',update);update();
</script>
'''
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root,
                                         prefix='.scene-index-', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(page)
        os.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Local parent containing scene_* capture directories')
    args = parser.parse_args()
    print(write_collection(args.directory))
