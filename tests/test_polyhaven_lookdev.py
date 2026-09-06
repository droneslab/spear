import importlib.machinery
import importlib.util
import os
import tempfile
import unittest


ROOT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
HELPER_PATH = os.path.join(ROOT_DIR, "editor", "lookdev", "polyhaven_lookdev.py")
MANIFEST_PATH = os.path.join(ROOT_DIR, "editor", "lookdev", "infinigen_189cc130_polyhaven_v1.json")


def load_helper_module():
    loader = importlib.machinery.SourceFileLoader("polyhaven_lookdev", HELPER_PATH)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class PolyHavenLookdevTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lookdev = load_helper_module()

    def test_nas_output_and_symlink_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'NAS is read-only'):
            self.lookdev.local_write_path('/mnt/share/nas/eph/report.json')
        with tempfile.TemporaryDirectory() as directory:
            alias = os.path.join(directory,'alias')
            os.symlink('/mnt/share/nas/eph',alias)
            with self.assertRaisesRegex(ValueError,'NAS is read-only'):
                self.lookdev.local_write_path(os.path.join(alias,'report.json'))
            self.assertEqual(str(self.lookdev.local_write_path(directory)),directory)

    def test_manifest_is_valid_and_scoped_to_polyhaven_variant(self):
        manifest = self.lookdev.load_json(MANIFEST_PATH)

        self.assertEqual(self.lookdev.validate_manifest(manifest), [])
        self.assertEqual(manifest["raw_cache_root"], "/mnt/share/local/eph/materials/polyhaven")
        self.assertEqual(manifest["import_root"], "/Game/SPEAR/MaterialLibrary/PolyHaven")
        self.assertEqual(
            manifest["source_map_path"],
            "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic",
        )
        self.assertEqual(
            manifest["target_map_path"],
            "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1",
        )
        categories = {material["category"] for material in manifest["materials"]}
        self.assertEqual(categories, set(self.lookdev.REQUIRED_CATEGORIES))

    def test_map_guardrails_reject_overwriting_realistic_map(self):
        guardrails = self.lookdev.validate_map_guardrails(
            "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic",
            "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic",
        )

        self.assertIn("source and target map paths must differ", guardrails["errors"])
        self.assertIn("target map may not be the protected realistic variant", guardrails["errors"])

    def test_select_texture_files_prefers_requested_resolution_format_and_directx_normal(self):
        files_response = {
            "Diffuse": {
                "1k": {
                    "jpg": {
                        "url": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/example/example_diff_1k.jpg",
                        "size": 11,
                        "md5": "base",
                    }
                }
            },
            "nor_gl": {
                "1k": {
                    "jpg": {
                        "url": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/example/example_nor_gl_1k.jpg"
                    }
                }
            },
            "nor_dx": {
                "1k": {
                    "jpg": {
                        "url": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/example/example_nor_dx_1k.jpg"
                    }
                }
            },
            "Rough": {
                "1k": {
                    "png": {
                        "url": "https://dl.polyhaven.org/file/ph-assets/Textures/png/1k/example/example_rough_1k.png"
                    }
                }
            },
        }

        selection = self.lookdev.select_texture_files(
            asset_id="example",
            files_response=files_response,
            raw_cache_root="/mnt/share/local/eph/materials/polyhaven",
            resolution="1k",
            file_format="jpg",
        )

        self.assertEqual(selection["selected"]["basecolor"]["polyhaven_key"], "Diffuse")
        self.assertEqual(selection["selected"]["normal"]["polyhaven_key"], "nor_dx")
        self.assertEqual(selection["selected"]["roughness"]["format"], "png")
        self.assertEqual(
            selection["selected"]["roughness"]["local_path"],
            "/mnt/share/local/eph/materials/polyhaven/example/example_rough_1k.png",
        )
        self.assertIn("metallic", selection["skipped"])
        self.assertIn("ao", selection["skipped"])

    def test_quarantined_cache_entry_with_wrong_md5_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = os.path.join(temporary, "texture.jpg")
            with open(path, "wb") as stream:
                stream.write(b"corrupt-cache-entry")
            with self.assertRaisesRegex(RuntimeError, "refusing quarantined cache entry"):
                self.lookdev.verify_cached_texture(path, "0" * 32)

    def test_manifest_rejects_unsafe_asset_ids_and_missing_assignment_rules(self):
        manifest = self.lookdev.load_json(MANIFEST_PATH)
        del manifest["assignment_rules"]
        manifest["materials"][0]["asset_id"] = "../../escape"
        errors = self.lookdev.validate_manifest(manifest)
        self.assertTrue(any("unsafe Poly Haven asset_id" in error for error in errors))
        self.assertTrue(any("assignment_rules" in error for error in errors))

    def test_percent_decoded_absolute_and_parent_filenames_are_rejected(self):
        for url in (
                "https://dl.polyhaven.org/%2Ftmp%2Fescape.jpg",
                "https://dl.polyhaven.org/%2E%2E%2Fescape.jpg"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "unsafe decoded filename"):
                self.lookdev.filename_from_url(url)

    def test_raw_texture_path_is_contained_beneath_cache_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = self.lookdev.raw_texture_path(temporary, "safe_asset", "texture.jpg")
            self.assertEqual(os.path.commonpath([temporary, path]), os.path.realpath(temporary))
            for asset_id in ("../escape", "/tmp/escape"):
                with self.subTest(asset_id=asset_id), self.assertRaises(ValueError):
                    self.lookdev.raw_texture_path(temporary, asset_id, "texture.jpg")

    def test_category_mapping_uses_actor_and_existing_material_names(self):
        manifest = self.lookdev.load_json(MANIFEST_PATH)
        rules = manifest["assignment_rules"]

        cases = [
            ("Infinigen_DeskLampFactory_8507126__spawn_asset_7901138_", None, "lamp_shade"),
            ("Infinigen_MonitorFactory_1148210__spawn_asset_4488226_", None, "dark_electronics_metal_glass"),
            ("Imported_StaticMeshActor_012", "M_Window_Glass", "dark_electronics_metal_glass"),
            ("Room_Ceiling_0", None, "ceilings"),
            ("Room_Floor_0", None, "floors"),
            ("Oak_Shelf_Actor", None, "wood_furniture"),
            ("PillowFactory_Actor", None, "fabric"),
            ("North_Wall_0", None, "walls"),
        ]
        for actor_label, material_name, expected in cases:
            with self.subTest(actor_label=actor_label, material_name=material_name):
                self.assertEqual(
                    self.lookdev.category_for_material_slot(actor_label, material_name, rules),
                    expected,
                )

    def test_lamp_shade_mapping_does_not_match_shader_prefix(self):
        manifest = self.lookdev.load_json(MANIFEST_PATH)
        rules = manifest["assignment_rules"]

        non_lamp_cases = [
            ("Infinigen_BookColumnFactory_6179786__spawn_asset_8414146_", "shader_plaster_016_deepcopy"),
            ("Infinigen_BookStackFactory_1105440__spawn_asset_7479020_", "shader_text_146_deepcopy"),
            ("Infinigen_LargePlantContainerFactory_4128982__spawn_asset_8920034_", "shader_colored_glass_001_deepcopy"),
            ("Infinigen_LargePlantContainerFactory_4128982__spawn_asset_8920034_", "shader_soil_deepcopy"),
            ("Infinigen_PlantContainerFactory_7067772__spawn_asset_7007232_", "shader_cactus_003_deepcopy"),
            ("Infinigen_PlantContainerFactory_5319861__spawn_asset_207197_", "shader_mushroom_003_deepcopy"),
        ]
        for actor_label, material_name in non_lamp_cases:
            with self.subTest(actor_label=actor_label, material_name=material_name):
                self.assertNotEqual(
                    self.lookdev.category_for_material_slot(actor_label, material_name, rules),
                    "lamp_shade",
                )

    def test_window_glass_shader_maps_to_dark_glass_not_lamp_shade(self):
        manifest = self.lookdev.load_json(MANIFEST_PATH)
        rules = manifest["assignment_rules"]

        self.assertEqual(
            self.lookdev.category_for_material_slot(
                "Infinigen_WindowFactory_25311__spawn_asset_4_",
                "shader_window_glass_006_deepcopy",
                rules,
            ),
            "dark_electronics_metal_glass",
        )

    def test_actual_lamp_shade_names_still_map_to_lamp_shade(self):
        manifest = self.lookdev.load_json(MANIFEST_PATH)
        rules = manifest["assignment_rules"]

        cases = [
            ("Infinigen_DeskLampFactory_8507126__spawn_asset_7901138_", None),
            ("Imported_StaticMeshActor_013", "M_189cc130_Realistic_Lampshade_Warm"),
            ("Imported_StaticMeshActor_014", "M_Lamp_Shade_Warm"),
        ]
        for actor_label, material_name in cases:
            with self.subTest(actor_label=actor_label, material_name=material_name):
                self.assertEqual(
                    self.lookdev.category_for_material_slot(actor_label, material_name, rules),
                    "lamp_shade",
                )


if __name__ == "__main__":
    unittest.main()
