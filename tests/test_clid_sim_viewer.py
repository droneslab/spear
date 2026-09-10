import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import numpy as np

from examples.clid_sim_dataset.viewer import Dataset, DatasetError, HTML, make_server


class ClidSimViewerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for scene, env in (("sewer_000", "sewer"), ("mall_000", "mall")):
            directory = self.root / env / scene / "light_050" / "exposure_4000us"
            directory.mkdir(parents=True)
            left = np.zeros((4, 6), dtype=np.uint16)
            left[0, 0] = 65535
            left[0::2, 1::2] = 1000
            left[1::2, 0::2] = 2000
            left[1::2, 1::2] = 3000
            np.save(directory / "left.npy", left)
            np.save(directory / "right.npy", left // 2)
        (self.root / "dataset_manifest.json").write_text(json.dumps({
            "schema_version": "spear.clid_sim_dataset.v1",
            "environments": [{"environment_id": "sewer", "path": "sewer", "scenes": [{"scene_id": "sewer_000", "path": "sewer_000", "captures": [{"light_percent": 50, "exposure_us": 4000, "left_path": "light_050/exposure_4000us/left.npy", "right_path": "light_050/exposure_4000us/right.npy"}]}]},
                              {"environment_id": "mall", "path": "mall", "scenes": [{"scene_id": "mall_000", "path": "mall_000", "captures": [{"light_percent": 50, "exposure_us": 4000, "left_path": "light_050/exposure_4000us/left.npy", "right_path": "light_050/exposure_4000us/right.npy"}]}]}]
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_indexes_scenes_and_resolves_scene_relative_paths(self):
        dataset = Dataset(self.root, cache_size=1)
        self.assertEqual(dataset.summary()["scene_count"], 2)
        capture = dataset.capture("sewer/sewer_000", light=50)
        self.assertEqual(capture["left"], "sewer/sewer_000/light_050/exposure_4000us/left.npy")
        self.assertEqual(dataset.load_array(capture["left"]).dtype, np.uint16)

    def test_png_has_saturation_overlay_and_cache_is_bounded(self):
        dataset = Dataset(self.root, cache_size=1)
        capture = dataset.capture("sewer/sewer_000")
        png = dataset.image_png(capture["left"], saturation=True)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertLessEqual(len(dataset._arrays), 1)
        self.assertLessEqual(len(dataset._images), 2)
        # IHDR: signature (8), length (4), type (4), then width/height/bit
        # depth/color type. RGB must use truecolor color type 2, not palette 3.
        self.assertEqual(png[24], 8)
        self.assertEqual(png[25], 2)
        try:
            from PIL import Image
            import io
            with Image.open(io.BytesIO(png)) as decoded:
                self.assertEqual(decoded.mode, "RGB")
                self.assertEqual(decoded.size, (6, 4))
        except ImportError:
            pass

    @staticmethod
    def _decode_rgb_png(payload):
        """Decode the viewer's deliberately simple, filter-zero RGB PNG."""
        width, height = struct.unpack(">II", payload[16:24])
        offset = 8
        compressed = bytearray()
        while offset < len(payload):
            size = struct.unpack(">I", payload[offset:offset + 4])[0]
            kind = payload[offset + 4:offset + 8]
            if kind == b"IDAT":
                compressed.extend(payload[offset + 8:offset + 8 + size])
            offset += 12 + size
        raw = zlib.decompress(bytes(compressed))
        stride = width * 3
        return [raw[row * (stride + 1) + 1:row * (stride + 1) + 1 + stride]
                for row in range(height)]

    def test_green_interpolation_does_not_wrap_uint16(self):
        dataset = Dataset(self.root)
        capture = dataset.capture("sewer/sewer_000")
        all_white = self.root / "all_white.npy"
        np.save(all_white, np.full((4, 6), 65535, dtype=np.uint16))
        decoded = self._decode_rgb_png(dataset.image_png("all_white.npy"))
        self.assertEqual(list(decoded[0][0:3]), [255, 255, 255])

        # The fixture's two green planes are 1000 and 2000, so their average
        # must be about 1500 (6/255), not a wrapped uint16 result.
        decoded = self._decode_rgb_png(dataset.image_png(capture["left"]))
        try:
            import cv2
            expected = cv2.cvtColor(dataset.load_array(capture["left"]), cv2.COLOR_BAYER_RG2RGB)
            expected = np.clip(expected.astype(np.float32) / 65535.0 * 255.0 + 0.5, 0, 255).astype(np.uint8)
            self.assertEqual(list(decoded[0][0:3]), list(expected[0, 0]))
        except ImportError:
            self.assertEqual(decoded[0][1], 6)

    def test_rejects_traversal_and_bad_array(self):
        dataset = Dataset(self.root)
        with self.assertRaises(DatasetError):
            dataset.image_png("../outside.npy")
        bad = self.root / "bad.npy"
        np.save(bad, np.zeros((3, 3), dtype=np.uint8))
        with self.assertRaises(DatasetError):
            dataset.load_array("bad.npy")

    def test_server_does_not_start_until_explicitly_served(self):
        dataset = Dataset(self.root)
        server = make_server(dataset, "127.0.0.1", 0)
        try:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            self.assertFalse(server.fileno() < 0)
        finally:
            server.server_close()

    def test_html_preserves_exposure_when_light_changes(self):
        # Regression guard for the browser state bug: save the current option
        # before rebuilding options, pass it to the API, and restore it after.
        self.assertIn("const requestedExposure=$('exposure').value", HTML)
        self.assertIn("if(requestedExposure)q.set('exposure',requestedExposure)", HTML)
        self.assertIn("$('exposure').value=selected", HTML)
        self.assertIn("$('exposure').onchange=update", HTML)

    def test_indexes_canonical_dataset_writer_scene_layout(self):
        root = self.root / "canonical"
        scene = root / "sewer" / "sewer-scene-000001"
        directory = scene / "P0.50"
        directory.mkdir(parents=True)
        image = np.zeros((4, 6), dtype=np.uint16)
        for eye in ("left", "right"):
            np.save(directory / f"sewer-scene-000001_P0.50_E004000_G12.00_R001_{eye}.npy", image)
        (scene / "scene.json").write_text(json.dumps({"environment_id": "sewer",
            "scene_id": "sewer-scene-000001", "state": "complete"}), encoding="utf-8")
        (root / "run_manifest.json").write_text(json.dumps({
            "schema_version": "1.0.0", "format": "spear.clid_sim_static.v1",
            "document_type": "clid_sim_static_dataset", "state": "in_progress",
            "schedule": {}, "provenance": {}, "calibration": {}, "environments": [],
            "scenes": [{"environment_id": "sewer", "scene_id": "sewer-scene-000001",
                        "path": "sewer/sewer-scene-000001", "state": "complete"}]}),
            encoding="utf-8")
        canonical = Dataset(root)
        capture = canonical.capture("sewer/sewer-scene-000001", light=50, exposure=4000)
        self.assertEqual(capture["left"], "sewer/sewer-scene-000001/P0.50/sewer-scene-000001_P0.50_E004000_G12.00_R001_left.npy")

    def test_dataset_root_namespaces_identical_scene_ids_by_collection(self):
        root = self.root / "multi-run"
        for collection in ("first", "second"):
            scene = root / "runs" / collection / "sewer" / "sewer-scene-000001" / "P0.50"
            scene.mkdir(parents=True)
            image = np.zeros((4, 6), dtype=np.uint16)
            for eye in ("left", "right"):
                np.save(scene / f"sewer-scene-000001_P0.50_E004000_{eye}.npy", image)
            (scene.parent / "scene.json").write_text(json.dumps({
                "environment_id": "sewer", "scene_id": "sewer-scene-000001", "state": "complete"}),
                encoding="utf-8")
            manifest = {"collection_id": collection, "environments": [], "scenes": [{
                "environment_id": "sewer", "scene_id": "sewer-scene-000001",
                "path": "sewer/sewer-scene-000001", "state": "complete"}]}
            (root / "runs" / collection / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        dataset = Dataset(root)
        self.assertEqual(dataset.summary()["scene_count"], 2)
        self.assertIn("first/sewer/sewer-scene-000001", dataset.scenes)
        self.assertIn("second/sewer/sewer-scene-000001", dataset.scenes)

    def test_legacy_root_manifest_does_not_hide_namespaced_runs(self):
        root = self.root / "legacy-plus-runs"
        root.mkdir()
        (root / "run_manifest.json").write_text(json.dumps({
            "dataset_id": "shared-id", "environments": [], "scenes": []}), encoding="utf-8")
        for collection in ("first", "second"):
            scene = root / "runs" / collection / "sewer" / "sewer-scene-000003"
            scene.mkdir(parents=True)
            (scene / "scene.json").write_text(json.dumps({
                "environment_id": "sewer", "scene_id": "sewer-scene-000003", "state": "complete"
            }), encoding="utf-8")
            manifest = {"dataset_id": "shared-id", "environments": [], "scenes": [{
                "environment_id": "sewer", "scene_id": "sewer-scene-000003",
                "path": "sewer/sewer-scene-000003", "state": "complete"}]}
            (root / "runs" / collection / "run_manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8")
        dataset = Dataset(root)
        self.assertEqual(set(dataset.scenes), {
            "first/sewer/sewer-scene-000003", "second/sewer/sewer-scene-000003"})

    def test_review_api_data_is_read_only_and_missing_is_explicit(self):
        dataset = Dataset(self.root)
        self.assertEqual(dataset.review_manifest()["state"], "not_started")
        review = self.root / "qa_review" / "review_manifest.json"
        review.parent.mkdir()
        review.write_text(json.dumps({"state": "review_required", "scenes": []}), encoding="utf-8")
        self.assertEqual(dataset.review_manifest()["state"], "review_required")


if __name__ == "__main__":
    unittest.main()
