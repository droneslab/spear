import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest


ROOT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
LAUNCHER = os.path.join(ROOT_DIR, "tools", "spear-run")
LEDGER = os.path.join(ROOT_DIR, "docs", "environment_ledger.json")
ACTIVE_PACKAGE_VERSION = "full_ledger_local_fab_public_parking_industrial_studio_linux_2026-07-18"
ACTIVE_PACKAGE_RUN_ID = "fab_public_parking_industrial_studio_cook_20260718T015741Z"
ACTIVE_PACKAGE_SHA256 = "19bfd7e93c83032890888ec7fbfa9cd51a72cb1114feee78bf4f12f885c2e89b"


def load_launcher_module():
    loader = importlib.machinery.SourceFileLoader("spear_run", LAUNCHER)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run_launcher(*args):
    with tempfile.TemporaryDirectory() as cwd:
        return subprocess.run(
            [sys.executable, LAUNCHER, *args],
            cwd=cwd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )


class SpearLauncherTests(unittest.TestCase):
    def test_environment_ledger_json_is_valid(self):
        with open(LEDGER, "r", encoding="utf-8") as f:
            ledger = json.load(f)

        required_fields = {
            "alias",
            "display_name",
            "unreal_map_path",
            "local_umap_path",
            "category",
            "status",
            "source",
            "created_or_imported_date",
            "last_cooked_date",
            "package_version",
            "cook_artifacts",
            "validation",
            "recommended_settings",
            "notes",
        }
        self.assertEqual(ledger["schema_version"], "1.0.0")
        self.assertEqual(ledger["default_package_version"], ACTIVE_PACKAGE_VERSION)
        self.assertEqual(
            ledger["active_package"],
            {
                "package_version": ACTIVE_PACKAGE_VERSION,
                "run_id": ACTIVE_PACKAGE_RUN_ID,
                "finished_at": "2026-07-18T02:11:30Z",
                "uat_exit_status": 0,
                "verify_exit_status": 0,
                "ledger_target_count": 10,
                "coverage_summary": (
                    "Full runnable ledger Linux package cooked on 2026-07-18 with "
                    "all 10 scoped map entries present, including local licensed Fab "
                    "public_parking and industrial_studio maps. Archive and staged "
                    "paks match; generated paks, staged builds, and inventories "
                    "remain local-only licensed evidence."
                ),
                "archive_pak": (
                    "cpp/unreal_projects/SpearSim/Standalone-Development/Linux/"
                    "SpearSim/Content/Paks/SpearSim-Linux.pak"
                ),
                "staged_pak": (
                    "cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/"
                    "SpearSim/Content/Paks/SpearSim-Linux.pak"
                ),
                "sha256": ACTIVE_PACKAGE_SHA256,
                "size_bytes": 4740691081,
                "entry_count": 17471,
                "verification_artifact": (
                    ".control-tower/runs/fab_public_parking_industrial_studio_cook_20260718T015741Z/"
                    "verification_summary.json"
                ),
                "coverage_artifact": (
                    ".control-tower/runs/fab_public_parking_industrial_studio_cook_20260718T015741Z/"
                    "coverage_table.md"
                ),
                "validation_caveat": (
                    "Launcher-style live readiness passed for public_parking and "
                    "industrial_studio only. Visual quality, navigation, collision, "
                    "and image-capture validation remain pending; public_parking "
                    "simple collision remains a caveat."
                ),
                "target_aliases": [
                    "apartment_0000",
                    "infinigen_indoors_0000",
                    "cafeteria_500sqft_v2",
                    "cafeteria_500sqft_v2_flashlight_validation_dark",
                    "infinigen_1dcacf23",
                    "infinigen_189cc130",
                    "shopping_mall_scene",
                    "public_parking",
                    "industrial_studio",
                    "infinigen_189cc130_realistic",
                ],
            },
        )
        aliases = [env["alias"] for env in ledger["environments"]]
        self.assertEqual(len(aliases), len(set(aliases)))
        self.assertEqual(
            set(aliases),
            {
                "apartment_0000",
                "infinigen_indoors_0000",
                "cafeteria_500sqft_v2",
                "cafeteria_500sqft_v2_flashlight_validation_dark",
                "infinigen_1dcacf23",
                "infinigen_189cc130",
                "shopping_mall_scene",
                "public_parking",
                "industrial_studio",
                "infinigen_189cc130_realistic",
            },
        )
        packaged_envs = [
            env
            for env in ledger["environments"]
            if env["package_version"] == ledger["active_package"]["package_version"]
        ]
        self.assertEqual(len(packaged_envs), ledger["active_package"]["ledger_target_count"])
        for env in packaged_envs:
            package_artifact = env.get("package_artifact")
            if package_artifact is None:
                continue
            for package_field in ("package_version", "sha256", "size_bytes", "entry_count"):
                self.assertEqual(
                    package_artifact[package_field],
                    ledger["active_package"][package_field],
                    f"{env['alias']} package_artifact {package_field} is stale",
                )
        for alias in [
            "apartment_0000",
            "cafeteria_500sqft_v2",
            "cafeteria_500sqft_v2_flashlight_validation_dark",
            "infinigen_indoors_0000",
            "infinigen_1dcacf23",
            "infinigen_189cc130",
            "shopping_mall_scene",
            "public_parking",
            "industrial_studio",
            "infinigen_189cc130_realistic",
        ]:
            self.assertIn(alias, aliases)
        for alias in [
            "japanese_office",
            "college_cafeteria",
            "japanese_office_dark",
            "abandoned_room",
            "advanced_lighting",
            "debug_0000",
            "debug_0001",
            "minimal_default",
            "one_bed_apartment",
            "college_classroom",
            "cafeteria_500sqft",
            "restaurant_kitchen_1000sqft",
            "infinigen_indoors_kitchen",
            "starter_map",
            "third_person",
            "vehicle",
            "vehicle_offroad",
            "grand_auditorium_classroom_source",
            "indoors_smoke_source",
        ]:
            self.assertNotIn(alias, aliases)
        for env in ledger["environments"]:
            self.assertTrue(required_fields.issubset(env))
            if env["unreal_map_path"] is None:
                self.assertIsNone(env["local_umap_path"])
                self.assertIsNone(env["package_version"])
            else:
                self.assertIsNotNone(env["local_umap_path"])
                self.assertIsNotNone(env["package_version"])
                if env["package_version"] == ACTIVE_PACKAGE_VERSION:
                    self.assertEqual(env["last_cooked_date"], "2026-07-18")
                    self.assertIn(
                        ledger["active_package"]["verification_artifact"],
                        env["cook_artifacts"],
                    )

    def test_env_list_json(self):
        result = run_launcher("env", "list", "--json", "--all")

        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        aliases = {env["alias"] for env in data["environments"]}
        self.assertEqual(
            aliases,
            {
                "apartment_0000",
                "infinigen_indoors_0000",
                "cafeteria_500sqft_v2",
                "cafeteria_500sqft_v2_flashlight_validation_dark",
                "infinigen_1dcacf23",
                "infinigen_189cc130",
                "shopping_mall_scene",
                "public_parking",
                "industrial_studio",
                "infinigen_189cc130_realistic",
            },
        )

    def test_env_list_includes_shopping_mall_scene(self):
        result = run_launcher("env", "list")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "shopping_mall_scene\tneeds-runtime-visual-validation\t"
            "/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL",
            result.stdout,
        )

    def test_env_list_includes_new_local_fab_aliases(self):
        result = run_launcher("env", "list")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "public_parking\tneeds-runtime-visual-validation\t"
            "/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model",
            result.stdout,
        )
        self.assertIn(
            "industrial_studio\tneeds-runtime-visual-validation\t"
            "/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/"
            "Modern_Industrial_Studio_Interior_3D_Model",
            result.stdout,
        )

    def test_env_show_cafeteria_500sqft_v2_json(self):
        result = run_launcher("env", "show", "cafeteria_500sqft_v2", "--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["alias"], "cafeteria_500sqft_v2")
        self.assertEqual(
            data["unreal_map_path"],
            "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2",
        )
        self.assertEqual(data["package_version"], ACTIVE_PACKAGE_VERSION)

    def test_live_cafeteria_500sqft_v2_default_flag_dry_run(self):
        result = run_launcher("live", "cafeteria_500sqft_v2", "--default", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn("--map cafeteria_500sqft_v2", result.stdout)
        self.assertIn("--movement-speed 600", result.stdout)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)
        self.assertNotIn("--live-lighting-mode realistic", result.stdout)
        self.assertNotIn("--flashlight-profile realistic_live_flashlight", result.stdout)
        self.assertNotIn("--startup-warmup-seconds 3", result.stdout)

    def test_live_cafeteria_500sqft_v2_beacon_dry_run(self):
        result = run_launcher("live", "cafeteria_500sqft_v2", "--beacon", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn("--map cafeteria_500sqft_v2", result.stdout)
        self.assertIn("--live-lighting-mode realistic", result.stdout)
        self.assertIn("--flashlight-profile realistic_live_flashlight", result.stdout)
        self.assertIn("--enable-flashlight", result.stdout)
        self.assertIn("--disable-auto-exposure", result.stdout)
        self.assertIn("--movement-speed 600", result.stdout)
        self.assertIn("--scene-light-intensity-scale 0.0005", result.stdout)
        self.assertIn("--startup-warmup-seconds 3", result.stdout)

    def test_live_cafeteria_500sqft_v2_without_mode_defaults_to_default_flag(self):
        result = run_launcher("live", "cafeteria_500sqft_v2", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)
        self.assertNotIn("--flashlight-profile realistic_live_flashlight", result.stdout)

    def test_live_cafeteria_500sqft_v2_setting_default_matches_default_flag(self):
        result = run_launcher("live", "cafeteria_500sqft_v2", "--setting", "default", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)
        self.assertNotIn("--live-lighting-mode realistic", result.stdout)
        self.assertNotIn("--flashlight-profile realistic_live_flashlight", result.stdout)

    def test_live_setting_cannot_combine_with_beacon(self):
        result = run_launcher("live", "cafeteria_500sqft_v2", "--setting", "realistic", "--beacon", "--dry-run")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--setting cannot be combined", result.stderr)

    def test_live_infinigen_indoors_0000_falls_back_to_map_path(self):
        result = run_launcher("live", "infinigen_indoors_0000", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/SPEAR/Scenes/infinigen_indoors_0000/Maps/infinigen_indoors_0000",
            result.stdout,
        )
        self.assertNotIn("--map infinigen_indoors_0000", result.stdout)

    def test_live_shopping_mall_scene_uses_map_path(self):
        result = run_launcher("live", "shopping_mall_scene", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL",
            result.stdout,
        )
        self.assertNotIn("--map shopping_mall_scene", result.stdout)

    def test_live_public_parking_uses_map_path(self):
        result = run_launcher("live", "public_parking", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model",
            result.stdout,
        )
        self.assertNotIn("--map public_parking", result.stdout)

    def test_live_industrial_studio_uses_map_path(self):
        result = run_launcher("live", "industrial_studio", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/"
            "Modern_Industrial_Studio_Interior_3D_Model",
            result.stdout,
        )
        self.assertNotIn("--map industrial_studio", result.stdout)

    def test_live_infinigen_1dcacf23_realistic_2x_uses_map_path(self):
        result = run_launcher("live", "infinigen_1dcacf23", "--setting", "realistic-2x", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/SPEAR/Scenes/infinigen_1dcacf23/Maps/infinigen_1dcacf23",
            result.stdout,
        )
        self.assertIn("--flashlight-profile realistic_live_flashlight_2x", result.stdout)
        self.assertIn("--scene-light-intensity-scale 0.0005", result.stdout)

    def test_live_infinigen_189cc130_realistic_2x_uses_map_path(self):
        result = run_launcher("live", "infinigen_189cc130", "--setting", "realistic-2x", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130",
            result.stdout,
        )
        self.assertIn("--flashlight-profile realistic_live_flashlight_2x", result.stdout)
        self.assertIn("--scene-light-intensity-scale 1.0", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)

    def test_live_infinigen_189cc130_enable_flashlight_removes_default_disable(self):
        result = run_launcher(
            "live",
            "infinigen_189cc130",
            "--setting",
            "realistic-2x",
            "--dry-run",
            "--",
            "--enable-flashlight",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--enable-flashlight", result.stdout)
        self.assertNotIn("--disable-flashlight", result.stdout)

    def test_live_beacon_enable_auto_exposure_passthrough_removes_mode_disable(self):
        result = run_launcher(
            "live",
            "cafeteria_500sqft_v2",
            "--beacon",
            "--dry-run",
            "--",
            "--enable-auto-exposure",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertNotIn("--disable-auto-exposure", result.stdout)

    def test_record_default_dry_run_continuously_records_path_and_manual_poses(self):
        result = run_launcher(
            "record",
            "cafeteria_500sqft_v2",
            "--default",
            "--path-file",
            "/tmp/cafeteria_path.json",
            "--pose-file",
            "/tmp/cafeteria_poses.jsonl",
            "--dry-run",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn("--map cafeteria_500sqft_v2", result.stdout)
        self.assertIn("--record-path", result.stdout)
        self.assertIn("--path-output-file /tmp/cafeteria_path.json", result.stdout)
        self.assertIn("--capture-poses", result.stdout)
        self.assertIn("--pose-output-file /tmp/cafeteria_poses.jsonl", result.stdout)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)

    def test_record_beacon_dry_run_can_disable_manual_pose_sidecar(self):
        result = run_launcher(
            "record",
            "cafeteria_500sqft_v2",
            "--beacon",
            "--no-manual-poses",
            "--dry-run",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--record-path", result.stdout)
        self.assertNotIn("--capture-poses", result.stdout)
        self.assertIn("--live-lighting-mode realistic", result.stdout)
        self.assertIn("--enable-flashlight", result.stdout)
        self.assertIn("--disable-auto-exposure", result.stdout)

    def test_repeat_beacon_dry_run_uses_recorded_path_and_replay_lighting(self):
        result = run_launcher(
            "repeat",
            "/tmp/cafeteria_path.json",
            "--beacon",
            "--output-dir",
            "/tmp/replay",
            "--dry-run",
            "--",
            "--width",
            "640",
            "--enable-auto-exposure",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/render_recorded_path.py", result.stdout)
        self.assertIn("--path-file /tmp/cafeteria_path.json", result.stdout)
        self.assertIn("--output-dir /tmp/replay", result.stdout)
        self.assertIn("--live-lighting-mode realistic", result.stdout)
        self.assertIn("--enable-flashlight", result.stdout)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--width 640", result.stdout)
        self.assertNotIn("--disable-auto-exposure", result.stdout)
        self.assertNotIn("--disable-render-history", result.stdout)
        self.assertNotIn("--movement-speed", result.stdout)
        self.assertNotIn("--startup-warmup-seconds", result.stdout)

    def test_repeat_beacon_dry_run_allows_explicit_render_history_reset(self):
        result = run_launcher(
            "repeat",
            "/tmp/cafeteria_path.json",
            "--beacon",
            "--dry-run",
            "--",
            "--disable-render-history",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--live-lighting-mode realistic", result.stdout)
        self.assertIn("--disable-render-history", result.stdout)
        self.assertNotIn("--enable-render-history", result.stdout)

    def test_replay_alias_default_dry_run_has_default_replay_lighting(self):
        result = run_launcher("replay", "/tmp/cafeteria_path.json", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/render_recorded_path.py", result.stdout)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)
        self.assertNotIn("--flashlight-profile realistic_live_flashlight", result.stdout)

    def test_live_infinigen_189cc130_realistic_default_uses_map_path(self):
        result = run_launcher(
            "live",
            "infinigen_189cc130_realistic",
            "--setting",
            "default",
            "--dry-run",
            "--",
            "--enable-auto-exposure",
            "--disable-flashlight",
            "--scene-light-intensity-scale",
            "1.0",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic",
            result.stdout,
        )
        self.assertIn("--movement-speed 600", result.stdout)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)
        self.assertIn("--scene-light-intensity-scale 1.0", result.stdout)

    def test_orbit_render_dark_cafeteria_uses_map_path(self):
        result = run_launcher(
            "orbit",
            "render",
            "cafeteria_500sqft_v2_flashlight_validation_dark",
            "--dry-run",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run_orbit_workflow.sh render", result.stdout)
        self.assertIn(
            "--map-path /Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark",
            result.stdout,
        )
        self.assertIn("--render-preset color-flashlight-only", result.stdout)

    def test_unknown_environment_failure_suggests_env_list(self):
        result = run_launcher("live", "missing_world", "--dry-run")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unknown environment: missing_world", result.stderr)
        self.assertIn("spear env list", result.stderr)

    def test_launcher_locates_repo_root_from_own_path(self):
        module = load_launcher_module()

        self.assertEqual(str(module.repo_root()), ROOT_DIR)
        self.assertEqual(str(module.ledger_path()), LEDGER)


if __name__ == "__main__":
    unittest.main()
