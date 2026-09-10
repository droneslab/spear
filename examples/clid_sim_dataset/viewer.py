#!/usr/bin/env python3
"""Small, dependency-light viewer for the synthetic CLID dataset.

The viewer intentionally reads Bayer arrays on demand.  It does not create a
preview tree or modify the dataset.  The accepted manifest shape is documented
by the :class:`Dataset` reader; it also accepts the equivalent per-scene
``scene_manifest.json`` files emitted by the collector.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
from collections import OrderedDict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import parse_qs, urlparse
import zlib

import numpy as np
try:
    import cv2
except ImportError:  # Keep metadata/index use available in minimal installs.
    cv2 = None


class DatasetError(ValueError):
    """Raised for malformed manifests or unsafe dataset paths."""


def _relative(root: Path, value: str | os.PathLike[str]) -> Path:
    """Resolve a manifest path while preventing traversal and symlink escapes."""
    raw = os.fspath(value)
    candidate = Path(raw)
    if candidate.is_absolute() or "\\" in raw:
        raise DatasetError(f"dataset path must be relative: {raw!r}")
    parts = candidate.parts
    if any(part in ("", ".", "..") for part in parts):
        raise DatasetError(f"unsafe dataset path: {raw!r}")
    path = (root / candidate)
    try:
        path.resolve(strict=False).relative_to(root.resolve())
    except ValueError as exc:
        raise DatasetError(f"dataset path escapes root: {raw!r}") from exc
    return path


def _first(mapping: Mapping[str, Any], *names: str, default=None):
    for name in names:
        if name in mapping:
            return mapping[name]
    return default


def _scene_key(collection_id: str, environment_id: str, scene_id: str) -> str:
    return f"{collection_id}/{environment_id}/{scene_id}" if collection_id else f"{environment_id}/{scene_id}"


class Dataset:
    """Read-only index and image loader for a simulation dataset."""

    def __init__(self, root: str | os.PathLike[str], cache_size: int = 32):
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise DatasetError(f"dataset root is not a directory: {self.root}")
        if cache_size < 1:
            raise ValueError("cache_size must be positive")
        self.cache_size = int(cache_size)
        self._arrays: OrderedDict[str, np.ndarray] = OrderedDict()
        self._images: OrderedDict[tuple[str, float, bool], bytes] = OrderedDict()
        self.manifest_path = self._find_manifest()
        self.manifest = self._read_json(self.manifest_path) if self.manifest_path else {}
        self.scenes = self._index_scenes()

    def _find_manifest(self) -> Path | None:
        for name in ("dataset_manifest.json", "manifest.json", "run_manifest.json"):
            path = self.root / name
            if path.is_file():
                return path
        return None

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DatasetError(f"cannot read manifest {path}: {exc}") from exc
        if not isinstance(value, dict):
            raise DatasetError(f"manifest is not an object: {path}")
        return value

    def _index_scenes(self) -> dict[str, dict[str, Any]]:
        records: list[dict[str, Any]] = []
        sources = []
        if self.manifest_path is not None:
            sources.append((self.manifest, Path(".")))
        # Dataset roots can also retain a legacy root manifest while containing
        # multiple immutable collection runs. Always index the explicit runs;
        # their directory names are the stable collection namespace.
        for manifest_path in sorted(self.root.glob("runs/*/run_manifest.json")):
            sources.append((self._read_json(manifest_path), manifest_path.parent.relative_to(self.root)))
        for manifest, prefix in sources:
            collection_id = str(manifest.get("collection_id") or (prefix.name if prefix != Path(".") else ""))
            envs = manifest.get("environments", [])
            if isinstance(envs, list):
                for env in envs:
                    if not isinstance(env, dict):
                        continue
                    env_id = str(_first(env, "environment_id", "id", "name", default="environment"))
                    env_root = str(_first(env, "path", "output_path", default="."))
                    scenes = env.get("scenes", [])
                    if isinstance(scenes, dict):
                        scenes = [dict(v, scene_id=k) if isinstance(v, dict) else {"scene_id": k, "path": v}
                                  for k, v in scenes.items()]
                    for scene in scenes if isinstance(scenes, list) else []:
                        if isinstance(scene, str):
                            scene = {"scene_id": scene, "path": scene}
                        if isinstance(scene, dict):
                            records.append(self._normal_scene(env_id, scene, env_root,
                                                              collection_id=collection_id, prefix=prefix))
            for scene in manifest.get("scenes", []) if isinstance(manifest.get("scenes", []), list) else []:
                if isinstance(scene, dict):
                    records.append(self._normal_scene(
                        str(_first(scene, "environment_id", "environment", default="environment")), scene, ".",
                        collection_id=collection_id, prefix=prefix))
        if not records:
            # A useful fallback for an interrupted/early collector run: discover
            # scene_manifest.json files, but never follow paths outside root.
            discovered = set(self.root.glob("**/scene_manifest.json"))
            discovered.update(self.root.glob("**/scene.json"))
            for path in sorted(discovered):
                if path.is_file():
                    local = self._read_json(path)
                    rel = path.parent.relative_to(self.root)
                    env_id = str(local.get("environment_id", rel.parts[0] if rel.parts else "environment"))
                    records.append(self._normal_scene(env_id, local, str(rel.parent if rel.parts else rel),
                                                      collection_id=self.root.name))
        indexed = {}
        for record in records:
            key = _scene_key(record["collection_id"], record["environment_id"], record["scene_id"])
            if key in indexed:
                raise DatasetError(f"duplicate scene: {key}")
            indexed[key] = record
        return indexed

    def _normal_scene(self, env_id: str, scene: Mapping[str, Any], env_root: str, *,
                      collection_id: str, prefix: Path = Path(".")) -> dict[str, Any]:
        scene_id = str(_first(scene, "scene_id", "id", "name", default="scene"))
        rel = str(_first(scene, "path", "output_path", default=scene_id))
        if env_root not in ("", "."):
            rel = f"{env_root.rstrip('/')}/{rel.lstrip('/')}"
        if prefix != Path("."):
            rel = f"{prefix.as_posix().rstrip('/')}/{rel.lstrip('/')}"
        scene_dir = _relative(self.root, rel)
        captures = scene.get("captures", scene.get("samples", []))
        if not isinstance(captures, list):
            captures = []
        normalized = []
        for capture in captures:
            if isinstance(capture, dict):
                normalized.append(self._normal_capture(scene_dir, capture))
        if not normalized:
            normalized = self._discover_captures(scene_dir)
        return {"collection_id": collection_id, "environment_id": env_id, "scene_id": scene_id, "path": rel,
                "metadata": dict(scene.get("metadata", {})) if isinstance(scene.get("metadata", {}), dict) else {},
                "captures": normalized, "audit": scene.get("audit", {})}

    def _normal_capture(self, scene_dir: Path, capture: Mapping[str, Any]) -> dict[str, Any]:
        def image_path(eye: str):
            value = _first(capture, f"{eye}_path", eye, f"{eye}_bayer_path")
            if value is None and isinstance(capture.get("images"), dict):
                value = capture["images"].get(eye)
            if value is None:
                return None
            raw = str(value)
            # Capture paths may be dataset-root relative (collector output) or
            # scene relative (standalone scene manifests).
            candidate = _relative(self.root, raw)
            if not candidate.is_file() and not Path(raw).is_absolute():
                candidate = _relative(self.root, str(scene_dir.relative_to(self.root) / raw))
            return candidate.relative_to(self.root).as_posix()
        return {"light_percent": float(_first(capture, "light_percent", "light", "beacon_percent", default=0)),
                "exposure_us": float(_first(capture, "exposure_us", "exposure", "exposure_time_us", default=0)),
                "left": image_path("left"), "right": image_path("right"),
                "metadata": dict(capture.get("metadata", {})) if isinstance(capture.get("metadata", {}), dict) else {}}

    def _discover_captures(self, scene_dir: Path) -> list[dict[str, Any]]:
        # Supports both the early collector layout (light_050/exposure_4000us)
        # and the canonical DatasetWriter layout (P0.50/<scene>_P0.50_E004000
        # _G12.00_R001_left.npy).  Discovery is read-only and never creates a
        # preview tree.
        pairs = {}
        canonical = re.compile(r"_P(?P<power>\d+\.\d+)_E(?P<exposure>\d+)(?:_[^_]*)*_(?P<eye>left|right)\.npy$")
        for candidate in sorted(scene_dir.glob("**/*.npy")):
            if candidate.is_symlink():
                continue
            match = canonical.search(candidate.name)
            if match:
                light = float(match.group("power")) * 100.0
                exposure = float(match.group("exposure"))
                eye = match.group("eye")
            else:
                eye_match = re.search(r"(?:^|_)" + r"(left|right)\.npy$", candidate.name)
                if not eye_match:
                    continue
                eye = eye_match.group(1)
                tokens = candidate.parts
                light = next((float(p.split("_")[-1].rstrip("%")) for p in tokens if p.startswith("light_")), 0)
                exposure = next((float(p.split("_")[-1].rstrip("us")) for p in tokens if p.startswith("exposure_")), 0)
            key = (light, exposure)
            pairs.setdefault(key, {})[eye] = str(candidate.relative_to(self.root))
        result = []
        for (light, exposure), images in sorted(pairs.items()):
            if "left" not in images or "right" not in images:
                continue
            result.append(self._normal_capture(scene_dir, {"light_percent": light, "exposure_us": exposure,
                                                             "left_path": images["left"],
                                                             "right_path": images["right"]}))
        return result

    def summary(self) -> dict[str, Any]:
        envs = sorted({s["environment_id"] for s in self.scenes.values()})
        collections = sorted({s["collection_id"] for s in self.scenes.values() if s["collection_id"]})
        return {"root": str(self.root), "manifest": str(self.manifest_path.relative_to(self.root)) if self.manifest_path else None,
                "collections": collections, "environments": envs, "scene_count": len(self.scenes),
                "scenes": [{"key": key, "collection_id": s["collection_id"],
                            "environment_id": s["environment_id"], "scene_id": s["scene_id"],
                            "capture_count": len(s["captures"]), "audit": s["audit"], "metadata": s["metadata"]}
                           for key, s in sorted(self.scenes.items())]}

    def review_manifest(self) -> dict[str, Any]:
        path = self.root / "qa_review" / "review_manifest.json"
        if not path.is_file():
            return {"state": "not_started", "scenes": []}
        return self._read_json(path)

    def get_scene(self, key: str) -> dict[str, Any]:
        if key not in self.scenes:
            raise DatasetError(f"unknown scene: {key}")
        return self.scenes[key]

    def capture(self, key: str, light: float | None = None, exposure: float | None = None) -> dict[str, Any]:
        scene = self.get_scene(key)
        captures = scene["captures"]
        if not captures:
            raise DatasetError(f"scene has no captures: {key}")
        return min(captures, key=lambda c: abs(c["light_percent"] - (light if light is not None else c["light_percent"])) +
                   abs(c["exposure_us"] - (exposure if exposure is not None else c["exposure_us"])) / max(abs(exposure or 1), 1))

    def load_array(self, relative: str) -> np.ndarray:
        path = _relative(self.root, relative)
        if not path.is_file():
            raise DatasetError(f"missing image: {relative}")
        key = str(path)
        if key in self._arrays:
            self._arrays.move_to_end(key)
            return self._arrays[key]
        try:
            array = np.load(path, allow_pickle=False)
        except (OSError, ValueError) as exc:
            raise DatasetError(f"cannot load Bayer array {relative}: {exc}") from exc
        if array.ndim != 2 or array.dtype != np.uint16:
            raise DatasetError(f"Bayer array must be 2-D uint16: {relative}")
        if array.shape[0] % 2 or array.shape[1] % 2:
            raise DatasetError(f"Bayer array dimensions must be even: {relative}")
        self._arrays[key] = array
        self._arrays.move_to_end(key)
        while len(self._arrays) > self.cache_size:
            self._arrays.popitem(last=False)
        return array

    def image_png(self, relative: str, gain: float = 1.0, saturation: bool = False) -> bytes:
        gain = float(gain)
        if not math.isfinite(gain) or gain <= 0 or gain > 100:
            raise DatasetError("display gain must be in (0, 100]")
        key = (relative, round(gain, 5), bool(saturation))
        if key in self._images:
            self._images.move_to_end(key)
            return self._images[key]
        mosaic = self.load_array(relative)
        # Match the hardware CLID viewer: uint16 RGGB -> RGB with OpenCV, then
        # apply display gain against the fixed 16-bit white level.  Never
        # normalize each image, since that would hide exposure/light changes.
        if cv2 is not None:
            rgb_dn = cv2.cvtColor(mosaic, cv2.COLOR_BAYER_RG2RGB)
        else:
            # Minimal-install fallback for indexing/tests; production viewers
            # use OpenCV.  Float planes avoid uint16 green-channel wraparound.
            red = mosaic[0::2, 0::2].astype(np.float32)
            green_a = mosaic[0::2, 1::2].astype(np.float32)
            green_b = mosaic[1::2, 0::2].astype(np.float32)
            blue = mosaic[1::2, 1::2].astype(np.float32)
            rgb_dn = np.empty((*mosaic.shape, 3), dtype=np.float32)
            rgb_dn[..., 0] = red.repeat(2, 0).repeat(2, 1)[:mosaic.shape[0], :mosaic.shape[1]]
            rgb_dn[..., 1] = 0.5 * (green_a.repeat(2, 0).repeat(2, 1)[:mosaic.shape[0], :mosaic.shape[1]] + green_b.repeat(2, 0).repeat(2, 1)[:mosaic.shape[0], :mosaic.shape[1]])
            rgb_dn[..., 2] = blue.repeat(2, 0).repeat(2, 1)[:mosaic.shape[0], :mosaic.shape[1]]
        clipped = mosaic >= 65535
        rgb = np.clip(rgb_dn.astype(np.float32) * gain / 65535.0, 0, 1)
        image = (rgb * 255.0 + 0.5).astype(np.uint8)
        if saturation:
            image[clipped.any(axis=0) if clipped.ndim == 3 else clipped] = (255, 32, 32)
        png = _png_rgb(image)
        self._images[key] = png
        self._images.move_to_end(key)
        while len(self._images) > self.cache_size * 2:
            self._images.popitem(last=False)
        return png


def _png_rgb(image: np.ndarray) -> bytes:
    h, w, channels = image.shape
    raw = b"".join(b"\x00" + row.tobytes() for row in image)
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (len(payload).to_bytes(4, "big") + kind + payload +
                zlib.crc32(kind + payload).to_bytes(4, "big"))
    if channels != 3:
        raise ValueError("PNG encoder currently supports RGB images only")
    # PNG color type 2 is truecolor RGB (3 channels); color type 3 would mean
    # indexed/palette data and would make viewers interpret these bytes wrong.
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes((8, 2, 0, 0, 0))) +
            chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


HTML = r'''<!doctype html><meta charset="utf-8"><title>CLID simulation dataset</title>
<style>body{font:14px sans-serif;margin:1rem;background:#202124;color:#eee}select,input{margin:.3rem}#images{display:flex;gap:1rem;flex-wrap:wrap}figure{margin:0}img{max-width:46vw;image-rendering:auto;background:#000}pre{white-space:pre-wrap;color:#bbb}.row{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem}</style>
<h1>CLID simulation dataset</h1><div class=row><label>Scene <select id=scene></select></label><label>Light <input id=light type=range min=0 max=100 step=10 value=0><output id=lightv>0%</output></label><label>Exposure <select id=exposure></select></label><label>Display gain <input id=gain type=number min=.01 max=100 step=.1 value=1></label><label><input id=sat type=checkbox> saturation</label></div><pre id=meta></pre><div id=images></div>
<script>const $=id=>document.getElementById(id);let data;async function init(){data=await (await fetch('/api/index')).json();data.scenes.forEach(s=>{let o=document.createElement('option');o.value=s.key;o.textContent=s.key;$('scene').append(o)});$('scene').onchange=update;$('light').oninput=update;$('gain').oninput=update;$('sat').onchange=update;$('exposure').onchange=update;update()}async function update(){let s=data.scenes.find(x=>x.key==$('scene').value);if(!s)return;const requestedExposure=$('exposure').value;let q=new URLSearchParams({scene:s.key,light:$('light').value,gain:$('gain').value,saturation:$('sat').checked});if(requestedExposure)q.set('exposure',requestedExposure);let m=await (await fetch('/api/scene?'+q)).json();$('lightv').textContent=m.capture.light_percent+'%';const exposures=m.exposures.map(String);const selected=requestedExposure&&exposures.includes(String(requestedExposure))?String(requestedExposure):(exposures[0]||'');$('exposure').innerHTML='';m.exposures.forEach(e=>{let o=document.createElement('option');o.value=e;o.textContent=e+' us';$('exposure').append(o)});$('exposure').value=selected;if(selected&&String(m.capture.exposure_us)!==selected){q.set('exposure',selected);m=await (await fetch('/api/scene?'+q)).json()}$('meta').textContent=JSON.stringify({audit:s.audit,metadata:s.metadata,capture:m.capture},null,2);$('images').innerHTML=['left','right'].map(e=>m.capture[e]?'<figure><figcaption>'+e+'</figcaption><img src="/api/image?'+new URLSearchParams({path:m.capture[e],gain:$('gain').value,saturation:$('sat').checked})+'"></figure>':'').join('')}init()</script>'''


def make_server(dataset: Dataset, bind: str = "127.0.0.1", port: int = 8778):
    class Handler(BaseHTTPRequestHandler):
        def _json(self, value, status=HTTPStatus.OK):
            payload = json.dumps(value, separators=(",", ":")).encode()
            self.send_response(status); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(payload))); self.end_headers(); self.wfile.write(payload)
        def do_GET(self):
            parsed = urlparse(self.path)
            try:
                if parsed.path == "/":
                    payload = HTML.encode(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(payload))); self.end_headers(); self.wfile.write(payload); return
                query = parse_qs(parsed.query)
                if parsed.path == "/api/index": self._json(dataset.summary()); return
                if parsed.path == "/api/review": self._json(dataset.review_manifest()); return
                if parsed.path == "/api/scene":
                    scene = query.get("scene", [""])[0]; s = dataset.get_scene(scene)
                    light = float(query.get("light", [0])[0])
                    exposure_value = query.get("exposure", [None])[0]
                    exposure = None if exposure_value in (None, "") else float(exposure_value)
                    c = dataset.capture(scene, light=light, exposure=exposure)
                    self._json({"capture": c, "exposures": sorted({x["exposure_us"] for x in s["captures"]})}); return
                if parsed.path == "/api/image":
                    payload = dataset.image_png(query.get("path", [""])[0], float(query.get("gain", [1])[0]), query.get("saturation", ["false"])[0].lower() == "true")
                    self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(payload))); self.end_headers(); self.wfile.write(payload); return
                self.send_error(404)
            except (DatasetError, ValueError, KeyError) as exc: self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        def log_message(self, *_): pass
    return ThreadingHTTPServer((bind, int(port)), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8778)
    parser.add_argument("--cache-size", type=int, default=32)
    args = parser.parse_args(argv)
    server = make_server(Dataset(args.dataset, args.cache_size), args.bind, args.port)
    print(f"CLID viewer: http://{args.bind}:{args.port}/", flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__": main()
