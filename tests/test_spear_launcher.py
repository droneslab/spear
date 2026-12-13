import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock


ROOT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
LAUNCHER = os.path.join(ROOT_DIR, "tools", "spear-run")
LEDGER = os.path.join(ROOT_DIR, "docs", "environment_ledger.json")
ACTIVE_PACKAGE_VERSION = "infinigen_helper_repair_20260808T041354Z"
ACTIVE_PACKAGE_RUN_ID = "infinigen_helper_repair_20260808T041354Z"
ACTIVE_PACKAGE_SHA256 = "35e3ece909396b4c6233e17757521bacc4f3ef80fb44ae3e3dc2cd28a49caad0"
ACTIVE_PACKAGE_VERIFICATION_ARTIFACT = (
    ".control-tower/runs/infinigen_helper_repair_20260808T041354Z/"
    "package_sha256.txt"
)
ACTIVE_PACKAGE_SIZE_BYTES = 8327644106
ACTIVE_PACKAGE_ENTRY_COUNT = 20916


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
    def test_generated_route_uses_same_path_interface_and_preserves_options(self):
        result = run_launcher('sequence', 'generate', 'museum', '--path-file',
                              '/tmp/spear-generated-route-test.json', '--length-m', '3',
                              '--seed', '12', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('generate_camera_route.py museum', result.stdout)
        self.assertIn('--length-m 3 --seed 12', result.stdout)
        result = run_launcher('sequence', 'generate', 'museum', '--path-file',
                              '/mnt/share/nas/generated.json', '--dry-run')
        self.assertNotEqual(result.returncode, 0)

    def test_dataset_commands_route_to_static_collector_and_exporter(self):
        result = run_launcher('dataset', 'resume', '--config', '/tmp/collection.yaml', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('clid_sim_collect.py resume --config /tmp/collection.yaml', result.stdout)
        result = run_launcher('dataset', 'export', '--input', '/tmp/capture', '--output',
                              '/tmp/export', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('clid_sim_export.py --input /tmp/capture --output /tmp/export', result.stdout)

    def test_static_sweep_command_and_nas_guard(self):
        result = run_launcher('sweep','sewer','--output-dir','/tmp/spear-sweep-test','--dry-run')
        self.assertEqual(result.returncode,0,result.stderr)
        for value in ('--static-sweep-dir','/tmp/spear-sweep-test','beacon_physical_60','UnrealEditor'):
            self.assertIn(value,result.stdout)
        result = run_launcher('sweep','sewer','--output-dir','/tmp/spear-sweep-test','--dry-run',
                              '--','--static-samples','256','--static-offline-quality','--sewer-decal-fallback')
        self.assertEqual(result.returncode,0,result.stderr)
        for value in ('--static-samples 256','--static-offline-quality','--sewer-decal-fallback'):
            self.assertIn(value,result.stdout)
        result = run_launcher('sweep','sewer','--output-dir','/mnt/share/nas/eph/forbidden','--dry-run')
        self.assertNotEqual(result.returncode,0)
        with tempfile.TemporaryDirectory() as directory:
            alias = os.path.join(directory,'alias')
            os.symlink('/mnt/share/nas/eph',alias)
            result = run_launcher('sweep','sewer','--output-dir',os.path.join(alias,'forbidden'),'--dry-run')
            self.assertNotEqual(result.returncode,0)

    def test_live_editor_constructs_editor_game_backend_with_camera_passthrough(self):
        result = run_launcher(
            "live",
            "apartment_0000",
            "--beacon",
            "--editor",
            "--dry-run",
            "--",
            "--resx",
            "1282",
            "--resy",
            "888",
            "--camera-hfov",
            "63",
            "--camera-vfov",
            "46",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        expected_uproject = os.path.join(
            ROOT_DIR, "cpp", "unreal_projects", "SpearSim", "SpearSim.uproject")
        self.assertIn(
            "--editor --editor-executable "
            "/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor "
            f"--editor-uproject {expected_uproject} --editor-launch-mode game",
            result.stdout,
        )
        self.assertIn("--resx 1282 --resy 888 --camera-hfov 63 --camera-vfov 46", result.stdout)
        self.assertIn("--flashlight-profile realistic_live_flashlight", result.stdout)

    def test_record_editor_constructs_editor_backend(self):
        result = run_launcher("record", "apartment_0000", "--editor", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--editor-launch-mode game", result.stdout)
        self.assertIn("--record-path", result.stdout)

    def test_managed_component_options_and_benchmark(self):
        result = run_launcher('sequence','collect-components','--route','/tmp/route.json',
                              '--output-dir','/tmp/managed-output','--detach','--stop-after','1','--dry-run')
        self.assertEqual(result.returncode,0,result.stderr)
        for value in ('component_sequence_jobs.py collect','--detach','--stop-after 1','--profile quality'):
            self.assertIn(value,result.stdout)
        result = run_launcher('sequence','pause-components','--output-dir','/tmp/managed-output',
                              '--after','position','--dry-run')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('component_sequence_jobs.py pause',result.stdout)
        self.assertIn('--after position',result.stdout)
        result = run_launcher('sequence','benchmark-components','--route','/tmp/route.json',
                              '--output-dir','/tmp/benchmark-output','--mode','plan','--dry-run')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('component_sequence_benchmark.py --output /tmp/benchmark-output',result.stdout)
        self.assertIn('--mode plan',result.stdout)

    def test_component_sequence_commands(self):
        help_result = run_launcher('sequence','--help')
        self.assertEqual(help_result.returncode,0,help_result.stderr)
        self.assertIn('collect-components',help_result.stdout)
        for command, expected in [('propose','propose'),('plan-components','plan'),('collect-components','collect'),('resume-components','resume'),('audit-components','audit'),('component-status','status')]:
            args = ['sequence',command]
            if command == 'propose':
                args += ['sewer']
            elif command in ('plan-components','collect-components','resume-components'):
                args += ['--route','/tmp/a.json','/tmp/b.json']
            result = run_launcher(*args,'--output-dir','/tmp/component-output','--dry-run')
            self.assertEqual(result.returncode,0,result.stderr)
            script = 'component_sequence_jobs.py' if command in ('collect-components','resume-components','component-status') else 'component_sequence_pipeline.py'
            self.assertIn(script + ' ' + expected,result.stdout)
            self.assertIn('--output /tmp/component-output',result.stdout)
        result = run_launcher('sequence','propose','sewer','--output-dir','/mnt/share/nas/forbidden','--dry-run')
        self.assertNotEqual(result.returncode,0)

    def test_route_studio_commands_preserve_options_and_legacy_proposals(self):
        cases = [
            (['studio','--root','/tmp/studio','--port','8899'], 'start --root /tmp/studio --port 8899'),
            (['build-map','sewer','--resolution-m','.1'], 'build-map --env sewer --resolution-m .1'),
            (['build-map','mall'], 'build-map --env shopping_mall_scene'),
            (['preview-route','--route','/tmp/route.json','--light-percent','70'], 'preview --route /tmp/route.json --light-percent 70'),
            (['propose','sewer','--motion-profile','slam','--candidates','30','--count','5'],
             'propose --env sewer --motion-profile slam --candidates 30 --count 5'),
        ]
        for arguments, expected in cases:
            with self.subTest(arguments=arguments):
                result = run_launcher('sequence',*arguments,'--dry-run')
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn('route_studio/cli.py ' + expected,result.stdout)
        legacy = run_launcher('sequence','propose','sewer','--output-dir','/tmp/legacy-proposal','--dry-run')
        self.assertEqual(legacy.returncode,0,legacy.stderr)
        self.assertIn('component_sequence_pipeline.py propose',legacy.stdout)
        blocked = run_launcher('sequence','propose','sewer','--motion-profile','slam',
                               '--output-dir','/mnt/share/nas/forbidden','--dry-run')
        self.assertNotEqual(blocked.returncode,0)
        unsupported = run_launcher('sequence','propose','sewer','--motion-profile','unknown','--dry-run')
        self.assertNotEqual(unsupported.returncode,0)

    def test_sequence_teach_and_render_commands(self):
        result = run_launcher('sequence','teach','sewer','--path-file','/tmp/never-existing-spear-test-path.json','--dry-run')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('--record-path',result.stdout)
        self.assertIn('--intensity 1700',result.stdout)
        self.assertIn('--editor',result.stdout)
        result = run_launcher('sequence','render','--path-file','/tmp/route.json','--output-dir','/tmp/sequence-out','--fps','10','--dry-run')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('render_stereo_sequence.py',result.stdout)
        self.assertIn('--fps 10',result.stdout)
        resumed = run_launcher('sequence', 'render', '--path-file', '/tmp/route.json',
                               '--output-dir', '/tmp/sequence-out', '--resume', '--dry-run')
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn('--resume', resumed.stdout)
        result = run_launcher('sequence','teach','sewer','--path-file','/mnt/share/nas/eph/forbidden.json','--dry-run')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('NAS is read-only',result.stderr)

    def test_sewer_physical_beacon_requires_source_editor(self):
        result = run_launcher('live', 'sewer', '--beacon', '--dry-run')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--editor --beacon', result.stderr)
        result = run_launcher('live', 'sewer', '--editor', '--beacon', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--flashlight-profile beacon_physical_60', result.stdout)
        self.assertIn('--intensity 3400', result.stdout)
        self.assertIn('--scene-light-intensity-scale 0.1', result.stdout)

    def test_live_default_preserves_packaged_backend(self):
        result = run_launcher("live", "apartment_0000", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("--editor", result.stdout)
        self.assertNotIn("--editor-executable", result.stdout)
        self.assertNotIn("--game", result.stdout)

    def test_live_rejects_conflicting_launch_backends(self):
        result = run_launcher(
            "live", "apartment_0000", "--editor", "--game", "--dry-run")

        self.assertEqual(result.returncode, 2)
        self.assertIn("not allowed with argument", result.stderr)

    def test_editor_backend_reports_missing_executable(self):
        launcher = load_launcher_module()
        args = launcher.build_parser().parse_args(
            ["live", "apartment_0000", "--editor", "--dry-run"])

        with mock.patch.object(launcher, "EDITOR_EXECUTABLE", "/missing/UnrealEditor"):
            with self.assertRaisesRegex(ValueError, "Editor executable does not exist"):
                launcher.launch_backend_args(args)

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
                "finished_at": "2026-08-08T04:28:10Z",
                "uat_exit_status": 0,
                "verify_exit_status": 0,
                "ledger_target_count": 13,
                "coverage_summary": (
                    "Replacement local Linux package completed on 2026-08-08 after the "
                    "authorized Infinigen cook-blocker repair. Archive and staged paks "
                    "match and contain the 13 explicitly requested maps, including "
                    "Sewerage and Museum Demo. Generated paks, staged builds, and "
                    "inventories remain local-only evidence because the package includes "
                    "licensed Fab content."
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
                "size_bytes": ACTIVE_PACKAGE_SIZE_BYTES,
                "entry_count": ACTIVE_PACKAGE_ENTRY_COUNT,
                "verification_artifact": ACTIVE_PACKAGE_VERIFICATION_ARTIFACT,
                "coverage_artifact": (
                    ".control-tower/runs/infinigen_helper_repair_20260808T041354Z/"
                    "logs/package_verify.log"
                ),
                "validation_caveat": (
                    "Sewer and Museum passed packaged startup, world selection, RPC/client "
                    "initialization, player/debug-camera creation, one-frame warmup, and "
                    "camera FOV reporting before intentional SIGINT cleanup. The user "
                    "visually inspected both environments on 2026-08-08 and confirmed they "
                    "look good; this is bounded user visual QA, not formal image-metric "
                    "validation. Movement, collision, navigation, and scale/player-start "
                    "certification remain unverified. Sewer emitted 746 repeated nonfatal "
                    "Nanite/translucent-material warnings, which remain nonfatal technical "
                    "debt and a visual-fidelity risk."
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
                    "infinigen_189cc130_polyhaven_v1",
                    "sewer",
                    "museum",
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
                "infinigen_189cc130_polyhaven_v1",
                "sewer",
                "museum",
                "detective_office",
                "home_interior",
                "cyberpunk_market",
                "abandoned_room",
                "raanak_scene",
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
            for package_field in (
                "package_version",
                "run_id",
                "finished_at",
                "sha256",
                "size_bytes",
                "entry_count",
                "verification_artifact",
            ):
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
            "infinigen_189cc130_polyhaven_v1",
            "sewer",
            "museum",
            "detective_office",
            "home_interior",
            "cyberpunk_market",
        ]:
            self.assertIn(alias, aliases)
        for alias in [
            "japanese_office",
            "college_cafeteria",
            "japanese_office_dark",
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
            "school_hallway",
        ]:
            self.assertNotIn(alias, aliases)
        for env in ledger["environments"]:
            self.assertTrue(required_fields.issubset(env))
            if env["unreal_map_path"] is None:
                self.assertIsNone(env["local_umap_path"])
                self.assertIsNone(env["package_version"])
            else:
                self.assertIsNotNone(env["local_umap_path"])
                if env["package_version"] is None:
                    self.assertIsNone(env["last_cooked_date"])
                    self.assertEqual(env["cook_artifacts"], [])
                else:
                    self.assertIsNotNone(env["package_version"])
                if env["package_version"] == ACTIVE_PACKAGE_VERSION:
                    self.assertIsNotNone(env["last_cooked_date"])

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
                "infinigen_189cc130_polyhaven_v1",
                "sewer",
                "museum",
                "detective_office",
                "home_interior",
                "cyberpunk_market",
                "abandoned_room",
                "raanak_scene",
            },
        )

    def test_env_show_sewer_and_museum_reports_packaged_startup_readiness(self):
        expected = {
            "sewer": "/Game/ASewerage/Maps/Sewerage",
            "museum": "/Game/Museum/Maps/Demo",
        }

        for alias, map_path in expected.items():
            with self.subTest(alias=alias):
                result = run_launcher("env", "show", alias, "--json")

                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual(data["unreal_map_path"], map_path)
                self.assertEqual(
                    data["status"],
                    "packaged-startup-ready-user-visual-approved-needs-simulation-validation",
                )
                self.assertEqual(data["last_cooked_date"], "2026-08-08")
                self.assertEqual(data["package_version"], ACTIVE_PACKAGE_VERSION)
                self.assertIn(ACTIVE_PACKAGE_VERIFICATION_ARTIFACT, data["cook_artifacts"])
                self.assertIn("packaged startup", data["validation"]["summary"])
                self.assertEqual(
                    data["validation"]["runtime_visual_validation"],
                    "packaged-startup-and-user-visual-approved-needs-simulation-validation",
                )
                self.assertEqual(
                    data["package_artifact"]["entry_count"],
                    ACTIVE_PACKAGE_ENTRY_COUNT,
                )

    def test_env_show_polyhaven_alias_marks_package_coverage_without_visual_qa(self):
        result = run_launcher("env", "show", "infinigen_189cc130_polyhaven_v1", "--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["alias"], "infinigen_189cc130_polyhaven_v1")
        self.assertEqual(
            data["unreal_map_path"],
            "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1",
        )
        self.assertEqual(data["last_cooked_date"], "2026-07-24")
        self.assertEqual(data["package_version"], ACTIVE_PACKAGE_VERSION)
        self.assertEqual(
            data["cook_artifacts"],
            [
                ".control-tower/runs/polyhaven_alias_linux_package_20260724T190857Z/"
                "post_verification_summary.json",
                ".control-tower/runs/polyhaven_alias_linux_package_20260724T190857Z/"
                "post_verification_summary.txt",
            ],
        )
        self.assertEqual(
            data["validation"]["validation_scope"],
            "material/editor-slot and package-coverage validated; no visual QA",
        )
        self.assertEqual(data["validation"]["runtime_visual_validation"], "not-validated")
        self.assertEqual(data["validation"]["cook_package_validation"], "package-coverage-passed")
        self.assertEqual(data["validation"]["visual_qa"], "not-validated")
        package_coverage = data["validation"]["package_coverage"]
        self.assertEqual(package_coverage["status"], "passed")
        self.assertEqual(package_coverage["run_id"], ACTIVE_PACKAGE_RUN_ID)
        self.assertEqual(package_coverage["sha256"], ACTIVE_PACKAGE_SHA256)
        self.assertEqual(package_coverage["size_bytes"], ACTIVE_PACKAGE_SIZE_BYTES)
        self.assertEqual(package_coverage["entry_count"], ACTIVE_PACKAGE_ENTRY_COUNT)
        self.assertEqual(
            data["package_artifact"]["verification_artifact"],
            ACTIVE_PACKAGE_VERIFICATION_ARTIFACT,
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

    def test_env_list_includes_sewer_and_museum_by_default(self):
        result = run_launcher("env", "list")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "sewer\tpackaged-startup-ready-user-visual-approved-needs-simulation-validation\t"
            "/Game/ASewerage/Maps/Sewerage",
            result.stdout,
        )
        self.assertIn(
            "museum\tpackaged-startup-ready-user-visual-approved-needs-simulation-validation\t"
            "/Game/Museum/Maps/Demo",
            result.stdout,
        )

    def test_env_show_editor_load_validated_vendor_environments(self):
        expected = {
            "detective_office": ("/Game/Detective_Office/Maps/NewMap", 1172, 1),
            "home_interior": ("/Game/Home_Interior/Maps/Home_Interior", 280, 0),
            "cyberpunk_market": (
                "/Game/CyberMarket/Maps/CiberUndergroundMarket",
                20377,
                0,
            ),
        }

        for alias, (map_path, actor_count, player_starts) in expected.items():
            with self.subTest(alias=alias):
                result = run_launcher("env", "show", alias, "--json")

                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual(data["unreal_map_path"], map_path)
                self.assertEqual(
                    data["status"],
                    "editor-load-validated-needs-runtime-validation",
                )
                self.assertIsNone(data["last_cooked_date"])
                self.assertIsNone(data["package_version"])
                self.assertEqual(data["cook_artifacts"], [])
                self.assertEqual(data["validation"]["actor_count"], actor_count)
                self.assertEqual(data["validation"]["player_start_count"], player_starts)
                self.assertFalse(data["validation"]["map_specific_game_mode_override"])

                if alias == "cyberpunk_market":
                    for validation_field in (
                        "cook_package_validation",
                        "packaged_startup_validation",
                        "runtime_startup_validation",
                        "user_visual_validation",
                        "simulation_validation",
                        "navigation_validation",
                        "collision_validation",
                        "spawn_behavior_validation",
                    ):
                        self.assertEqual(
                            data["validation"][validation_field],
                            "not-validated",
                        )
                    self.assertEqual(data["validation"]["lighting_actor_count"], 306)
                    self.assertIn("extensive", data["validation"]["lighting"])

    def test_env_list_includes_editor_load_validated_vendor_environments_by_default(self):
        result = run_launcher("env", "list")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "detective_office\teditor-load-validated-needs-runtime-validation\t"
            "/Game/Detective_Office/Maps/NewMap",
            result.stdout,
        )
        self.assertIn(
            "home_interior\teditor-load-validated-needs-runtime-validation\t"
            "/Game/Home_Interior/Maps/Home_Interior",
            result.stdout,
        )
        self.assertIn(
            "cyberpunk_market\teditor-load-validated-needs-runtime-validation\t"
            "/Game/CyberMarket/Maps/CiberUndergroundMarket",
            result.stdout,
        )

    def test_env_list_includes_polyhaven_alias(self):
        result = run_launcher("env", "list")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "infinigen_189cc130_polyhaven_v1\tneeds-runtime-visual-validation\t"
            "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1",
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

    def test_live_infinigen_189cc130_polyhaven_v1_uses_map_path(self):
        result = run_launcher(
            "live",
            "infinigen_189cc130_polyhaven_v1",
            "--default",
            "--dry-run",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examples/flashlight/run.py", result.stdout)
        self.assertIn(
            "--map-path /Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1",
            result.stdout,
        )
        self.assertNotIn("--map infinigen_189cc130_polyhaven_v1", result.stdout)
        self.assertIn("--movement-speed 600", result.stdout)
        self.assertIn("--enable-auto-exposure", result.stdout)
        self.assertIn("--disable-flashlight", result.stdout)

    def test_live_sewer_and_museum_default_dry_run_use_direct_map_paths(self):
        expected = {
            "sewer": "/Game/ASewerage/Maps/Sewerage",
            "museum": "/Game/Museum/Maps/Demo",
        }

        for alias, map_path in expected.items():
            with self.subTest(alias=alias):
                result = run_launcher("live", alias, "--default", "--dry-run")

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("examples/flashlight/run.py", result.stdout)
                self.assertIn(f"--map-path {map_path}", result.stdout)
                self.assertNotIn(f"--map {alias}", result.stdout)
                self.assertIn("--movement-speed 600", result.stdout)
                self.assertIn("--enable-auto-exposure", result.stdout)
                self.assertIn("--disable-flashlight", result.stdout)

    def test_live_editor_load_validated_vendor_environments_dry_run_use_direct_map_paths(self):
        expected = {
            "detective_office": "/Game/Detective_Office/Maps/NewMap",
            "home_interior": "/Game/Home_Interior/Maps/Home_Interior",
            "cyberpunk_market": "/Game/CyberMarket/Maps/CiberUndergroundMarket",
        }

        for alias, map_path in expected.items():
            with self.subTest(alias=alias):
                result = run_launcher("live", alias, "--default", "--dry-run")

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"--map-path {map_path}", result.stdout)
                self.assertNotIn(f"--map {alias}", result.stdout)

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


class SpearCollectBoundaryTests(unittest.TestCase):
    def _run_collect(self, verified):
        launcher = load_launcher_module()
        captured = {}

        class Executor:
            def __init__(self, **kwargs):
                captured.update(kwargs)

            def run(self):
                return {"state": "complete", "production_raw_backend_verified": verified}

        fake = types.SimpleNamespace(CollectionExecutor=Executor, CollectionError=RuntimeError)
        args = types.SimpleNamespace(
            plan="plan.json", output_dir="output", dry_run=False, max_attempts=2,
            production_raw=True, packaged_acceptance_record="record.json",
            packaged_acceptance_authority="authority.json")
        with mock.patch.dict(sys.modules, {"clid_collection": fake}), \
                mock.patch("sys.stderr", new_callable=lambda: __import__("io").StringIO()) as stderr:
            code = launcher.collect(args)
        return code, captured, stderr.getvalue()

    def test_public_collect_rejects_unverified_production_manifest(self):
        code, captured, stderr = self._run_collect(False)
        self.assertEqual(code, 1)
        self.assertIn("production raw output is not accepted", stderr)
        self.assertEqual(captured["packaged_acceptance_record"], "record.json")
        self.assertEqual(captured["packaged_acceptance_authority"], "authority.json")

    def test_public_collect_accepts_verified_production_manifest(self):
        code, _, stderr = self._run_collect(True)
        self.assertEqual(code, 0, stderr)

    def test_public_collect_parser_exposes_acceptance_arguments(self):
        launcher = load_launcher_module()
        args = launcher.build_parser().parse_args([
            "collect", "plan.json", "--output-dir", "output", "--production-raw",
            "--packaged-acceptance-record", "record.json",
            "--packaged-acceptance-authority", "authority.json"])
        self.assertEqual(args.packaged_acceptance_record, "record.json")
        self.assertEqual(args.packaged_acceptance_authority, "authority.json")


if __name__ == "__main__":
    unittest.main()
