import ast
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np


ROOT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "python"))

MODULE_FILE = os.path.join(ROOT_DIR, "examples", "flashlight", "run_orbit_collection.py")
WORKFLOW_FILE = os.path.join(ROOT_DIR, "examples", "flashlight", "run_orbit_workflow.sh")
SPEC = importlib.util.spec_from_file_location("run_orbit_collection", MODULE_FILE)
orbit_collection = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = orbit_collection
SPEC.loader.exec_module(orbit_collection)

RUN_MODULE_FILE = os.path.join(ROOT_DIR, "examples", "flashlight", "run.py")
RUN_SPEC = importlib.util.spec_from_file_location("flashlight_run", RUN_MODULE_FILE)
flashlight_run = importlib.util.module_from_spec(RUN_SPEC)
sys.modules[RUN_SPEC.name] = flashlight_run
RUN_SPEC.loader.exec_module(flashlight_run)


def make_orbit_spec():
    return {
        "schema_version": "1.0.0",
        "map": "cafeteria_500sqft_v2_flashlight_validation_dark",
        "map_path": None,
        "start_camera_pose": {
            "camera_location": {"X": 0.0, "Y": 0.0, "Z": 100.0},
            "camera_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
        },
        "target_point": {"X": 100.0, "Y": 0.0, "Z": 100.0},
        "target_was_fallback": False,
        "orbit_radius": 100.0,
        "orbit_duration_seconds": 1.0,
        "fps": 24.0,
        "image_size": {"width": 320, "height": 240},
        "fov_degrees": 80.0,
        "light_baseline_settings": {
            "name": "baseline",
            "enabled": True,
            "intensity": 30000.0,
            "yaw_offset_degrees": 0.0,
            "pitch_offset_degrees": 0.0,
        },
    }


def make_light_settings(name="baseline_on", intensity=30000.0):
    return [{
        "name": name,
        "enabled": True,
        "intensity": intensity,
        "yaw_offset_degrees": 0.0,
        "pitch_offset_degrees": 0.0,
    }]


class NonJsonSerializable:
    pass


class FakeCaptureComponent:
    def __init__(self, events=None, name=None):
        self.events = events
        self.name = name
        self.bCameraCutThisFrame = False
        self.bAlwaysPersistRenderingState = True
        self.PostProcessSettings = {
            "override_dynamic_global_illumination_method": True,
            "override_reflection_method": True,
        }
        self.ShowFlagSettings = []
        self.ShowFlags = FakeShowFlags()
        self.capture_count = 0
        self.camera_cut_values_at_capture = []
        self.prepared_capture_transactions = []
        self.initialize_count = 0
        self.initialize_sp_funcs_count = 0

    def CaptureScene(self):
        if self.events is not None:
            self.events.append(f"capture:{self.name}")
        self.capture_count += 1
        self.camera_cut_values_at_capture.append(self.bCameraCutThisFrame)
        # UE 5.5 consumes the one-shot flag during CaptureScene.
        self.bCameraCutThisFrame = False

    def PrepareCLIDCapture(self, CaptureTransactionIdentity):
        if self.events is not None:
            self.events.append(f"prepare:{self.name}")
        self.prepared_capture_transactions.append(CaptureTransactionIdentity)
        self.bCameraCutThisFrame = True

    def read_pixels(self):
        return {
            "arrays": {
                "data": np.array([[self.capture_count]], dtype=np.float32),
            },
        }

    def Initialize(self):
        self.initialize_count += 1
        self.bAlwaysPersistRenderingState = True
        self.PostProcessSettings["override_dynamic_global_illumination_method"] = True
        self.PostProcessSettings["override_reflection_method"] = True

    def initialize_sp_funcs(self):
        self.initialize_sp_funcs_count += 1


class FakeGeneratedRawCaptureComponent(FakeCaptureComponent):
    def __init__(self, **overrides):
        super().__init__()
        self.raw_contract = dict(
            orbit_collection.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT)
        self.raw_contract.update(overrides)
        self.render_target_contract = {
            key: self.raw_contract[key]
            for key in ("srgb", "force_linear_gamma", "target_gamma")
        }
        self.configure_raw_count = 0

    def GetRuntimeWidth(self):
        return self.raw_contract["width"]

    def GetRuntimeHeight(self):
        return self.raw_contract["height"]

    def GetRuntimeFOVAngle(self):
        return self.raw_contract["fov_angle"]

    def GetRuntimeCaptureSourceDeclaration(self):
        return self.raw_contract["capture_source"]

    def GetRuntimeRenderTargetFormatDeclaration(self):
        return self.raw_contract["render_target_format"]

    def GetRuntimeChannelDataTypeDeclaration(self):
        return self.raw_contract["channel_data_type"]

    def GetRuntimeNumChannelsPerPixel(self):
        return self.raw_contract["num_channels_per_pixel"]

    def GetRuntimeRenderTargetSRGB(self):
        return self.render_target_contract["srgb"]

    def GetRuntimeRenderTargetForceLinearGamma(self):
        return self.render_target_contract["force_linear_gamma"]

    def GetRuntimeRenderTargetGamma(self):
        return self.render_target_contract["target_gamma"]

    def GetRuntimeOverrideTextureRenderTargetFormat(self):
        return self.raw_contract["override_render_target_format"]

    def GetRuntimeOverrideTextureRenderTargetSRGB(self):
        return self.raw_contract["override_render_target_srgb"]

    def GetRuntimeOverrideTextureRenderTargetForceLinearGamma(self):
        return self.raw_contract["override_render_target_force_linear_gamma"]

    def GetRuntimeOverrideTextureRenderTargetGamma(self):
        return self.raw_contract["override_render_target_gamma"]

    def GetRuntimeUseSceneViewExtension(self):
        return self.raw_contract["use_scene_view_extension"]

    def GetRuntimeCaptureEveryFrame(self):
        return self.raw_contract["capture_every_frame"]

    def GetRuntimeCaptureOnMovement(self):
        return self.raw_contract["capture_on_movement"]

    def GetRuntimeAlwaysPersistRenderingState(self):
        return self.raw_contract["always_persist_rendering_state"]

    def GetRuntimePostProcessBlendWeight(self):
        return self.raw_contract["post_process_blend_weight"]

    def GetRuntimeBufferingModeDeclaration(self):
        return self.raw_contract["buffering_mode"]

    def GetRuntimeReadPixelData(self):
        return self.raw_contract["read_pixel_data"]

    def GetRuntimeTemporalStateDisabled(self):
        return self.raw_contract["temporal_state_disabled"]

    def GetRuntimeCLIDRawConfigurationValid(self):
        if "configuration_valid" in self.raw_contract:
            return self.raw_contract["configuration_valid"]
        expected = orbit_collection.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT
        runtime_fields = (
            "override_render_target_format",
            "override_render_target_srgb",
            "override_render_target_force_linear_gamma",
            "override_render_target_gamma",
            "use_scene_view_extension",
            "capture_every_frame",
            "capture_on_movement",
            "always_persist_rendering_state",
            "post_process_blend_weight",
            "buffering_mode",
            "read_pixel_data",
        )
        return all(
            self.raw_contract[field] == expected[field]
            for field in runtime_fields)

    def GetRuntimePixelFormatDeclaration(self):
        return self.raw_contract.get("pixel_format", "PF_FloatRGBA")

    def GetRuntimePreExposureDisabled(self):
        return self.raw_contract.get("pre_exposure_disabled", True)

    def GetRuntimeManualExposureConfigured(self):
        return self.raw_contract.get("manual_exposure_configured", True)

    def GetRuntimePostProcessConfigurationIntentValid(self):
        return self.raw_contract.get("post_process_configuration_intent_valid", True)

    def ConfigureCLIDRawLinearCapture(self):
        self.configure_raw_count += 1


class FakeRuntimeMutatedRawCaptureComponent(FakeGeneratedRawCaptureComponent):
    def __init__(self, runtime_field, runtime_value):
        super().__init__()
        self.runtime_field = runtime_field
        self.runtime_value = runtime_value

    def ConfigureCLIDRawLinearCapture(self):
        super().ConfigureCLIDRawLinearCapture()
        self.raw_contract[self.runtime_field] = self.runtime_value


class FakeRuntimeTargetMutatedRawCaptureComponent(FakeGeneratedRawCaptureComponent):
    def __init__(self, runtime_field, runtime_value):
        super().__init__()
        self.runtime_field = runtime_field
        self.runtime_value = runtime_value

    def ConfigureCLIDRawLinearCapture(self):
        super().ConfigureCLIDRawLinearCapture()
        self.render_target_contract[self.runtime_field] = self.runtime_value


class FakeShowFlags:
    def __init__(self):
        self.values = {}

    def __getattr__(self, name):
        if not name.startswith("Set"):
            raise AttributeError(name)

        def setter(value):
            self.values[name[3:]] = value

        return setter


class FakeLightComponent:
    def __init__(self, supports_indirect=True):
        self.visible = True
        self.intensity = 100.0
        self.indirect_lighting_intensity = 1.0
        self.source_radius = None
        self.soft_source_radius = None
        self.cast_shadows = None
        self.cast_dynamic_shadows = None
        self.contact_shadows = None
        self.contact_shadow_length = None
        self.use_inverse_squared_falloff = None
        self.cast_raytraced_shadow = None
        self.supports_indirect = supports_indirect

    def SetVisibility(self, bNewVisibility, bPropagateToChildren):
        self.visible = bNewVisibility

    def SetIntensity(self, NewIntensity):
        self.intensity = NewIntensity

    def SetIndirectLightingIntensity(self, NewIntensity):
        if not self.supports_indirect:
            raise AttributeError("No indirect lighting intensity")
        self.indirect_lighting_intensity = NewIntensity

    def SetSourceRadius(self, bNewValue):
        self.source_radius = bNewValue

    def SetSoftSourceRadius(self, bNewValue):
        self.soft_source_radius = bNewValue

    def SetCastShadows(self, bNewValue):
        self.cast_shadows = bNewValue

    def SetCastDynamicShadows(self, bNewValue):
        self.cast_dynamic_shadows = bNewValue

    def SetUseContactShadow(self, bNewValue):
        self.contact_shadows = bNewValue

    def SetContactShadowLength(self, bNewValue):
        self.contact_shadow_length = bNewValue

    def SetUseInverseSquaredFalloff(self, bNewValue):
        self.use_inverse_squared_falloff = bNewValue

    def SetCastRaytracedShadow(self, bNewValue):
        self.cast_raytraced_shadow = bNewValue


class FakeReflectedSourceRadiusLightComponent:
    def __init__(self):
        self.source_radius = None
        self.soft_source_radius = None
        self.source_radius_args = []
        self.soft_source_radius_args = []

    def SetSourceRadius(self, **kwargs):
        self.source_radius_args.append(kwargs)
        if set(kwargs.keys()) != {"bNewValue"}:
            raise RuntimeError("SetSourceRadius called with non-reflected argument names")
        self.source_radius = kwargs["bNewValue"]

    def SetSoftSourceRadius(self, **kwargs):
        self.soft_source_radius_args.append(kwargs)
        if set(kwargs.keys()) != {"bNewValue"}:
            raise RuntimeError("SetSoftSourceRadius called with non-reflected argument names")
        self.soft_source_radius = kwargs["bNewValue"]


class FakeEditorPropertyLightComponent:
    __slots__ = ("properties",)

    def __init__(self):
        self.properties = {}

    def set_editor_property(self, name, value):
        if name not in {"SourceRadius", "SoftSourceRadius", "UseInverseSquaredFalloff", "CastRaytracedShadow"}:
            raise AttributeError(name)
        self.properties[name] = value

    def get_editor_property(self, name):
        if name not in self.properties:
            raise AttributeError(name)
        return self.properties[name]


class FakeEnumRayTracedMethodLightComponent:
    def __init__(self):
        self.CastRaytracedShadows = None
        self.values = []

    def SetCastRaytracedShadows(self, bNewValue):
        self.values.append(bNewValue)
        self.CastRaytracedShadows = 1 if bNewValue is True else bNewValue


class FakeEnumRayTracedPropertyLightComponent:
    def __init__(self):
        self.properties = {}
        self.values = []

    def set_editor_property(self, name, value):
        if name != "CastRaytracedShadows":
            raise AttributeError(name)
        self.values.append(value)
        self.properties[name] = 1 if value is True else value

    def get_editor_property(self, name):
        if name not in self.properties:
            raise AttributeError(name)
        return self.properties[name]


class FakeStringRejectingRayTracedMethodLightComponent:
    def __init__(self):
        self.cast_raytraced_shadow = None
        self.values = []

    def SetCastRaytracedShadow(self, bNewValue):
        self.values.append(bNewValue)
        if isinstance(bNewValue, str):
            raise AssertionError("string ray-traced shadow values should not be attempted")
        self.cast_raytraced_shadow = bNewValue


class FakeMissingShapeLightComponent:
    __slots__ = ()


class FakeDynamicMissingShapeLightComponent:
    pass


class FakeEnvironmentComponent:
    def __init__(self):
        self.visible = True
        self.Intensity = 3.0

    def SetVisibility(self, bNewVisibility, bPropagateToChildren):
        self.visible = bNewVisibility


class FakeEditorPropertyCaptureComponent(FakeCaptureComponent):
    def __init__(self, persist_property_name):
        super().__init__()
        self.persist_property_name = persist_property_name
        del self.bAlwaysPersistRenderingState
        self.properties = {
            persist_property_name: True,
            "post_process_settings": self.PostProcessSettings,
        }

    def set_editor_property(self, name, value):
        if name not in self.properties:
            raise AttributeError(name)
        self.properties[name] = value

    def get_editor_property(self, name):
        if name not in self.properties:
            raise AttributeError(name)
        return self.properties[name]


class FakeUnrealService:
    def __init__(self, components_by_actor, components_by_name=None, cvar_values=None):
        self.components_by_actor = components_by_actor
        self.components_by_name = components_by_name or {}
        self.cvar_values = cvar_values or {}
        self.component_name_requests = []

    def find_actors(self):
        return list(self.components_by_actor.keys())

    def get_components_by_class(self, actor, uclass, include_from_child_actors):
        self.request = {
            "uclass": uclass,
            "include_from_child_actors": include_from_child_actors,
        }
        actor_components = self.components_by_actor[actor]
        if isinstance(actor_components, dict):
            return actor_components.get(uclass, [])
        return actor_components

    def load_class(self, uclass, name):
        self.loaded_class = {
            "uclass": uclass,
            "name": name,
        }
        return name

    def spawn_actor(self, uclass):
        self.spawned_actor = {
            "uclass": uclass,
        }
        return "camera_sensor"

    def set_stable_name_for_actor(self, actor, stable_name):
        self.stable_name = {
            "actor": actor,
            "stable_name": stable_name,
        }

    def destroy_actor(self, actor):
        if not hasattr(self, "destroyed_actors"):
            self.destroyed_actors = []
        self.destroyed_actors.append(actor)
        if hasattr(self, "destroy_error"):
            raise self.destroy_error

    def get_component_by_name(self, actor, component_name, uclass):
        self.component_name_requests.append(component_name)
        self.last_component_by_name_request = {
            "actor": actor,
            "component_name": component_name,
            "uclass": uclass,
        }
        return self.components_by_name[component_name]

    def find_console_variable_by_name(self, console_variable_name):
        if console_variable_name not in self.cvar_values:
            return None
        return console_variable_name

    def get_console_variable_value_as_int(self, cvar):
        return int(self.cvar_values[cvar])


class FakeZeroConsoleVariableHandleUnrealService(FakeUnrealService):
    def __init__(self):
        super().__init__(components_by_actor={})
        self.value_getter_calls = []

    def find_console_variable_by_name(self, console_variable_name):
        return 0

    def get_console_variable_value_as_int(self, cvar):
        self.value_getter_calls.append(cvar)
        raise AssertionError("console variable value getter should not be called for null handles")


class FakeRenderingService:
    def __init__(self):
        self.align_requests = []

    def align_camera_with_viewport(self, **kwargs):
        self.align_requests.append(kwargs)


class FakeFrameContext:
    def __init__(self, owner, name):
        self.owner = owner
        self.name = name

    def __enter__(self):
        self.owner.events.append(f"begin:{self.name}")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.owner.events.append(f"end:{self.name}")
        return False


class FakeInstance:
    def __init__(self):
        self.events = []

    def begin_frame(self):
        return FakeFrameContext(owner=self, name="begin_frame")

    def end_frame(self, single_step=False):
        self.events.append(f"single_step:{single_step}")
        return FakeFrameContext(owner=self, name="end_frame")


class FakeFlashlight:
    def __init__(self):
        self.poses = []

    def K2_SetActorLocationAndRotation(self, **kwargs):
        self.poses.append(kwargs)


class FakeGame:
    def __init__(self, components_by_actor=None, components_by_name=None, cvar_values=None):
        self.unreal_service = FakeUnrealService(
            components_by_actor=components_by_actor or {},
            components_by_name=components_by_name,
            cvar_values=cvar_values)
        self.rendering_service = FakeRenderingService()


class FakeConsolePlayerController:
    def __init__(self):
        self.commands = []

    def ConsoleCommand(self, Command, bWriteToLog):
        self.commands.append((Command, bWriteToLog))


class FakeAnalogPlayerController:
    def __init__(self, values):
        self.values = values
        self.requests = []

    def GetInputAnalogKeyState(self, Key):
        self.requests.append(Key)
        return self.values.get(Key["KeyName"], 0.0)


class FakeNoDirectConsolePlayerController:
    pass


class FakeKismetSystemLibrary:
    def __init__(self):
        self.commands = []

    def ExecuteConsoleCommand(self, Command, SpecificPlayer=None):
        self.commands.append((Command, SpecificPlayer))


class FakeGameplayStatics:
    def __init__(self, player_controller):
        self.player_controller = player_controller

    def GetPlayerController(self, PlayerIndex):
        return self.player_controller


class FakeConsoleGame(FakeGame):
    def __init__(self, cvar_values=None):
        super().__init__(cvar_values=cvar_values)
        self.player_controller = FakeConsolePlayerController()

    def get_unreal_object(self, uclass):
        self.uclass = uclass
        return FakeGameplayStatics(player_controller=self.player_controller)


class FakeKismetConsoleGame(FakeGame):
    def __init__(self):
        super().__init__()
        self.player_controller = FakeNoDirectConsolePlayerController()
        self.kismet_system_library = FakeKismetSystemLibrary()

    def get_unreal_object(self, uclass):
        if uclass == "UGameplayStatics":
            return FakeGameplayStatics(player_controller=self.player_controller)
        if uclass == "UKismetSystemLibrary":
            return self.kismet_system_library
        raise AttributeError(uclass)


class FakeZeroConsoleVariableHandleGame(FakeConsoleGame):
    def __init__(self):
        super().__init__()
        self.unreal_service = FakeZeroConsoleVariableHandleUnrealService()


class FakeShowFlagSettingsSetPropertyComponent:
    def __init__(self):
        self.calls = []
        self.ShowFlags = FakeShowFlags()

    def set_property_value(self, property_name, value, notify_editor=False):
        self.calls.append((property_name, value, notify_editor))
        if property_name != "ShowFlagSettings":
            raise AttributeError(property_name)
        if not value or "show_flag_name" not in value[0] or "enabled" not in value[0]:
            raise ValueError("snake-case show flag settings required")


class OrbitCollectionValidationTests(unittest.TestCase):
    def test_planar_visibility_retains_endpoints_and_hit_evidence(self):
        class EngineTypes:
            def ConvertToTraceType(self, CollisionChannel):
                self.channel = CollisionChannel
                return "visibility"

        class TraceLibrary:
            def __init__(self):
                self.calls = []

            def call(self, function_name, args, as_dict):
                self.calls.append((function_name, args, as_dict))
                if len(self.calls) == 3:
                    return {
                        "ReturnValue": True,
                        "OutHit": {
                            "ImpactPoint": {"X": 25.0, "Y": 0.0, "Z": 0.0},
                            "Distance": 25.0,
                            "Actor": 42,
                        },
                    }
                return {"ReturnValue": False, "OutHit": {}}

        class Game:
            def __init__(self):
                self.engine_types = EngineTypes()
                self.library = TraceLibrary()

            def get_unreal_object(self, uclass):
                return self.engine_types if uclass == "UEngineTypes" else self.library

        result = orbit_collection.verify_clear_planar_footprint(
            Game(), {"X": 0, "Y": 0, "Z": 0},
            {"Pitch": 0, "Yaw": 0, "Roll": 0},
            distance_cm=100.0, half_angle_degrees=30.0, sectors=4)

        self.assertEqual(result["contract_version"], "spear.planar_footprint_visibility.v2")
        self.assertFalse(result["verified"])
        self.assertEqual((result["clear_trace_count"], result["trace_count"]), (4, 5))
        self.assertEqual(result["traces"][0]["end"], {"X": 100.0, "Y": 0.0, "Z": 0.0})
        self.assertEqual(result["traces"][2]["sector_index"], 1)
        self.assertEqual(result["traces"][2]["hit_result"]["Actor"], 42)
        self.assertEqual(
            result["traces"][2]["hit_result"]["ImpactPoint"],
            {"X": 25.0, "Y": 0.0, "Z": 0.0})

    def run_workflow_with_fake_python(self, workflow_args, env_overrides=None):
        with tempfile.TemporaryDirectory() as temp_dir:
            fake_python = os.path.join(temp_dir, "fake_python.py")
            log_file = os.path.join(temp_dir, "workflow_calls.jsonl")
            with open(fake_python, "w", encoding="utf-8") as f:
                f.write("""#!/usr/bin/env python3
import json
import os
import sys

argv = sys.argv[1:]

def arg_value(flag):
    try:
        return argv[argv.index(flag) + 1]
    except ValueError:
        return None

settings_file = arg_value("--light-settings-file")
settings = None
if settings_file is not None:
    with open(settings_file, "r", encoding="utf-8") as f:
        settings = json.load(f)

record = {
    "argv": argv,
    "map": arg_value("--map"),
    "map_path": arg_value("--map-path"),
    "scene_light_intensity_scale": arg_value("--scene-light-intensity-scale"),
    "light_settings_file": settings_file,
    "output_dir": arg_value("--output-dir"),
    "flashlight_profile": arg_value("--flashlight-profile"),
    "flashlight_profile_file": arg_value("--flashlight-profile-file"),
    "render_lighting_mode": arg_value("--render-lighting-mode"),
    "intensity": arg_value("--intensity"),
    "attenuation_radius": arg_value("--attenuation-radius"),
    "inner_cone_angle": arg_value("--inner-cone-angle"),
    "outer_cone_angle": arg_value("--outer-cone-angle"),
    "source_radius": arg_value("--source-radius"),
    "soft_source_radius": arg_value("--soft-source-radius"),
    "settings": settings,
}
with open(os.environ["WORKFLOW_FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(record, sort_keys=True) + "\\n")
""")
            os.chmod(fake_python, 0o755)
            env = os.environ.copy()
            env.update({
                "PYTHON": fake_python,
                "TMPDIR": temp_dir,
                "WORKFLOW_FAKE_LOG": log_file,
            })
            if env_overrides:
                env.update(env_overrides)

            result = subprocess.run(
                [WORKFLOW_FILE] + workflow_args,
                cwd=ROOT_DIR,
                env=env,
                check=True,
                capture_output=True,
                text=True)

            records = []
            if os.path.exists(log_file):
                with open(log_file, "r", encoding="utf-8") as f:
                    records = [json.loads(line) for line in f]
            return result, records

    def test_parse_args_defaults_orbit_controls_to_shoulders(self):
        args = orbit_collection.parse_args([])

        self.assertEqual(args.select_key, "Gamepad_RightShoulder")
        self.assertEqual(args.orbit_key, "Gamepad_LeftShoulder")
        self.assertEqual(args.toggle_key, "Gamepad_FaceButton_Right")
        self.assertEqual(args.aim_left_key, "Gamepad_DPad_Left")
        self.assertEqual(args.aim_right_key, "Gamepad_DPad_Right")
        self.assertEqual(args.aim_up_key, "Gamepad_DPad_Up")
        self.assertEqual(args.aim_down_key, "Gamepad_DPad_Down")
        self.assertEqual(args.flashlight_profile, "clid_collection_60_full")
        self.assertEqual(args.intensity, 1500.0)
        self.assertEqual(args.indirect_lighting_intensity, 0.25)
        self.assertEqual(args.inner_cone_angle, 26.0)
        self.assertAlmostEqual(args.outer_cone_angle, 30.0)
        self.assertEqual(args.source_radius, 2.0)
        self.assertEqual(args.soft_source_radius, 12.0)
        self.assertTrue(args.cast_shadows)
        self.assertTrue(args.cast_dynamic_shadows)
        self.assertTrue(args.contact_shadows)
        self.assertFalse(args.use_inverse_squared_falloff)
        self.assertEqual(args.contact_shadow_length, 0.25)
        self.assertEqual(args.scene_light_intensity_scale, 1.0)
        self.assertTrue(args.disable_auto_exposure)
        self.assertTrue(args.disable_render_history)
        self.assertEqual(args.render_lighting_mode, "natural")
        self.assertEqual(args.depth_visualization_lower_percentile, 1.0)
        self.assertEqual(args.depth_visualization_upper_percentile, 99.0)
        self.assertIsNone(args.depth_visualization_min_meters)
        self.assertIsNone(args.depth_visualization_max_meters)
        self.assertEqual(args.camera_hfov, 63.0)
        self.assertEqual(args.camera_vfov, 46.0)
        self.assertEqual((args.width, args.height), (1280, 887))
        self.assertAlmostEqual(args.camera_model["requested_aspect_ratio"], 1.4436681865181191)

    def test_collection_profile_uses_30_half_60_full_cone_semantics(self):
        args = orbit_collection.parse_args([])
        settings = orbit_collection.flashlight_profiles.get_resolved_flashlight_settings(args)

        self.assertEqual(settings["outer_cone_angle"], 30.0)
        self.assertEqual(settings["inner_cone_angle"], 26.0)
        self.assertEqual(settings["cone_semantics"]["unreal_inner_half_angle_degrees"], 26.0)
        self.assertEqual(settings["cone_semantics"]["inner_full_cone_fov_degrees"], 52.0)
        self.assertEqual(
            settings["cone_semantics"]["inner_cone_role"],
            "fully-bright-core-boundary")
        self.assertEqual(
            settings["cone_semantics"]["outer_cone_role"],
            "outer-support-cutoff")
        self.assertEqual(settings["cone_semantics"]["unreal_outer_half_angle_degrees"], 30.0)
        self.assertEqual(settings["cone_semantics"]["outer_full_cone_fov_degrees"], 60.0)
        self.assertLessEqual(settings["inner_cone_angle"], settings["outer_cone_angle"])

    def test_strict_60_degree_profiles_share_large_bright_core(self):
        document = orbit_collection.flashlight_profiles.load_profile_document(
            orbit_collection.flashlight_profiles.DEFAULT_PROFILE_FILE)
        production = orbit_collection.flashlight_profiles.normalize_profile(
            "clid_collection_60_full", document["profiles"]["clid_collection_60_full"])
        self.assertEqual(production["inner_cone_angle"], 26.0)
        self.assertEqual(production["outer_cone_angle"], 30.0)
        self.assertIn("52 degree", production["description"])
        profile_names = (
            "clid_planar_calibration_60_full",
            "realistic_live_flashlight",
            "realistic_live_flashlight_2x",
        )

        for profile_name in profile_names:
            with self.subTest(profile_name=profile_name):
                profile = orbit_collection.flashlight_profiles.normalize_profile(
                    profile_name, document["profiles"][profile_name])
                self.assertEqual(profile["inner_cone_angle"], 29.0)
                self.assertEqual(profile["outer_cone_angle"], 30.0)
                description = profile["description"]
                self.assertIn("58 degree", description)
                self.assertIn("60 degree", description)

    def test_1282x888_camera_reports_inner_bright_core_and_outer_support_coverage(self):
        args = orbit_collection.parse_args([
            "--width", "1282",
            "--height", "888",
            "--camera-hfov", "63",
            "--camera-vfov", "46",
        ])
        coverage = orbit_collection.flashlight_profiles.get_camera_light_coverage(
            args.camera_model, args)
        inner = coverage["inner_cone_bright_core"]
        outer = coverage["outer_cone_support"]

        self.assertEqual((args.width, args.height), (1282, 888))
        self.assertAlmostEqual(
            args.camera_model["effective_vfov_degrees"], 45.9992718092, delta=1.0e-9)
        self.assertEqual(coverage["cone_angle_semantics"], "unreal-half-angles")
        self.assertEqual(inner["half_angle_degrees"], 26.0)
        self.assertEqual(inner["full_cone_fov_degrees"], 52.0)
        self.assertAlmostEqual(
            inner["projected_frame_width_fraction"], 0.7959072475, delta=1.0e-9)
        self.assertEqual(inner["projected_frame_height_fraction"], 1.0)
        self.assertAlmostEqual(
            inner["projected_rectangular_frame_area_fraction"], 0.6787856872,
            delta=1.0e-9)
        self.assertEqual(outer["half_angle_degrees"], 30.0)
        self.assertEqual(outer["full_cone_fov_degrees"], 60.0)
        self.assertAlmostEqual(
            outer["projected_frame_width_fraction"], 0.9421500108, delta=1.0e-9)
        self.assertEqual(outer["projected_frame_height_fraction"], 1.0)
        self.assertAlmostEqual(
            outer["projected_rectangular_frame_area_fraction"], 0.8485486191,
            delta=1.0e-9)

    def test_orbit_calibrated_spec_and_render_model_are_equivalent(self):
        args = orbit_collection.parse_args([])
        spec = make_orbit_spec()
        spec.pop("fov_degrees")
        spec["camera_hfov"] = 63.0
        spec["camera_vfov"] = 46.0
        spec["image_size"] = {"width": 1280, "height": 887}
        model = orbit_collection.get_render_camera_model(args=args, orbit_spec=spec)
        viewport_desc = orbit_collection.make_viewport_desc(
            location={"X": 0.0, "Y": 0.0, "Z": 0.0},
            rotation={"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
            width=model["width"],
            height=model["height"],
            camera_model=model)

        self.assertEqual(viewport_desc["fov_x_degrees"], model["effective_hfov_degrees"])
        self.assertEqual(viewport_desc["fov_y_degrees"], model["effective_vfov_degrees"])
        self.assertEqual(viewport_desc["aspect_ratio"], model["effective_aspect_ratio"])

    def test_setting_metadata_records_camera_cone_coverage_and_analytic_state(self):
        args = orbit_collection.parse_args([])
        flashlight_settings = orbit_collection.flashlight_profiles.get_resolved_flashlight_settings(args)
        with tempfile.TemporaryDirectory() as tmpdir:
            metadata_file = orbit_collection.write_setting_metadata(
                setting_dir=tmpdir,
                setting=make_light_settings()[0],
                scene_lights_enabled=True,
                scene_light_state={},
                disable_auto_exposure=True,
                disable_render_history=True,
                component_descs=[],
                flashlight_settings=flashlight_settings,
                camera_model=args.camera_model,
                render_dimensions={"width": args.width, "height": args.height, "fps": 24.0, "frame_count": 24},
                orbit_provenance={"map": "test", "orbit_spec_file": "/tmp/orbit.json"})
            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = json.load(f)

        self.assertEqual(metadata["camera"]["requested_hfov_degrees"], 63.0)
        self.assertEqual(metadata["camera"]["requested_vfov_degrees"], 46.0)
        self.assertFalse(metadata["camera"]["readback"]["runtime_readback_performed"])
        self.assertEqual(metadata["camera_light_coverage"]["outer_full_cone_fov_degrees"], 60.0)
        self.assertEqual(
            metadata["camera_light_coverage"]["inner_full_cone_fov_degrees"], 52.0)
        self.assertAlmostEqual(
            metadata["camera_light_coverage"]["inner_cone_bright_core"]
            ["projected_rectangular_frame_area_fraction"],
            0.6786609933)
        self.assertFalse(metadata["camera_light_coverage"]["diagonal_corners_reached"])
        self.assertEqual(metadata["render"]["width"], 1280)

    def test_viewport_runtime_readback_records_optics_cone_and_colocated_transforms(self):
        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280,
            height=887,
            camera_hfov=63.0,
            camera_vfov=46.0,
            width_constrained=True,
            height_constrained=True)

        class Actor:
            def K2_GetActorLocation(self):
                return {"X": 1.0, "Y": 2.0, "Z": 3.0}

            def K2_GetActorRotation(self):
                return {"Pitch": 4.0, "Yaw": 5.0, "Roll": 6.0}

        class CameraManager:
            def GetCameraLocation(self):
                return {"X": 1.0, "Y": 2.0, "Z": 3.0}

            def GetCameraRotation(self):
                return {"Pitch": 4.0, "Yaw": 5.0, "Roll": 6.0}

        class Controller:
            def get_property_value(self, property_name, as_unreal_object=None, as_value=None):
                if property_name == "PlayerCameraManager":
                    self.assert_materialization_args = (as_unreal_object, as_value)
                    return CameraManager()
                if property_name == "PlayerCameraManager.ViewTarget.POV" and as_value:
                    return {
                        "FOV": model["effective_hfov_degrees"],
                        "AspectRatio": model["effective_aspect_ratio"],
                        "bConstrainAspectRatio": True,
                    }
                values = {
                    "PlayerCameraManager.ViewTarget.POV.FOV": model["effective_hfov_degrees"],
                    "PlayerCameraManager.ViewTarget.POV.AspectRatio": model["effective_aspect_ratio"],
                    "PlayerCameraManager.ViewTarget.POV.bConstrainAspectRatio": True,
                }
                if property_name not in values:
                    raise AttributeError(property_name)
                return values[property_name]

        class Spot:
            InnerConeAngle = 29.0
            OuterConeAngle = 30.0

        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="viewport",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=Spot(),
            light_actor=Actor(),
            requested_camera_transform={
                "location": {"X": 1.0, "Y": 2.0, "Z": 3.0},
                "rotation": {"Pitch": 4.0, "Yaw": 5.0, "Roll": 6.0}},
            viewport_player_controller=Controller(),
            requested_outer_half_angle_degrees=30.0,
            requested_inner_half_angle_degrees=29.0)

        self.assertEqual(readback["camera"]["horizontal_fov_degrees"]["verdict"], "pass")
        self.assertEqual(readback["camera"]["aspect_ratio"]["verdict"], "pass")
        self.assertEqual(readback["camera"]["constrained_aspect"]["verdict"], "pass")
        self.assertEqual(readback["spotlight_cone"]["actual_outer_half_angle_degrees"], 30.0)
        self.assertEqual(readback["spotlight_cone"]["actual_outer_full_angle_degrees"], 60.0)
        self.assertEqual(readback["spotlight_cone"]["actual_inner_half_angle_degrees"], 29.0)
        self.assertEqual(readback["spotlight_cone"]["inner_verdict"], "pass")
        self.assertEqual(
            readback["camera_to_light_transform_delta"]["colocation_verdict"], "pass")
        self.assertEqual(
            readback["camera_to_light_transform_delta"]["translation_distance_unreal_units"], 0.0)

    def test_viewport_runtime_readback_does_not_treat_default_fov_as_actual(self):
        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280,
            height=887,
            camera_hfov=63.0,
            camera_vfov=46.0,
            width_constrained=True,
            height_constrained=True)

        class CameraManager:
            DefaultFOV = 63.0

        class Controller:
            def get_property_value(self, property_name, as_unreal_object=None, as_value=None):
                if property_name == "PlayerCameraManager":
                    return CameraManager()
                raise AttributeError(property_name)

        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="viewport",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=None,
            light_actor=None,
            requested_camera_transform=None,
            viewport_player_controller=Controller(),
            requested_outer_half_angle_degrees=30.0)

        self.assertIsNone(readback["camera"]["horizontal_fov_degrees"]["actual_readback"])
        self.assertEqual(readback["camera"]["horizontal_fov_degrees"]["verdict"], "unverified")

    def test_viewport_readback_never_resolves_camera_manager_as_an_attribute(self):
        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280, height=887, camera_hfov=63.0, camera_vfov=46.0,
            width_constrained=True, height_constrained=True)

        class CameraManager:
            def GetFOVAngle(self):
                return 63.0

        class Controller:
            def __init__(self):
                self.events = []

            def __getattribute__(self, name):
                if name == "PlayerCameraManager":
                    object.__getattribute__(self, "events").append("unsafe-attribute-resolution")
                    raise AssertionError("packaged static-class lookup crash")
                return object.__getattribute__(self, name)

            def get_property_value(self, property_name, as_unreal_object=None, as_value=None):
                self.events.append((property_name, as_unreal_object, as_value))
                if property_name == "PlayerCameraManager":
                    if as_unreal_object != "APlayerCameraManager":
                        raise AssertionError("untyped manager materialization")
                    return CameraManager()
                if property_name == "PlayerCameraManager.ViewTarget.POV" and as_value:
                    return {"AspectRatio": model["effective_aspect_ratio"]}
                raise AttributeError(property_name)

        controller = Controller()
        orbit_collection.collect_runtime_optics_readback(
            capture_path="viewport",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=None,
            light_actor=None,
            requested_camera_transform=None,
            viewport_player_controller=controller,
            requested_outer_half_angle_degrees=30.0)

        self.assertNotIn("unsafe-attribute-resolution", controller.events)
        self.assertEqual(controller.events[0],
                         ("PlayerCameraManager", "APlayerCameraManager", None))

    def test_viewport_readback_remains_unverified_when_typed_manager_is_unavailable(self):
        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280, height=887, camera_hfov=63.0, camera_vfov=46.0,
            width_constrained=True, height_constrained=True)

        class Controller:
            def __getattribute__(self, name):
                if name == "PlayerCameraManager":
                    raise AssertionError("unsafe camera-manager attribute resolution")
                return object.__getattribute__(self, name)

            def get_property_value(self, property_name, as_unreal_object=None, as_value=None):
                raise AttributeError(property_name)

        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="viewport",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=None,
            light_actor=None,
            requested_camera_transform=None,
            viewport_player_controller=Controller(),
            requested_outer_half_angle_degrees=30.0)

        self.assertEqual(readback["camera"]["horizontal_fov_degrees"]["verdict"], "unverified")
        self.assertIsNone(readback["camera"]["horizontal_fov_degrees"]["actual_readback"])
        self.assertEqual(readback["camera_to_light_transform_delta"]["colocation_verdict"], "unverified")

    def test_scene_capture_runtime_readback_records_fov_dimensions_and_tolerance_failure(self):
        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280,
            height=887,
            camera_hfov=63.0,
            camera_vfov=46.0,
            width_constrained=True,
            height_constrained=True)

        class CameraComponent:
            Width = 1280
            Height = 887
            FOVAngle = model["effective_hfov_degrees"]

        class CameraActor:
            def K2_GetActorLocation(self):
                return {"X": 0.0, "Y": 0.0, "Z": 0.0}

            def K2_GetActorRotation(self):
                return {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0}

        class LightActor(CameraActor):
            def K2_GetActorRotation(self):
                return {"Pitch": 0.0, "Yaw": 0.01, "Roll": 0.0}

        class Spot:
            OuterConeAngle = 30.0

        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="scene-capture",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=Spot(),
            light_actor=LightActor(),
            requested_camera_transform={
                "location": {"X": 0.0, "Y": 0.0, "Z": 0.0},
                "rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0}},
            scene_capture_component=CameraComponent(),
            scene_camera_actor=CameraActor(),
            requested_outer_half_angle_degrees=30.0)

        self.assertEqual(readback["camera"]["horizontal_fov_degrees"]["verdict"], "pass")
        self.assertEqual(readback["camera"]["dimensions"]["width"]["verdict"], "pass")
        self.assertEqual(readback["camera"]["dimensions"]["height"]["verdict"], "pass")
        self.assertEqual(readback["camera_to_light_transform_delta"]["translation_verdict"], "pass")
        self.assertEqual(readback["camera_to_light_transform_delta"]["rotation_verdict"], "fail")
        self.assertAlmostEqual(
            readback["camera_to_light_transform_delta"]["wrapped_euler_component_norm_degrees"], 0.01)

    def test_runtime_readback_marks_unexposed_properties_unverified(self):
        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280,
            height=887,
            camera_hfov=63.0,
            camera_vfov=46.0,
            width_constrained=True,
            height_constrained=True)

        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="scene-capture",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=object(),
            light_actor=object(),
            requested_camera_transform=None,
            scene_capture_component=object(),
            scene_camera_actor=object(),
            requested_outer_half_angle_degrees=30.0)

        self.assertEqual(readback["camera"]["horizontal_fov_degrees"]["verdict"], "unverified")
        self.assertEqual(readback["spotlight_cone"]["verdict"], "unverified")
        self.assertEqual(
            readback["camera_to_light_transform_delta"]["colocation_verdict"], "unverified")

    def test_typed_proxy_optics_and_isolation_readbacks_are_descriptor_declared(self):
        class TypedProxy(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self, values):
                self.values = values
                self.calls = []
                self.derived_state = {
                    "unqualified_function_descs": {name: object() for name in values},
                    "qualified_function_descs": {},
                }

            def call(self, function_name, args=None, as_value=False, **kwargs):
                self.calls.append((function_name, args, kwargs))
                return self.values[function_name]

        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280, height=887, camera_hfov=63.0, camera_vfov=46.0,
            width_constrained=True, height_constrained=True)
        component = TypedProxy({
            "ConfigureCLIDIsolation": None,
            "GetRuntimeAlwaysPersistRenderingState": False,
            "GetRuntimeCameraCutThisFrame": True,
            "GetRuntimeDynamicGlobalIlluminationDisabled": True,
            "GetRuntimeReflectionDisabled": True,
            "GetRuntimeCLIDIsolationShowFlagsConfigured": True,
            "GetRuntimeFOVAngle": model["effective_hfov_degrees"],
            "GetRuntimeWidth": 1280,
            "GetRuntimeHeight": 887,
        })
        api = TypedProxy({
            "GetSpotLightInnerConeAngle": 29.0,
            "GetSpotLightOuterConeAngle": 30.0})
        spotlight = TypedProxy({})

        isolation = orbit_collection.configure_deterministic_capture_component(component)
        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="scene-capture",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=spotlight,
            light_actor=None,
            requested_camera_transform=None,
            scene_capture_component=component,
            scene_camera_actor=None,
            runtime_readback_api=api,
            requested_outer_half_angle_degrees=30.0,
            requested_inner_half_angle_degrees=29.0)

        self.assertTrue(isolation["typed_configuration_applied"])
        self.assertTrue(isolation["always_persist_rendering_state_disabled"])
        self.assertTrue(isolation["show_flags_configured"])
        self.assertEqual(readback["camera"]["horizontal_fov_degrees"]["verdict"], "pass")
        self.assertEqual(readback["camera"]["dimensions"]["width"]["verdict"], "pass")
        self.assertEqual(readback["spotlight_cone"]["verdict"], "pass")
        self.assertFalse(any(call[0] in {"FOVAngle", "Width", "Height"} for call in component.calls))

    def test_square_pixel_1920x1280_runtime_readback_uses_resolved_requested_aspect(self):
        model = orbit_collection.camera_calibration.resolve_square_pixel_horizontal_fov_model(
            width=1920, height=1280, horizontal_fov_degrees=63.0)

        class Component:
            def GetRuntimeFOVAngle(self):
                return model["effective_hfov_degrees"]

            def GetRuntimeWidth(self):
                return 1920

            def GetRuntimeHeight(self):
                return 1280

        class Spot:
            OuterConeAngle = 30.0

        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="scene-capture",
            camera_model=model,
            width=1920,
            height=1280,
            spotlight_component=Spot(),
            light_actor=None,
            requested_camera_transform=None,
            scene_capture_component=Component(),
            scene_camera_actor=None,
            requested_outer_half_angle_degrees=30.0)

        aspect = readback["camera"]["aspect_ratio"]
        self.assertEqual(aspect["requested"], 1.5)
        self.assertEqual(aspect["effective_analytic"], 1.5)
        self.assertEqual(aspect["actual_readback"], 1.5)
        self.assertEqual(aspect["verdict"], "pass")
        vertical = readback["camera"]["effective_vertical_fov_degrees"]
        self.assertIsNone(vertical["requested"])
        self.assertEqual(vertical["verdict"], "pass")

    def test_typed_spotlight_readbacks_pass_reflected_inputs_in_args(self):
        class SignatureFaithfulProxy(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self):
                self.calls = []
                self.derived_state = {
                    "unqualified_function_descs": {
                        "GetSpotLightOuterConeAngle": object(),
                        "GetSpotLightIntensity": object(),
                    },
                    "qualified_function_descs": {},
                }

            def call(self, function_name, args=None, as_value=False, as_dict=False):
                self.calls.append((function_name, args, as_value, as_dict))
                return {
                    "GetSpotLightOuterConeAngle": 30.0,
                    "GetSpotLightIntensity": 30000.0,
                }[function_name]

        proxy = SignatureFaithfulProxy()
        spotlight = object()

        cone = orbit_collection.read_runtime_method(
            proxy,
            ("GetSpotLightOuterConeAngle",),
            SpotLightComponent=spotlight)
        intensity = orbit_collection.read_runtime_method(
            proxy,
            ("GetSpotLightIntensity",),
            SpotLightComponent=spotlight)

        self.assertEqual(cone["actual"], 30.0)
        self.assertEqual(intensity["actual"], 30000.0)
        self.assertEqual(
            proxy.calls,
            [
                ("GetSpotLightOuterConeAngle", {"SpotLightComponent": spotlight}, True, False),
                ("GetSpotLightIntensity", {"SpotLightComponent": spotlight}, True, False),
            ])

    def test_planar_leakage_sequence_is_on_then_two_post_on_off_frames(self):
        class Api:
            def GetSpotLightIntensity(self, SpotLightComponent):
                return SpotLightComponent.intensity

            def GetSpotLightOuterConeAngle(self, SpotLightComponent):
                return 30.0

        class Game:
            def get_unreal_object(self, uclass):
                self.requested_uclass = uclass
                return Api()

        class Spot:
            def SetIntensity(self, NewIntensity):
                self.intensity = NewIntensity

            def SetVisibility(self, bNewVisibility, bPropagateToChildren):
                self.visible = bNewVisibility

        instance = FakeInstance()
        spot = Spot()
        values = iter((255, 4, 1))
        original_capture = orbit_collection.capture_orbit_frame
        original_visualize = orbit_collection.visualize_rgb
        def fake_capture(**kwargs):
            orbit_collection.set_light_enabled(spot, kwargs["command"])
            return {"rgb": np.full((2, 2, 3), next(values), dtype=np.uint8)}
        orbit_collection.capture_orbit_frame = fake_capture
        orbit_collection.visualize_rgb = lambda data, capture_profile: data
        try:
            result = orbit_collection.capture_on_off_off_leakage_sequence(
                instance=instance,
                game=Game(),
                camera_sensor=object(),
                camera_components=[],
                component_descs=[{"name": "rgb", "component": object()}],
                viewport_desc={},
                width=2,
                height=2,
                flashlight=object(),
                spot_light_component=spot,
                on_command=orbit_collection.LightCommand(True, 250.0, 0.0, 0.0),
                disable_render_history=True)
        finally:
            orbit_collection.capture_orbit_frame = original_capture
            orbit_collection.visualize_rgb = original_visualize

        self.assertEqual([state["state"] for state in result["states"]], [
            "on", "first_off", "second_off"])
        self.assertEqual([state["requested_enabled"] for state in result["states"]], [
            True, False, False])
        self.assertEqual([state["rgb_mean"] for state in result["states"]], [255.0, 4.0, 1.0])

    def test_lower_intensity_planar_profile_preserves_strict_sixty_degree_cone(self):
        args = orbit_collection.parse_args([
            "--flashlight-profile", "clid_planar_calibration_60_full"])

        self.assertEqual(args.intensity, 250.0)
        self.assertEqual(args.outer_cone_angle, 30.0)
        settings = orbit_collection.flashlight_profiles.get_resolved_flashlight_settings(args)
        self.assertEqual(settings["cone_semantics"]["outer_full_cone_fov_degrees"], 60.0)

    def test_planar_target_attenuation_reaches_required_off_axis_slant_range(self):
        valid_args = orbit_collection.parse_args([
            "--width", "1280", "--height", "887",
            "--camera-hfov", "63", "--camera-vfov", "46",
            "--flashlight-profile", "clid_planar_calibration_60_full",
            "--outer-cone-angle", "30", "--attenuation-radius", "650",
            "--planar-target-distance-cm", "500", "--planar-calibration-target",
        ])
        self.assertEqual(valid_args.attenuation_radius, 650.0)

        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "2"):
                orbit_collection.parse_args([
                    "--width", "1280", "--height", "887",
                    "--camera-hfov", "63", "--camera-vfov", "46",
                    "--flashlight-profile", "clid_planar_calibration_60_full",
                    "--outer-cone-angle", "30", "--attenuation-radius", "550",
                    "--planar-target-distance-cm", "500", "--planar-calibration-target",
                ])

    def test_planar_target_interface_spawns_perpendicular_source_clean_plane(self):
        args = orbit_collection.parse_args([
            "--width", "1280", "--height", "887",
            "--camera-hfov", "63", "--camera-vfov", "46",
            "--flashlight-profile", "clid_planar_calibration_60_full",
            "--outer-cone-angle", "30", "--planar-calibration-target",
        ])

        class Component(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self):
                self.derived_state = {
                    "unqualified_function_descs": {
                        name: object() for name in (
                            "SetCastShadow", "SetCollisionEnabled", "GetMaterial")
                    },
                    "qualified_function_descs": {},
                }
                self.calls = []
                self.mesh = None
                self.material = None

            def SetMobility(self, **kwargs):
                self.calls.append(("SetMobility", kwargs))

            def SetStaticMesh(self, **kwargs):
                self.calls.append(("SetStaticMesh", kwargs))
                self.mesh = kwargs["NewMesh"]

            def SetMaterial(self, **kwargs):
                self.calls.append(("SetMaterial", kwargs))
                self.material = kwargs["Material"]

            def get_property_value(self, property_name, as_handle=False, **kwargs):
                self.calls.append(("get_property_value", {
                    "property_name": property_name, "as_handle": as_handle}))
                if property_name != "StaticMesh" or not as_handle:
                    raise AssertionError("proxy-faithful StaticMesh handle read required")
                return self.mesh

            def call(self, function_name, args=None, **kwargs):
                modeled_signatures = {
                    "SetCastShadow": {"NewCastShadow"},
                    "SetCollisionEnabled": {"NewType"},
                    "GetMaterial": {"ElementIndex"},
                }
                supplied_names = set(args or {})
                unexpected_names = supplied_names - modeled_signatures[function_name]
                if unexpected_names:
                    raise AssertionError(
                        f"native reflected argument assertion: {sorted(unexpected_names)}")
                self.calls.append((function_name, args or {}))
                if function_name == "GetMaterial":
                    if not kwargs.get("as_handle"):
                        raise AssertionError("proxy-faithful material handle read required")
                    return self.material

        class Actor(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self, location, rotation):
                self.derived_state = {
                    "unqualified_function_descs": {
                        name: object() for name in (
                            "K2_GetActorLocation", "K2_GetActorRotation",
                            "GetActorScale3D")
                    },
                    "qualified_function_descs": {},
                }
                self.location = location
                self.rotation = rotation
                self.scale = None

            def SetActorScale3D(self, NewScale3D):
                self.scale = NewScale3D

            def call(self, function_name, args=None, as_value=False, **kwargs):
                if args:
                    raise AssertionError("target transform getters take no arguments")
                if not as_value:
                    raise AssertionError("target transform getters require value readback")
                return {
                    "K2_GetActorLocation": self.location,
                    "K2_GetActorRotation": self.rotation,
                    "GetActorScale3D": self.scale,
                }[function_name]

        class UnrealService:
            def __init__(self):
                self.actor = None
                self.component = Component()
                self.spawn_kwargs = None
                self.stable_name = None

            def spawn_actor(self, **kwargs):
                self.spawn_kwargs = kwargs
                self.actor = Actor(kwargs["location"], kwargs["rotation"])
                return self.actor

            def set_stable_name_for_actor(self, actor, stable_name):
                self.stable_name = stable_name

            def load_object(self, uclass, name):
                return {
                    orbit_collection.PLANAR_CALIBRATION_TARGET_MESH: 101,
                    orbit_collection.PLANAR_CALIBRATION_TARGET_MATERIAL: 202,
                }[name]

            def get_component_by_class(self, actor, uclass):
                return self.component

        class Game:
            def __init__(self):
                self.unreal_service = UnrealService()

        game = Game()
        actor, metadata = orbit_collection.spawn_planar_calibration_target(
            game=game,
            camera_location={"X": 0.0, "Y": 0.0, "Z": 10000.0},
            camera_rotation={"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
            args=args)

        self.assertIs(actor, game.unreal_service.actor)
        self.assertEqual(game.unreal_service.spawn_kwargs["location"],
                         {"X": 500.5, "Y": 0.0, "Z": 10000.0})
        self.assertEqual(actor.scale, {"X": 0.01, "Y": 10.0, "Z": 10.0})
        self.assertIn(("SetCastShadow", {"NewCastShadow": False}),
                      game.unreal_service.component.calls)
        self.assertNotIn(("SetCastShadow", {"bNewValue": False}),
                         game.unreal_service.component.calls)
        self.assertEqual(metadata["camera_to_plane_distance_cm"], 500.0)
        self.assertTrue(metadata["runtime_realization"]["verified"])
        self.assertEqual(
            metadata["runtime_realization"]["mesh"]["source"], "StaticMesh")
        self.assertEqual(
            metadata["runtime_realization"]["material"]["source"], "GetMaterial")
        self.assertEqual(
            metadata["runtime_realization"]["actor_scale"]["actual"],
            {"X": 0.01, "Y": 10.0, "Z": 10.0})
        self.assertTrue(metadata["camera_pose_is_stable"])
        self.assertIn("no .umap", metadata["asset_policy"])
        self.assertEqual(metadata["capture_encoding"], "rendered RGB, not Bayer sensor raw")

    def test_run_parse_args_defaults_scene_light_intensity_scale(self):
        args = flashlight_run.parse_args([])

        self.assertEqual(args.scene_light_intensity_scale, 1.0)
        self.assertEqual(args.live_lighting_mode, "default")
        self.assertEqual(args.startup_warmup_seconds, 0.0)
        self.assertEqual(args.flashlight_profile, "clid_collection_60_full")
        self.assertEqual(args.intensity, 1500.0)
        self.assertEqual(args.indirect_lighting_intensity, 0.25)
        self.assertEqual(args.inner_cone_angle, 26.0)
        self.assertAlmostEqual(args.outer_cone_angle, 30.0)
        self.assertEqual(args.source_radius, 2.0)
        self.assertEqual(args.soft_source_radius, 12.0)
        self.assertTrue(args.cast_shadows)
        self.assertTrue(args.cast_dynamic_shadows)
        self.assertTrue(args.contact_shadows)
        self.assertFalse(args.use_inverse_squared_falloff)
        self.assertEqual(args.contact_shadow_length, 0.25)
        self.assertTrue(args.disable_auto_exposure)
        self.assertEqual(args.intensity_down_key, "Gamepad_LeftTriggerAxis")
        self.assertEqual(args.intensity_up_key, "Gamepad_RightTriggerAxis")
        self.assertEqual(args.intensity_adjust_rate, 1500.0)

    def test_live_camera_accepts_collection_calibrated_63x46_dimensions(self):
        args = flashlight_run.parse_args([
            "--resx", "1280",
            "--resy", "887",
            "--camera-hfov", "63",
            "--camera-vfov", "46",
        ])

        self.assertEqual((args.resx, args.resy), (1280, 887))
        self.assertEqual((args.camera_hfov, args.camera_vfov), (63.0, 46.0))
        self.assertTrue(args.disable_auto_exposure)
        self.assertEqual(args.outer_cone_angle, 30.0)
        self.assertEqual(args.intensity_min, 0.0)
        self.assertEqual(args.intensity_max, 15000.0)
        self.assertEqual(args.intensity_trigger_deadzone, flashlight_run.DEFAULT_INTENSITY_TRIGGER_DEADZONE)

    def test_live_camera_rejects_dimensions_outside_shared_optical_tolerance(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                flashlight_run.parse_args([
                    "--resx", "1280",
                    "--resy", "884",
                    "--camera-hfov", "63",
                    "--camera-vfov", "46",
                ])

    def test_live_camera_legacy_and_partial_overrides_remain_supported(self):
        legacy = flashlight_run.parse_args([])
        partial = flashlight_run.parse_args(["--resx", "640", "--resy", "480"])

        self.assertIsNone(legacy.camera_hfov)
        self.assertIsNone(legacy.camera_vfov)
        self.assertEqual((partial.resx, partial.resy), (640, 480))
        self.assertIsNone(partial.camera_hfov)
        self.assertIsNone(partial.camera_vfov)

    def test_run_realistic_live_mode_defaults_startup_warmup(self):
        args = flashlight_run.parse_args(["--live-lighting-mode", "realistic"])

        self.assertEqual(args.live_lighting_mode, "realistic")
        self.assertEqual(args.startup_warmup_seconds, flashlight_run.DEFAULT_REALISTIC_LIVE_WARMUP_SECONDS)
        self.assertFalse(args.disable_hardware_ray_tracing)
        self.assertTrue(flashlight_run.should_request_hardware_ray_tracing(args))

    def test_run_realistic_live_mode_can_disable_hardware_ray_tracing(self):
        args = flashlight_run.parse_args([
            "--live-lighting-mode", "realistic",
            "--disable-hardware-ray-tracing",
        ])

        self.assertTrue(args.disable_hardware_ray_tracing)
        self.assertFalse(flashlight_run.should_request_hardware_ray_tracing(args))

    def test_run_default_live_mode_does_not_request_hardware_ray_tracing(self):
        args = flashlight_run.parse_args([])

        self.assertFalse(flashlight_run.should_request_hardware_ray_tracing(args))

    def test_run_startup_warmup_override_is_respected(self):
        args = flashlight_run.parse_args([
            "--live-lighting-mode", "realistic",
            "--startup-warmup-seconds", "1.25",
        ])

        self.assertEqual(args.startup_warmup_seconds, 1.25)

    def test_flashlight_profile_cli_values_override_profile_defaults(self):
        for module in (orbit_collection, flashlight_run):
            with self.subTest(module=module.__name__):
                args = module.parse_args([
                    "--flashlight-profile", "soft_flood_validation",
                    "--intensity", "800",
                    "--outer-cone-angle", "42",
                    "--enable-flashlight-inverse-square",
                    "--disable-flashlight-contact-shadows",
                ])

                self.assertEqual(args.flashlight_profile, "soft_flood_validation")
                self.assertEqual(args.intensity, 800.0)
                self.assertEqual(args.outer_cone_angle, 42.0)
                self.assertEqual(args.inner_cone_angle, 2.0)
                self.assertTrue(args.use_inverse_squared_falloff)
                self.assertFalse(args.contact_shadows)

    def test_realistic_live_flashlight_profile_enables_inverse_square(self):
        args = flashlight_run.parse_args(["--flashlight-profile", "realistic_live_flashlight"])

        self.assertEqual(args.flashlight_profile, "realistic_live_flashlight")
        self.assertEqual(args.intensity, 800.0)
        self.assertEqual(args.indirect_lighting_intensity, 0.35)
        self.assertTrue(args.use_inverse_squared_falloff)
        self.assertTrue(args.cast_shadows)
        self.assertTrue(args.cast_dynamic_shadows)
        self.assertTrue(args.contact_shadows)

    def test_explicit_named_legacy_profile_preserves_its_own_cone_contract(self):
        for module in (flashlight_run, orbit_collection):
            with self.subTest(module=module.__name__):
                args = module.parse_args(["--flashlight-profile", "high_contrast_spot"])

                self.assertEqual(args.flashlight_profile, "high_contrast_spot")
                self.assertEqual(args.outer_cone_angle, 27.0)
                self.assertEqual(
                    module.flashlight_profiles.get_resolved_flashlight_settings(args)[
                        "cone_semantics"]["outer_full_cone_fov_degrees"],
                    54.0)

    def test_flashlight_profile_rejects_unknown_profile(self):
        for module in (orbit_collection, flashlight_run):
            with self.subTest(module=module.__name__):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        module.parse_args(["--flashlight-profile", "missing"])

    def test_spot_light_shape_controls_use_available_methods(self):
        component = FakeLightComponent()
        args = orbit_collection.parse_args(["--source-radius", "14", "--soft-source-radius", "90"])

        state = orbit_collection.apply_spot_light_shape_controls(
            spot_light_component=component,
            args=args)

        self.assertEqual(state, {
            "source_radius_set": True,
            "soft_source_radius_set": True,
        })
        self.assertEqual(component.source_radius, 14.0)
        self.assertEqual(component.soft_source_radius, 90.0)

    def test_spot_light_shadow_controls_use_available_methods(self):
        component = FakeLightComponent()
        args = orbit_collection.parse_args([
            "--disable-flashlight-shadows",
            "--enable-flashlight-dynamic-shadows",
            "--enable-flashlight-contact-shadows",
            "--contact-shadow-length", "0.4",
        ])

        state = orbit_collection.flashlight_profiles.apply_spot_light_shadow_controls(
            spot_light_component=component,
            args=args)

        self.assertEqual(state, {
            "cast_shadows_set": True,
            "cast_dynamic_shadows_set": True,
            "contact_shadows_set": True,
            "contact_shadow_length_set": True,
        })
        self.assertFalse(component.cast_shadows)
        self.assertTrue(component.cast_dynamic_shadows)
        self.assertTrue(component.contact_shadows)
        self.assertEqual(component.contact_shadow_length, 0.4)

    def test_spot_light_shadow_controls_skip_contact_call_when_disabled(self):
        component = FakeLightComponent()
        args = orbit_collection.parse_args(["--disable-flashlight-contact-shadows"])

        state = orbit_collection.flashlight_profiles.apply_spot_light_shadow_controls(
            spot_light_component=component,
            args=args)

        self.assertTrue(state["contact_shadows_set"])
        self.assertFalse(state["contact_shadow_length_set"])
        self.assertFalse(component.contact_shadows)
        self.assertIsNone(component.contact_shadow_length)

    def test_spot_light_inverse_square_controls_use_available_method(self):
        component = FakeLightComponent()
        args = flashlight_run.parse_args(["--enable-flashlight-inverse-square"])

        state = flashlight_run.flashlight_profiles.apply_spot_light_inverse_square_controls(
            spot_light_component=component,
            args=args)

        self.assertEqual(state, {
            "requested": True,
            "method_set": True,
            "property_set": False,
            "applied": True,
        })
        self.assertTrue(component.use_inverse_squared_falloff)

    def test_physical_beacon_declares_units_and_disables_fog_veil(self):
        class PhysicalLight(FakeLightComponent):
            def SetIntensityUnits(self, NewIntensityUnits):
                self.units = NewIntensityUnits

            def SetVolumetricScatteringIntensity(self, NewIntensity):
                self.scattering = NewIntensity

        args = flashlight_run.parse_args(["--flashlight-profile", "beacon_physical_60"])
        component = PhysicalLight()
        state = flashlight_run.flashlight_profiles.apply_spot_light_inverse_square_controls(component, args)
        self.assertTrue(state["applied"])
        self.assertEqual(component.units, "Candelas")
        self.assertEqual(component.scattering, 0.)
        self.assertEqual(args.outer_cone_angle, 30.)
        self.assertEqual(args.inner_cone_angle, 26.)

    def test_physical_beacon_fails_if_runtime_cannot_set_units(self):
        args = flashlight_run.parse_args(["--flashlight-profile", "beacon_physical_60"])
        with self.assertRaisesRegex(RuntimeError, "physical flashlight units"):
            flashlight_run.flashlight_profiles.apply_spot_light_inverse_square_controls(FakeLightComponent(), args)

    def test_physical_beacon_does_not_unlock_manual_raw_exposure(self):
        args = flashlight_run.parse_args(["--flashlight-profile", "beacon_physical_60", "--disable-auto-exposure"])
        self.assertEqual(flashlight_run.apply_physical_beacon_exposure(None, None, args), {"applied": False})

    def test_physical_beacon_rejects_nonphysical_falloff_and_invalid_scattering(self):
        for extra in (["--disable-flashlight-inverse-square"],
                      ["--flashlight-volumetric-scattering", "nan"],
                      ["--flashlight-volumetric-scattering", "-1"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                flashlight_run.parse_args(["--flashlight-profile", "beacon_physical_60"] + extra)
            self.assertEqual(caught.exception.code, 2)

    def test_spot_light_inverse_square_controls_fall_back_to_editor_property(self):
        component = FakeEditorPropertyLightComponent()
        args = flashlight_run.parse_args(["--enable-flashlight-inverse-square"])

        state = flashlight_run.flashlight_profiles.apply_spot_light_inverse_square_controls(
            spot_light_component=component,
            args=args)

        self.assertEqual(state, {
            "requested": True,
            "method_set": False,
            "property_set": True,
            "applied": True,
        })
        self.assertTrue(component.properties["UseInverseSquaredFalloff"])

    def test_spot_light_ray_traced_shadow_intent_uses_available_method(self):
        component = FakeLightComponent()

        state = flashlight_run.flashlight_profiles.apply_spot_light_ray_traced_shadow_intent(
            spot_light_component=component,
            requested=True)

        self.assertTrue(state["requested"])
        self.assertTrue(state["method_set"])
        self.assertTrue(state["applied"])
        self.assertEqual(state["candidate_strategy"], "bool_only")
        self.assertTrue(component.cast_raytraced_shadow)

    def test_spot_light_ray_traced_shadow_intent_falls_back_to_editor_property(self):
        component = FakeEditorPropertyLightComponent()

        state = flashlight_run.flashlight_profiles.apply_spot_light_ray_traced_shadow_intent(
            spot_light_component=component,
            requested=True)

        self.assertTrue(state["requested"])
        self.assertFalse(state["method_set"])
        self.assertTrue(state["property_set"])
        self.assertTrue(state["applied"])
        self.assertEqual(state["candidate_strategy"], "bool_only")
        self.assertTrue(component.properties["CastRaytracedShadow"])

    def test_spot_light_ray_traced_shadow_intent_uses_bool_only_method_candidate(self):
        component = FakeStringRejectingRayTracedMethodLightComponent()

        state = flashlight_run.flashlight_profiles.apply_spot_light_ray_traced_shadow_intent(
            spot_light_component=component,
            requested=True)

        self.assertTrue(state["method_set"])
        self.assertTrue(state["applied"])
        self.assertEqual(state["candidate_strategy"], "bool_only")
        self.assertEqual(component.values, [True])
        self.assertTrue(component.cast_raytraced_shadow)

    def test_spot_light_ray_traced_shadow_intent_uses_bool_only_property_candidate(self):
        component = FakeEnumRayTracedPropertyLightComponent()

        state = flashlight_run.flashlight_profiles.apply_spot_light_ray_traced_shadow_intent(
            spot_light_component=component,
            requested=True)

        self.assertFalse(state["method_set"])
        self.assertTrue(state["property_set"])
        self.assertTrue(state["applied"])
        self.assertEqual(state["candidate_strategy"], "bool_only")
        self.assertEqual(component.values, [True])
        self.assertEqual(state["readback_value"], 1)

    def test_spot_light_shape_controls_use_reflected_bnewvalue_argument(self):
        for module in (orbit_collection, flashlight_run):
            with self.subTest(module=module.__name__):
                component = FakeReflectedSourceRadiusLightComponent()
                args = module.parse_args(["--source-radius", "14", "--soft-source-radius", "90"])

                state = module.apply_spot_light_shape_controls(
                    spot_light_component=component,
                    args=args)

                self.assertEqual(state, {
                    "source_radius_set": True,
                    "soft_source_radius_set": True,
                })
                self.assertEqual(component.source_radius_args, [{"bNewValue": 14.0}])
                self.assertEqual(component.soft_source_radius_args, [{"bNewValue": 90.0}])
                self.assertEqual(component.source_radius, 14.0)
                self.assertEqual(component.soft_source_radius, 90.0)

    def test_spot_light_shape_controls_fall_back_to_editor_properties(self):
        component = FakeEditorPropertyLightComponent()
        args = orbit_collection.parse_args(["--source-radius", "6", "--soft-source-radius", "32"])

        state = orbit_collection.apply_spot_light_shape_controls(
            spot_light_component=component,
            args=args)

        self.assertEqual(state, {
            "source_radius_set": True,
            "soft_source_radius_set": True,
        })
        self.assertEqual(component.properties["SourceRadius"], 6.0)
        self.assertEqual(component.properties["SoftSourceRadius"], 32.0)

    def test_spot_light_shape_controls_tolerate_missing_unreal_members(self):
        component = FakeMissingShapeLightComponent()
        args = orbit_collection.parse_args([])

        state = orbit_collection.apply_spot_light_shape_controls(
            spot_light_component=component,
            args=args)

        self.assertEqual(state, {
            "source_radius_set": False,
            "soft_source_radius_set": False,
        })

    def test_spot_light_shape_controls_do_not_report_dynamic_python_attrs_as_unreal_properties(self):
        for module in (orbit_collection, flashlight_run):
            with self.subTest(module=module.__name__):
                component = FakeDynamicMissingShapeLightComponent()
                args = module.parse_args([])

                state = module.apply_spot_light_shape_controls(
                    spot_light_component=component,
                    args=args)

                self.assertEqual(state, {
                    "source_radius_set": False,
                    "soft_source_radius_set": False,
                })
                self.assertFalse(hasattr(component, "SourceRadius"))
                self.assertFalse(hasattr(component, "SoftSourceRadius"))

    def test_scene_light_intensity_scale_allows_zero(self):
        orbit_args = orbit_collection.parse_args(["--scene-light-intensity-scale", "0"])
        run_args = flashlight_run.parse_args(["--scene-light-intensity-scale", "0"])

        self.assertEqual(orbit_args.scene_light_intensity_scale, 0.0)
        self.assertEqual(run_args.scene_light_intensity_scale, 0.0)

    def test_auto_exposure_can_be_explicitly_enabled_or_disabled(self):
        orbit_enabled_args = orbit_collection.parse_args(["--enable-auto-exposure"])
        run_enabled_args = flashlight_run.parse_args(["--enable-auto-exposure"])
        orbit_disabled_args = orbit_collection.parse_args(["--disable-auto-exposure"])
        run_disabled_args = flashlight_run.parse_args(["--disable-auto-exposure"])

        self.assertFalse(orbit_enabled_args.disable_auto_exposure)
        self.assertFalse(run_enabled_args.disable_auto_exposure)
        self.assertTrue(orbit_disabled_args.disable_auto_exposure)
        self.assertTrue(run_disabled_args.disable_auto_exposure)

    def test_render_history_can_be_explicitly_enabled_or_disabled(self):
        enabled_args = orbit_collection.parse_args(["--enable-render-history"])
        disabled_args = orbit_collection.parse_args(["--disable-render-history"])

        self.assertFalse(enabled_args.disable_render_history)
        self.assertTrue(disabled_args.disable_render_history)

    def test_live_startup_warmup_advances_frames_before_control(self):
        instance = FakeInstance()
        current_time = [10.0]
        sleep_durations = []

        def fake_monotonic():
            return current_time[0]

        def fake_sleep(duration):
            sleep_durations.append(duration)
            current_time[0] += duration

        state = flashlight_run.run_live_startup_warmup(
            instance=instance,
            duration_seconds=0.05,
            frame_period_seconds=0.02,
            sleep_fn=fake_sleep,
            monotonic_fn=fake_monotonic)

        self.assertEqual(state["duration_seconds"], 0.05)
        self.assertEqual(state["frames"], 3)
        self.assertEqual(
            instance.events,
            [
                "begin:begin_frame", "end:begin_frame", "single_step:False", "begin:end_frame", "end:end_frame",
                "begin:begin_frame", "end:begin_frame", "single_step:False", "begin:end_frame", "end:end_frame",
                "begin:begin_frame", "end:begin_frame", "single_step:False", "begin:end_frame", "end:end_frame",
            ])
        self.assertEqual(len(sleep_durations), 3)
        self.assertAlmostEqual(sleep_durations[0], 0.02)
        self.assertAlmostEqual(sleep_durations[1], 0.02)
        self.assertAlmostEqual(sleep_durations[2], 0.01)

    def test_live_startup_warmup_zero_duration_does_not_step_frames(self):
        instance = FakeInstance()

        state = flashlight_run.run_live_startup_warmup(
            instance=instance,
            duration_seconds=0.0)

        self.assertEqual(state["frames"], 0)
        self.assertEqual(instance.events, [])

    def test_live_flashlight_intensity_increases_from_right_trigger(self):
        state = flashlight_run.compute_live_flashlight_intensity(
            current_intensity=100.0,
            decrease_axis=0.0,
            increase_axis=1.0,
            delta_seconds=0.5,
            intensity_adjust_rate=40.0,
            intensity_min=0.0,
            intensity_max=150.0,
            trigger_deadzone=0.05)

        self.assertTrue(state["changed"])
        self.assertEqual(state["previous_intensity"], 100.0)
        self.assertEqual(state["intensity"], 120.0)
        self.assertEqual(state["delta"], 20.0)
        self.assertFalse(state["at_max"])

    def test_live_flashlight_intensity_decreases_from_left_trigger_and_clamps(self):
        state = flashlight_run.compute_live_flashlight_intensity(
            current_intensity=10.0,
            decrease_axis=1.0,
            increase_axis=0.0,
            delta_seconds=1.0,
            intensity_adjust_rate=40.0,
            intensity_min=0.0,
            intensity_max=150.0,
            trigger_deadzone=0.05)

        self.assertTrue(state["changed"])
        self.assertEqual(state["intensity"], 0.0)
        self.assertEqual(state["delta"], -10.0)
        self.assertTrue(state["at_min"])

    def test_live_flashlight_trigger_update_applies_existing_component_intensity(self):
        args = flashlight_run.parse_args([
            "--intensity", "100",
            "--intensity-adjust-rate", "40",
            "--intensity-max", "150",
        ])
        player_controller = FakeAnalogPlayerController({
            "Gamepad_LeftTriggerAxis": 0.0,
            "Gamepad_RightTriggerAxis": 1.0,
        })
        component = FakeLightComponent()

        state = flashlight_run.update_live_flashlight_intensity_from_triggers(
            player_controller=player_controller,
            spot_light_component=component,
            current_intensity=100.0,
            delta_seconds=1.0,
            args=args)

        self.assertTrue(state["changed"])
        self.assertEqual(state["intensity"], 140.0)
        self.assertEqual(component.intensity, 140.0)
        self.assertEqual(
            player_controller.requests,
            [
                {"KeyName": "Gamepad_LeftTriggerAxis"},
                {"KeyName": "Gamepad_RightTriggerAxis"},
            ])

    def test_live_runtime_render_config_applies_local_exposure_and_lumen_commands(self):
        game = FakeConsoleGame(cvar_values={
            cvar_name: value
            for cvar_name, value in flashlight_run.HARDWARE_RAY_TRACING_CVARS
        })
        player_controller = game.player_controller
        args = flashlight_run.parse_args(["--live-lighting-mode", "realistic", "--enable-auto-exposure"])

        state = flashlight_run.apply_live_runtime_render_config(
            game=game,
            player_controller=player_controller,
            args=args)

        commands = [command for command, _ in player_controller.commands]
        self.assertFalse(state["disable_auto_exposure"])
        self.assertTrue(state["suppress_local_exposure"])
        self.assertTrue(state["realistic_live_mode"])
        self.assertIn("r.DefaultFeature.LocalExposure.HighlightContrastScale 0", commands)
        self.assertIn("r.DefaultFeature.LocalExposure.ShadowContrastScale 0", commands)
        self.assertIn("ShowFlag.LocalExposure 0", commands)
        self.assertIn("r.DynamicGlobalIlluminationMethod 1", commands)
        self.assertIn("r.ReflectionMethod 1", commands)
        self.assertIn("ShowFlag.Materials 1", commands)
        self.assertIn("r.RayTracing.Enable 1", commands)
        self.assertIn("r.Lumen.HardwareRayTracing 1", commands)
        self.assertTrue(state["hardware_ray_tracing"]["requested"])
        self.assertEqual(
            state["hardware_ray_tracing"]["readback"]["confirmed"],
            True)

    def test_live_runtime_render_config_respects_hardware_ray_tracing_disable_flag(self):
        game = FakeConsoleGame()
        player_controller = game.player_controller
        args = flashlight_run.parse_args([
            "--live-lighting-mode", "realistic",
            "--disable-hardware-ray-tracing",
        ])

        state = flashlight_run.apply_live_runtime_render_config(
            game=game,
            player_controller=player_controller,
            args=args)

        commands = [command for command, _ in player_controller.commands]
        self.assertFalse(state["hardware_ray_tracing"]["requested"])
        self.assertTrue(state["hardware_ray_tracing"]["disabled_by_cli"])
        self.assertNotIn("r.RayTracing.Enable 1", commands)
        self.assertNotIn("r.Lumen.HardwareRayTracing 1", commands)
        self.assertIsNone(state["hardware_ray_tracing"]["readback"])

    def test_live_runtime_render_config_treats_zero_cvar_handle_as_missing(self):
        game = FakeZeroConsoleVariableHandleGame()
        player_controller = game.player_controller
        args = flashlight_run.parse_args(["--live-lighting-mode", "realistic"])

        state = flashlight_run.apply_live_runtime_render_config(
            game=game,
            player_controller=player_controller,
            args=args)

        readback = state["hardware_ray_tracing"]["readback"]
        self.assertIsNone(readback["confirmed"])
        self.assertFalse(readback["has_readback"])
        self.assertEqual(game.unreal_service.value_getter_calls, [])
        for cvar_state in readback["cvars"]:
            self.assertFalse(cvar_state["readback"]["available"])
            self.assertFalse(cvar_state["readback"]["readback_ok"])
            self.assertEqual(cvar_state["readback"]["error"], "console variable not found")
            self.assertFalse(cvar_state["matches_request"])

    def test_live_ray_traced_shadow_intent_skips_when_rt_readback_unsupported(self):
        game = FakeZeroConsoleVariableHandleGame()
        player_controller = game.player_controller
        args = flashlight_run.parse_args(["--live-lighting-mode", "realistic"])
        runtime_state = flashlight_run.apply_live_runtime_render_config(
            game=game,
            player_controller=player_controller,
            args=args)

        def unexpected_intent_fn(**kwargs):
            raise AssertionError("ray-traced shadow intent should not be called")

        state = flashlight_run.apply_live_spot_light_ray_traced_shadow_intent(
            spot_light_component=FakeLightComponent(),
            args=args,
            runtime_render_config_state=runtime_state,
            intent_fn=unexpected_intent_fn)

        self.assertTrue(state["requested_by_config"])
        self.assertFalse(state["runtime_confirmed"])
        self.assertFalse(state["applied"])
        self.assertIsNone(state["intent"])
        self.assertEqual(state["skipped_reason"], "hardware ray tracing runtime readback not confirmed")

    def test_live_ray_traced_shadow_intent_skips_when_rt_readback_false(self):
        game = FakeConsoleGame(cvar_values={
            cvar_name: 0
            for cvar_name, _ in flashlight_run.HARDWARE_RAY_TRACING_CVARS
        })
        player_controller = game.player_controller
        args = flashlight_run.parse_args(["--live-lighting-mode", "realistic"])
        runtime_state = flashlight_run.apply_live_runtime_render_config(
            game=game,
            player_controller=player_controller,
            args=args)

        def unexpected_intent_fn(**kwargs):
            raise AssertionError("ray-traced shadow intent should not be called")

        state = flashlight_run.apply_live_spot_light_ray_traced_shadow_intent(
            spot_light_component=FakeLightComponent(),
            args=args,
            runtime_render_config_state=runtime_state,
            intent_fn=unexpected_intent_fn)

        self.assertFalse(runtime_state["hardware_ray_tracing"]["readback"]["confirmed"])
        self.assertFalse(state["runtime_confirmed"])
        self.assertFalse(state["applied"])
        self.assertIsNone(state["intent"])
        self.assertEqual(state["skipped_reason"], "hardware ray tracing runtime readback not confirmed")

    def test_live_ray_traced_shadow_intent_runs_when_rt_readback_confirmed(self):
        game = FakeConsoleGame(cvar_values={
            cvar_name: value
            for cvar_name, value in flashlight_run.HARDWARE_RAY_TRACING_CVARS
        })
        player_controller = game.player_controller
        args = flashlight_run.parse_args(["--live-lighting-mode", "realistic"])
        runtime_state = flashlight_run.apply_live_runtime_render_config(
            game=game,
            player_controller=player_controller,
            args=args)

        calls = []

        def intent_fn(spot_light_component, requested):
            calls.append((spot_light_component, requested))
            return {"applied": True}

        component = FakeLightComponent()
        state = flashlight_run.apply_live_spot_light_ray_traced_shadow_intent(
            spot_light_component=component,
            args=args,
            runtime_render_config_state=runtime_state,
            intent_fn=intent_fn)

        self.assertTrue(state["runtime_confirmed"])
        self.assertTrue(state["applied"])
        self.assertEqual(calls, [(component, True)])

    def test_workflow_render_history_override_does_not_inject_conflicting_disable(self):
        result, records = self.run_workflow_with_fake_python(
            ["render", "--", "--enable-render-history"])

        self.assertIn("--enable-render-history", result.stdout)
        self.assertNotIn("--disable-render-history", result.stdout)
        self.assertEqual(len(records), 2)
        for record in records:
            self.assertEqual(
                record["map_path"],
                "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark")
            self.assertIn("--enable-render-history", record["argv"])
            self.assertNotIn("--disable-render-history", record["argv"])
            self.assertEqual(record["flashlight_profile"], "real_handheld_16in_16in")
            self.assertEqual(record["render_lighting_mode"], "natural")
            self.assertIsNone(record["intensity"])
            self.assertIsNone(record["attenuation_radius"])
            self.assertIsNone(record["inner_cone_angle"])
            self.assertIsNone(record["outer_cone_angle"])
            self.assertIsNone(record["source_radius"])
            self.assertIsNone(record["soft_source_radius"])
        self.assertIn("--flashlight-profile real_handheld_16in_16in", result.stdout)
        self.assertIn("--render-lighting-mode natural", result.stdout)
        self.assertNotIn("--intensity 1200", result.stdout)

    def test_workflow_default_color_preset_runs_scene_on_and_scene_off_color_passes(self):
        _, records = self.run_workflow_with_fake_python(["render"])

        self.assertEqual(len(records), 2)
        self.assertEqual([record["scene_light_intensity_scale"] for record in records], ["0.2", "0.0"])
        self.assertEqual([record["flashlight_profile"] for record in records], ["real_handheld_16in_16in", "real_handheld_16in_16in"])
        self.assertEqual([record["render_lighting_mode"] for record in records], ["natural", "natural"])
        self.assertIn("spear_color_flashlight_scene_on_settings.", records[0]["light_settings_file"])
        self.assertIn("spear_color_flashlight_scene_off_settings.", records[1]["light_settings_file"])
        self.assertNotEqual(records[0]["light_settings_file"], "examples/flashlight/orbit_light_settings.json")
        self.assertNotEqual(records[1]["light_settings_file"], "examples/flashlight/orbit_light_settings.json")
        self.assertEqual(
            [setting["name"] for setting in records[0]["settings"]],
            ["scene_on_flashlight_off", "scene_on_flashlight_on"])
        self.assertEqual(
            [setting["name"] for setting in records[1]["settings"]],
            ["scene_off_flashlight_off", "scene_off_flashlight_on"])
        self.assertEqual(
            [setting["scene_lights_enabled"] for setting in records[0]["settings"]],
            [True, True])
        self.assertEqual(
            [setting["scene_lights_enabled"] for setting in records[1]["settings"]],
            [True, True])
        self.assertNotIn("intensity", records[0]["settings"][1])
        self.assertNotIn("intensity", records[1]["settings"][1])

    def test_workflow_color_preset_applies_requested_scale_and_flashlight_intensity(self):
        output_dir = os.path.join(ROOT_DIR, "examples", "flashlight", "orbit_collection_output")
        _, records = self.run_workflow_with_fake_python([
            "render",
            "--scene-light-intensity-scale", "0.35",
            "--intensity", "800",
            "--output-dir", output_dir,
        ])

        self.assertEqual([record["scene_light_intensity_scale"] for record in records], ["0.35", "0.0"])
        self.assertEqual([record["output_dir"] for record in records], [output_dir, output_dir])
        self.assertEqual([record["intensity"] for record in records], ["800", "800"])
        self.assertNotIn("intensity", records[0]["settings"][1])
        self.assertNotIn("intensity", records[1]["settings"][1])

    def test_workflow_validation_preset_uses_checked_in_diagnostic_settings(self):
        _, records = self.run_workflow_with_fake_python(["render", "--render-preset", "validation"])

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["scene_light_intensity_scale"], "0.2")
        self.assertEqual(records[0]["flashlight_profile"], "soft_flood_validation")
        self.assertEqual(records[0]["render_lighting_mode"], "validation")
        self.assertEqual(records[0]["light_settings_file"], "examples/flashlight/orbit_light_settings.json")
        self.assertEqual(
            [setting["scene_lights_enabled"] for setting in records[0]["settings"]],
            [True, False, False, True])

    def test_capture_scene_marks_camera_cut_when_render_history_disabled(self):
        components = [FakeCaptureComponent(), FakeCaptureComponent()]
        component_descs = [
            {"production_raw": True},
            {"production_raw": True},
        ]

        orbit_collection.capture_scene(
            camera_components=components,
            component_descs=component_descs,
            disable_render_history=True)

        self.assertEqual([component.capture_count for component in components], [1, 1])
        self.assertEqual([component.camera_cut_values_at_capture for component in components], [[True], [True]])
        self.assertEqual(len({component.prepared_capture_transactions[0] for component in components}), 1)
        self.assertEqual([component.bCameraCutThisFrame for component in components], [False, False])

    def test_capture_scene_prepares_generic_auxiliary_in_raw_transaction(self):
        generic = FakeCaptureComponent()
        clid = FakeCaptureComponent()

        orbit_collection.capture_scene(
            camera_components=[generic, clid],
            component_descs=[{"name": "rgb"}, {"name": "raw", "production_raw": True}],
            disable_render_history=True)

        self.assertEqual(len(generic.prepared_capture_transactions), 1)
        self.assertEqual(len(clid.prepared_capture_transactions), 1)
        self.assertEqual(
            generic.prepared_capture_transactions,
            clid.prepared_capture_transactions)
        self.assertEqual(generic.capture_count, 1)
        self.assertEqual(clid.capture_count, 1)

    def test_capture_scene_raw_transaction_membership_is_independent_of_history_flag(self):
        events = []
        generic = FakeCaptureComponent(events=events, name="generic")
        clid = FakeCaptureComponent(events=events, name="clid")

        orbit_collection.capture_scene(
            camera_components=[generic, clid],
            component_descs=[{"name": "rgb"}, {"name": "raw", "production_raw": True}],
            disable_render_history=False)

        self.assertEqual(len(generic.prepared_capture_transactions), 1)
        self.assertEqual(
            generic.prepared_capture_transactions,
            clid.prepared_capture_transactions)
        self.assertEqual([generic.capture_count, clid.capture_count], [1, 1])
        self.assertEqual(
            events,
            ["prepare:generic", "prepare:clid", "capture:generic", "capture:clid"])

    def test_raw_setup_enables_renderer_identity_extension_before_initialize(self):
        with open(MODULE_FILE, encoding="utf-8") as stream:
            text = stream.read()
        setup = text.split("def setup_camera_sensor(", 1)[1].split(
            "def capture_orbit_frame(", 1)[0]
        extension = setup.index(
            "if production_raw:\n                component.bUseSceneViewExtension = True")
        initialize = setup.index("component.Initialize()")
        self.assertLess(extension, initialize)

    def test_capture_scene_preserves_camera_cut_when_render_history_enabled(self):
        component = FakeCaptureComponent()

        orbit_collection.capture_scene(camera_components=[component], disable_render_history=False)

        self.assertEqual(component.capture_count, 1)
        self.assertEqual(component.camera_cut_values_at_capture, [False])

    def test_discard_warmup_captures_captures_and_reads_without_returning_frames(self):
        components = [FakeCaptureComponent(), FakeCaptureComponent()]
        component_descs = [
            {"name": "rgb", "component": components[0]},
            {"name": "depth_meters", "component": components[1]},
        ]
        game = FakeGame()
        instance = FakeInstance()
        flashlight = FakeFlashlight()
        spot_light_component = FakeLightComponent()
        viewport_desc = orbit_collection.make_viewport_desc(
            location={"X": 0.0, "Y": 0.0, "Z": 100.0},
            rotation={"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
            width=320,
            height=240,
            fov_degrees=80.0)

        orbit_collection.discard_warmup_captures(
            instance=instance,
            game=game,
            camera_sensor="camera_sensor",
            camera_components=components,
            component_descs=component_descs,
            viewport_desc=viewport_desc,
            width=320,
            height=240,
            flashlight=flashlight,
            spot_light_component=spot_light_component,
            command=orbit_collection.LightCommand(
                enabled=True,
                intensity=1500.0,
                yaw_offset_degrees=0.0,
                pitch_offset_degrees=0.0),
            disable_render_history=True,
            num_captures=2)

        self.assertEqual([component.capture_count for component in components], [2, 2])
        self.assertEqual(len(game.rendering_service.align_requests), 2)
        self.assertEqual(len(flashlight.poses), 2)
        self.assertEqual(spot_light_component.intensity, 1500.0)
        self.assertEqual([component.camera_cut_values_at_capture for component in components], [[True, True], [True, True]])

    def test_discard_warmup_captures_supports_no_flashlight_control(self):
        component = FakeCaptureComponent()
        component_descs = [{"name": "rgb", "component": component}]
        game = FakeGame()
        instance = FakeInstance()
        viewport_desc = orbit_collection.make_viewport_desc(
            location={"X": 0.0, "Y": 0.0, "Z": 100.0},
            rotation={"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
            width=320,
            height=240,
            fov_degrees=80.0)

        orbit_collection.discard_warmup_captures(
            instance=instance,
            game=game,
            camera_sensor="camera_sensor",
            camera_components=[component],
            component_descs=component_descs,
            viewport_desc=viewport_desc,
            width=320,
            height=240,
            flashlight=None,
            spot_light_component=None,
            command=None,
            disable_render_history=True,
            num_captures=2)

        self.assertEqual(component.capture_count, 2)
        self.assertEqual(len(game.rendering_service.align_requests), 2)
        self.assertEqual(component.camera_cut_values_at_capture, [True, True])

    def test_deterministic_capture_component_disables_temporal_overrides(self):
        component = FakeCaptureComponent()

        state = orbit_collection.configure_deterministic_capture_component(component)

        self.assertFalse(component.bAlwaysPersistRenderingState)
        self.assertFalse(component.PostProcessSettings["override_dynamic_global_illumination_method"])
        self.assertFalse(component.PostProcessSettings["override_reflection_method"])
        self.assertEqual(
            {
                key: state[key]
                for key in (
                    "always_persist_rendering_state_disabled",
                    "dynamic_global_illumination_override_disabled",
                    "reflection_override_disabled",
                )
            },
            {
                "always_persist_rendering_state_disabled": True,
                "dynamic_global_illumination_override_disabled": True,
                "reflection_override_disabled": True,
            })
        self.assertIn("bAlwaysPersistRenderingState", [
            attempt["property"]
            for attempt in state["always_persist_rendering_state_attempts"]
        ])

    def test_deterministic_capture_component_uses_unreal_python_property_readback(self):
        component = FakeEditorPropertyCaptureComponent("always_persist_rendering_state")

        state = orbit_collection.configure_deterministic_capture_component(component)

        self.assertTrue(state["always_persist_rendering_state_disabled"])
        self.assertFalse(component.properties["always_persist_rendering_state"])

    def test_deterministic_capture_component_does_not_report_unverified_persist_disable(self):
        component = FakeEditorPropertyCaptureComponent("unrelated_property")

        state = orbit_collection.configure_deterministic_capture_component(component)

        self.assertFalse(state["always_persist_rendering_state_disabled"])

    def test_setup_camera_sensor_applies_deterministic_capture_config_after_initialize(self):
        components_by_name = {
            component_desc["long_name"]: FakeCaptureComponent()
            for component_desc in orbit_collection.CAPTURE_COMPONENT_DESCS
        }
        game = FakeGame(components_by_name=components_by_name)

        _, component_descs, camera_components = orbit_collection.setup_camera_sensor(
            game=game,
            width=320,
            height=240,
            initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
            disable_render_history=True)

        self.assertEqual(len(component_descs), 2)
        self.assertEqual(game.rendering_service.align_requests[0]["widths"], [320, 320])
        self.assertEqual(game.rendering_service.align_requests[0]["heights"], [240, 240])
        for component_desc, component in zip(component_descs, camera_components):
            self.assertEqual(component.initialize_count, 1)
            self.assertEqual(component.initialize_sp_funcs_count, 1)
            self.assertFalse(component.bAlwaysPersistRenderingState)
            self.assertFalse(component.PostProcessSettings["override_dynamic_global_illumination_method"])
            self.assertFalse(component.PostProcessSettings["override_reflection_method"])
            self.assertEqual(
                {
                    key: component_desc["deterministic_capture_state"][key]
                    for key in (
                        "always_persist_rendering_state_disabled",
                        "dynamic_global_illumination_override_disabled",
                        "reflection_override_disabled",
                    )
                },
                {
                    "always_persist_rendering_state_disabled": True,
                    "dynamic_global_illumination_override_disabled": True,
                    "reflection_override_disabled": True,
                })

    def test_setup_camera_sensor_preserves_render_history_when_enabled(self):
        components_by_name = {
            component_desc["long_name"]: FakeCaptureComponent()
            for component_desc in orbit_collection.CAPTURE_COMPONENT_DESCS
        }
        game = FakeGame(components_by_name=components_by_name)

        _, component_descs, camera_components = orbit_collection.setup_camera_sensor(
            game=game,
            width=320,
            height=240,
            initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
            disable_render_history=False)

        for component_desc, component in zip(component_descs, camera_components):
            self.assertNotIn("deterministic_capture_state", component_desc)
            self.assertEqual(component.initialize_count, 1)
            self.assertEqual(component.initialize_sp_funcs_count, 1)
            self.assertTrue(component.bAlwaysPersistRenderingState)
            self.assertTrue(component.PostProcessSettings["override_dynamic_global_illumination_method"])
            self.assertTrue(component.PostProcessSettings["override_reflection_method"])

    def test_setup_camera_sensor_uses_strict_generated_production_raw_lookup(self):
        raw_component = FakeGeneratedRawCaptureComponent()
        depth_component = FakeCaptureComponent()
        game = FakeGame(components_by_name={
            orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
            "DefaultSceneRoot.sp_depth_meters_": depth_component,
        })

        _, component_descs, camera_components = orbit_collection.setup_camera_sensor(
            game=game,
            width=1282,
            height=888,
            initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
            production_raw=True)

        rgb = orbit_collection.get_rgb_capture_component_desc(component_descs)
        self.assertIs(rgb["component"], raw_component)
        self.assertEqual(rgb["component_generation"], "generated_blueprint_component")
        self.assertEqual(
            rgb["generated_component_contract"]["capture_source"],
            "SCS_SceneColorHDR")
        self.assertEqual(raw_component.configure_raw_count, 1)
        self.assertEqual(
            rgb["initialized_component_contract"]["width"],
            orbit_collection.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT["width"])
        self.assertEqual(
            rgb["initialized_component_contract"]["fov_angle"],
            orbit_collection.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT["fov_angle"])
        self.assertFalse(rgb["initialized_component_contract"]["srgb"])
        self.assertEqual(camera_components, [raw_component, depth_component])
        self.assertEqual(game.unreal_service.component_name_requests, [
            "DefaultSceneRoot.linear_scene_color_hdr_fp16_",
            "DefaultSceneRoot.sp_depth_meters_",
        ])

    def test_setup_camera_sensor_fails_closed_when_generated_raw_component_is_missing(self):
        game = FakeGame(components_by_name={
            "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
        })

        with self.assertRaisesRegex(RuntimeError, "missing required generated component"):
            orbit_collection.setup_camera_sensor(
                game=game,
                width=1282,
                height=888,
                initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                production_raw=True)
        self.assertEqual(game.rendering_service.align_requests, [])

    def test_setup_camera_sensor_fails_before_capture_on_initialized_raw_pixel_mismatch(self):
        raw_component = FakeGeneratedRawCaptureComponent(pixel_format="PF_B8G8R8A8")
        game = FakeGame(components_by_name={
            orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
            "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
        })

        with self.assertRaisesRegex(RuntimeError, "mismatch for pixel_format"):
            orbit_collection.setup_camera_sensor(
                game=game,
                width=1282,
                height=888,
                initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                production_raw=True)
        self.assertEqual(raw_component.configure_raw_count, 1)
        self.assertEqual(raw_component.capture_count, 0)

    def test_setup_camera_sensor_fails_closed_on_generated_raw_contract_mismatch(self):
        raw_component = FakeGeneratedRawCaptureComponent(width=1280)
        game = FakeGame(components_by_name={
            orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
            "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
        })

        with self.assertRaisesRegex(RuntimeError, "mismatch for width"):
            orbit_collection.setup_camera_sensor(
                game=game,
                width=1282,
                height=888,
                initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                production_raw=True)
        self.assertEqual(raw_component.configure_raw_count, 0)
        self.assertEqual(raw_component.capture_count, 0)
        self.assertEqual(game.rendering_service.align_requests, [])

    def test_setup_camera_sensor_fails_closed_on_each_reviewed_generated_field_mismatch(self):
        mismatches = {
            "override_render_target_format": False,
            "override_render_target_srgb": False,
            "override_render_target_force_linear_gamma": False,
            "override_render_target_gamma": False,
            "use_scene_view_extension": False,
            "capture_every_frame": True,
            "capture_on_movement": True,
            "always_persist_rendering_state": True,
            "post_process_blend_weight": 1.0,
            "buffering_mode": "DoubleBuffered",
            "read_pixel_data": False,
        }
        for field, mismatch in mismatches.items():
            with self.subTest(field=field):
                raw_component = FakeGeneratedRawCaptureComponent(**{field: mismatch})
                game = FakeGame(components_by_name={
                    orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
                    "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
                })

                with self.assertRaisesRegex(RuntimeError, f"mismatch for {field}"):
                    orbit_collection.setup_camera_sensor(
                        game=game,
                        width=1282,
                        height=888,
                        initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                        production_raw=True)

                self.assertEqual(raw_component.configure_raw_count, 0)
                self.assertEqual(game.unreal_service.destroyed_actors, ["camera_sensor"])

    def test_setup_camera_sensor_destroys_spawned_actor_on_initialized_validation_failure(self):
        raw_component = FakeGeneratedRawCaptureComponent(pixel_format="PF_B8G8R8A8")
        game = FakeGame(components_by_name={
            orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
            "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
        })

        with self.assertRaisesRegex(RuntimeError, "mismatch for pixel_format"):
            orbit_collection.setup_camera_sensor(
                game=game,
                width=1282,
                height=888,
                initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                production_raw=True)

        self.assertEqual(game.unreal_service.destroyed_actors, ["camera_sensor"])

    def test_setup_camera_sensor_runtime_validation_rejects_each_reviewed_field_mutation(self):
        mutations = {
            "override_render_target_format": False,
            "override_render_target_srgb": False,
            "override_render_target_force_linear_gamma": False,
            "override_render_target_gamma": False,
            "use_scene_view_extension": False,
            "capture_every_frame": True,
            "capture_on_movement": True,
            "always_persist_rendering_state": True,
            "post_process_blend_weight": 1.0,
            "buffering_mode": "DoubleBuffered",
            "read_pixel_data": False,
        }
        for field, mutation in mutations.items():
            with self.subTest(field=field):
                raw_component = FakeRuntimeMutatedRawCaptureComponent(field, mutation)
                game = FakeGame(components_by_name={
                    orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
                    "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
                })

                with self.assertRaisesRegex(RuntimeError, f"mismatch for {field}"):
                    orbit_collection.setup_camera_sensor(
                        game=game,
                        width=1282,
                        height=888,
                        initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                        production_raw=True)

                self.assertEqual(raw_component.configure_raw_count, 1)
                self.assertEqual(game.unreal_service.destroyed_actors, ["camera_sensor"])

    def test_setup_camera_sensor_runtime_validation_rejects_aggregate_getter_escapes(self):
        mutations = {
            "width": 999,
            "height": 777,
            "fov_angle": 47.0,
        }
        for field, mutation in mutations.items():
            with self.subTest(field=field):
                raw_component = FakeRuntimeMutatedRawCaptureComponent(field, mutation)
                game = FakeGame(components_by_name={
                    orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
                    "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
                })

                with self.assertRaisesRegex(RuntimeError, f"mismatch for {field}"):
                    orbit_collection.setup_camera_sensor(
                        game=game,
                        width=1282,
                        height=888,
                        initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                        production_raw=True)

                self.assertTrue(raw_component.GetRuntimeCLIDRawConfigurationValid())
                self.assertEqual(game.unreal_service.destroyed_actors, ["camera_sensor"])

    def test_setup_camera_sensor_runtime_validation_rejects_actual_target_divergence(self):
        mutations = {
            "srgb": True,
            "force_linear_gamma": False,
            "target_gamma": 2.2,
        }
        for field, mutation in mutations.items():
            with self.subTest(field=field):
                raw_component = FakeRuntimeTargetMutatedRawCaptureComponent(field, mutation)
                game = FakeGame(components_by_name={
                    orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
                    "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
                })

                with self.assertRaisesRegex(RuntimeError, f"mismatch for {field}"):
                    orbit_collection.setup_camera_sensor(
                        game=game,
                        width=1282,
                        height=888,
                        initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                        production_raw=True)

                self.assertEqual(
                    raw_component.raw_contract[field],
                    orbit_collection.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT[field])
                self.assertTrue(raw_component.GetRuntimeCLIDRawConfigurationValid())
                self.assertEqual(game.unreal_service.destroyed_actors, ["camera_sensor"])

    def test_setup_camera_sensor_preserves_validation_error_when_cleanup_raises(self):
        raw_component = FakeRuntimeMutatedRawCaptureComponent("width", 999)
        game = FakeGame(components_by_name={
            orbit_collection.LINEAR_SCENE_COLOR_HDR_FP16_COMPONENT_LONG_NAME: raw_component,
            "DefaultSceneRoot.sp_depth_meters_": FakeCaptureComponent(),
        })
        game.unreal_service.destroy_error = RuntimeError("cleanup exploded")

        with self.assertRaisesRegex(RuntimeError, "mismatch for width") as raised:
            orbit_collection.setup_camera_sensor(
                game=game,
                width=1282,
                height=888,
                initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
                production_raw=True)

        self.assertNotIn("cleanup exploded", str(raised.exception))
        self.assertEqual(game.unreal_service.destroyed_actors, ["camera_sensor"])

    def test_setup_camera_sensor_can_apply_post_process_volumes_to_rgb_capture(self):
        components_by_name = {
            component_desc["long_name"]: FakeCaptureComponent()
            for component_desc in orbit_collection.CAPTURE_COMPONENT_DESCS
        }
        game = FakeGame(components_by_name=components_by_name)
        post_process_volumes = [object()]
        viewport_desc = dict(make_orbit_spec()["start_camera_pose"])
        viewport_desc.update({
            "viewport_size_x": 320,
            "viewport_size_y": 240,
            "is_perspective": True,
            "fov_degrees": 80.0,
            "aspect_ratio": 4.0 / 3.0,
            "ortho_width": None,
            "post_process_volumes": post_process_volumes,
        })

        _, component_descs, _ = orbit_collection.setup_camera_sensor(
            game=game,
            width=320,
            height=240,
            initial_viewport_desc=viewport_desc,
            disable_render_history=False,
            apply_post_process_volumes=True)

        request = game.rendering_service.align_requests[0]
        self.assertEqual(request["post_processing_components"], [
            orbit_collection.get_rgb_capture_component_desc(component_descs)["component"],
        ])
        self.assertIs(request["viewport_desc"]["post_process_volumes"], post_process_volumes)

    def test_setup_camera_sensor_accepts_component_desc_override(self):
        override_descs = [
            {
                "name": "depth_meters",
                "long_name": "DefaultSceneRoot.sp_depth_meters_",
            },
            {
                "name": "world_normal",
                "long_name": "DefaultSceneRoot.world_normal_",
            },
        ]
        components_by_name = {
            component_desc["long_name"]: FakeCaptureComponent()
            for component_desc in override_descs
        }
        game = FakeGame(components_by_name=components_by_name)

        _, component_descs, camera_components = orbit_collection.setup_camera_sensor(
            game=game,
            width=320,
            height=240,
            initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
            component_descs_override=override_descs,
            stable_name="Debug/StructuredSensor")

        self.assertEqual([desc["name"] for desc in component_descs], ["depth_meters", "world_normal"])
        self.assertEqual(
            game.unreal_service.component_name_requests,
            ["DefaultSceneRoot.sp_depth_meters_", "DefaultSceneRoot.world_normal_"])
        self.assertEqual(game.unreal_service.stable_name["stable_name"], "Debug/StructuredSensor")
        self.assertEqual(len(camera_components), 2)

    def test_capture_orbit_frame_can_apply_post_process_volumes_to_rgb_capture(self):
        instance = FakeInstance()
        game = FakeGame()
        rgb_component = FakeCaptureComponent()
        depth_component = FakeCaptureComponent()
        component_descs = [
            {
                "name": "rgb",
                "capture_profile": orbit_collection.RGB_CAPTURE_PROFILE_FINAL_TONE_CURVE,
                "component": rgb_component,
            },
            {
                "name": "depth_meters",
                "component": depth_component,
            },
        ]
        viewport_desc = {
            "viewport_size_x": 320,
            "viewport_size_y": 240,
            "camera_location": {"X": 0.0, "Y": 0.0, "Z": 0.0},
            "camera_rotation": {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0},
            "is_perspective": True,
            "fov_degrees": 80.0,
            "aspect_ratio": 4.0 / 3.0,
            "ortho_width": None,
            "post_process_volumes": [object()],
        }

        orbit_collection.capture_orbit_frame(
            instance=instance,
            game=game,
            camera_sensor="camera_sensor",
            camera_components=[rgb_component, depth_component],
            component_descs=component_descs,
            viewport_desc=viewport_desc,
            width=320,
            height=240,
            flashlight=None,
            spot_light_component=None,
            command=None,
            disable_render_history=False,
            read_pixel_data=False,
            apply_post_process_volumes=True)

        request = game.rendering_service.align_requests[0]
        self.assertEqual(request["post_processing_components"], [rgb_component])

    def test_capture_component_descs_use_lighting_only_rgb_for_scene_off(self):
        default_descs = orbit_collection.get_capture_component_descs(
            scene_off_lighting_isolation=False)
        scene_off_descs = orbit_collection.get_capture_component_descs(
            scene_off_lighting_isolation=True)

        self.assertEqual(
            orbit_collection.get_rgb_capture_component_desc(default_descs)["long_name"],
            orbit_collection.FINAL_TONE_CURVE_RGB_COMPONENT_LONG_NAME)
        self.assertEqual(
            orbit_collection.get_rgb_capture_component_desc(default_descs)["capture_profile"],
            orbit_collection.RGB_CAPTURE_PROFILE_FINAL_TONE_CURVE)
        self.assertEqual(
            orbit_collection.get_rgb_capture_component_desc(scene_off_descs)["long_name"],
            orbit_collection.SCENE_OFF_LIGHTING_ONLY_RGB_COMPONENT_LONG_NAME)
        self.assertEqual(
            orbit_collection.get_rgb_capture_component_desc(scene_off_descs)["capture_profile"],
            orbit_collection.RGB_CAPTURE_PROFILE_LIGHTING_ONLY)
        self.assertTrue(
            orbit_collection.get_rgb_capture_component_desc(scene_off_descs)[
                "scene_off_lighting_only_rgb_requested"])

    def test_setup_camera_sensor_uses_lighting_only_rgb_component_for_scene_off(self):
        components_by_name = {
            component_desc["long_name"]: FakeCaptureComponent()
            for component_desc in orbit_collection.SCENE_OFF_CAPTURE_COMPONENT_DESCS
        }
        game = FakeGame(components_by_name=components_by_name)

        _, component_descs, _ = orbit_collection.setup_camera_sensor(
            game=game,
            width=320,
            height=240,
            initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
            disable_render_history=True,
            scene_off_lighting_isolation=True)

        self.assertEqual(
            component_descs[0]["long_name"],
            orbit_collection.SCENE_OFF_LIGHTING_ONLY_RGB_COMPONENT_LONG_NAME)
        self.assertEqual(
            game.unreal_service.component_name_requests[0],
            orbit_collection.SCENE_OFF_LIGHTING_ONLY_RGB_COMPONENT_LONG_NAME)

    def test_visualize_rgb_preserves_final_tone_curve_bgr_uint8_frames(self):
        data = np.array([[[10, 20, 30, 255]]], dtype=np.uint8)

        image = orbit_collection.visualize_rgb(
            data=data,
            capture_profile=orbit_collection.RGB_CAPTURE_PROFILE_FINAL_TONE_CURVE)

        self.assertEqual(image.dtype, np.uint8)
        np.testing.assert_array_equal(
            image,
            np.array([[[10, 20, 30]]], dtype=np.uint8))

    def test_visualize_rgb_converts_lighting_only_float_rgb_to_bgr_uint8(self):
        data = np.array([[
            [0.0, 0.5, 1.0, 1.0],
            [np.nan, np.inf, -1.0, 0.0],
        ]], dtype=np.float32)

        image = orbit_collection.visualize_rgb(
            data=data,
            capture_profile=orbit_collection.RGB_CAPTURE_PROFILE_LIGHTING_ONLY)

        self.assertEqual(image.dtype, np.uint8)
        np.testing.assert_array_equal(
            image,
            np.array([[
                [255, 127, 0],
                [0, 255, 0],
            ]], dtype=np.uint8))

    def test_setup_camera_sensor_can_apply_scene_off_capture_show_flags(self):
        components_by_name = {
            component_desc["long_name"]: FakeCaptureComponent()
            for component_desc in orbit_collection.SCENE_OFF_CAPTURE_COMPONENT_DESCS
        }
        game = FakeGame(components_by_name=components_by_name)

        _, component_descs, camera_components = orbit_collection.setup_camera_sensor(
            game=game,
            width=320,
            height=240,
            initial_viewport_desc=make_orbit_spec()["start_camera_pose"],
            disable_render_history=True,
            scene_off_lighting_isolation=True)

        for component_desc, component in zip(component_descs, camera_components):
            state = component_desc["scene_off_lighting_isolation_state"]
            self.assertTrue(state["configured"])
            self.assertTrue(state["show_flag_settings_set"])
            self.assertEqual(
                [entry["ShowFlagName"] for entry in component.ShowFlagSettings],
                list(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_SHOW_FLAGS)
                + list(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_ENABLED_SHOW_FLAGS))
            self.assertEqual(
                set(component.ShowFlags.values.keys()),
                set(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_SHOW_FLAGS)
                | set(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_ENABLED_SHOW_FLAGS))
            for show_flag_name in orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_SHOW_FLAGS:
                self.assertFalse(component.ShowFlags.values[show_flag_name])
            for show_flag_name in orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_ENABLED_SHOW_FLAGS:
                self.assertTrue(component.ShowFlags.values[show_flag_name])

    def test_disable_scene_lights_hides_and_zeroes_existing_light_components(self):
        first_component = FakeLightComponent()
        second_component = FakeLightComponent(supports_indirect=False)
        game = FakeGame(components_by_actor={
            "first_actor": [first_component],
            "second_actor": [second_component],
        })

        state = orbit_collection.disable_scene_lights(game=game)

        self.assertEqual(state["components"], 2)
        self.assertEqual(state["visibility_disabled"], 2)
        self.assertEqual(state["direct_intensity_zeroed"], 2)
        self.assertEqual(state["indirect_lighting_intensity_zeroed"], 1)
        self.assertFalse(first_component.visible)
        self.assertEqual(first_component.intensity, 0.0)
        self.assertEqual(first_component.indirect_lighting_intensity, 0.0)
        self.assertFalse(second_component.visible)
        self.assertEqual(second_component.intensity, 0.0)

    def test_disable_scene_lighting_records_environment_contributors(self):
        light_component = FakeLightComponent()
        sky_component = FakeEnvironmentComponent()
        game = FakeGame(components_by_actor={
            "actor": {
                "ULightComponentBase": [light_component],
                "USkyLightComponent": [sky_component],
            },
        })

        state = orbit_collection.disable_scene_lighting(game=game)

        self.assertEqual(state["components"], 1)
        self.assertEqual(state["environment_contributors"]["components"], 1)
        self.assertEqual(state["environment_contributors"]["component_classes"]["USkyLightComponent"], 1)
        self.assertFalse(light_component.visible)
        self.assertFalse(sky_component.visible)
        self.assertEqual(sky_component.Intensity, 0.0)

    def test_scene_off_lighting_isolation_sends_show_flag_console_commands(self):
        game = FakeConsoleGame()

        state = orbit_collection.apply_scene_off_lighting_isolation_console_commands(game=game)

        self.assertEqual(
            state["applied"],
            len(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_SHOW_FLAGS)
            + len(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_ENABLED_SHOW_FLAGS))
        self.assertEqual(
            [command for command, _ in game.player_controller.commands],
            [
                f"ShowFlag.{show_flag_name} 0"
                for show_flag_name in orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_SHOW_FLAGS
            ] + [
                f"ShowFlag.{show_flag_name} 1"
                for show_flag_name in orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_ENABLED_SHOW_FLAGS
            ])

    def test_scene_off_lighting_isolation_uses_kismet_console_command_fallback(self):
        game = FakeKismetConsoleGame()

        state = orbit_collection.apply_scene_off_lighting_isolation_console_commands(game=game)

        expected_count = (
            len(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_SHOW_FLAGS)
            + len(orbit_collection.SCENE_OFF_LIGHTING_ISOLATION_ENABLED_SHOW_FLAGS))
        self.assertEqual(state["applied"], expected_count)
        self.assertEqual(len(game.kismet_system_library.commands), expected_count)
        self.assertIs(game.kismet_system_library.commands[0][1], game.player_controller)

    def test_scene_off_capture_show_flags_try_snake_case_set_property_fallback(self):
        component = FakeShowFlagSettingsSetPropertyComponent()

        state = orbit_collection.configure_scene_off_capture_show_flags(component=component)

        self.assertTrue(state["configured"])
        self.assertTrue(state["show_flag_settings_set"])
        self.assertEqual(state["show_flag_settings_property"], "ShowFlagSettings")
        self.assertEqual(state["show_flag_settings_key_style"], "snake")
        self.assertTrue(any(
            entry["show_flag_name"] == "LightingOnlyOverride" and entry["enabled"] is True
            for _, settings, _ in component.calls
            for entry in settings
            if "show_flag_name" in entry))

    def test_update_setting_metadata_sanitizes_non_json_serializable_values(self):
        stand_in = NonJsonSerializable()
        with tempfile.TemporaryDirectory() as temp_dir:
            metadata_file = os.path.join(temp_dir, "metadata.json")
            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump({"schema_version": "1.0.0"}, f)

            metadata = orbit_collection.update_setting_metadata(
                metadata_file=metadata_file,
                updates={
                    "flashlight_ray_traced_shadow_state": {
                        "intent": {"readback_value": stand_in},
                    },
                    "post_process_volume_inheritance": {
                        "requested": True,
                        "volume_count": 1,
                    },
                })

            with open(metadata_file, "r", encoding="utf-8") as f:
                reloaded = json.load(f)

        json.dumps(metadata, sort_keys=True)
        self.assertEqual(metadata, reloaded)
        self.assertEqual(
            metadata["flashlight_ray_traced_shadow_state"]["intent"]["readback_value"]["unserializable_type"],
            "NonJsonSerializable")
        self.assertEqual(
            metadata["post_process_volume_inheritance"],
            {"requested": True, "volume_count": 1})

    def test_write_setting_metadata_records_scene_light_and_render_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setting_dir = os.path.join(temp_dir, "scene_off_flashlight_on")
            os.makedirs(setting_dir)
            metadata_file = orbit_collection.write_setting_metadata(
                setting_dir=setting_dir,
                setting={
                    "name": "scene_off_flashlight_on",
                    "scene_lights_enabled": False,
                    "enabled": True,
                    "intensity": 1500.0,
                    "yaw_offset_degrees": 0.0,
                    "pitch_offset_degrees": 0.0,
                },
                scene_lights_enabled=False,
                scene_light_state={
                    "components": 2,
                    "visibility_disabled": 2,
                    "direct_intensity_zeroed": 2,
                    "indirect_lighting_intensity_zeroed": 1,
                },
                disable_auto_exposure=True,
                disable_render_history=True,
                component_descs=[{
                    "name": "rgb",
                    "deterministic_capture_state": {
                        "always_persist_rendering_state_disabled": True,
                    },
                }])

            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = orbit_collection.json.load(f)

        self.assertFalse(metadata["scene_lights_enabled"])
        self.assertTrue(metadata["disable_auto_exposure"])
        self.assertTrue(metadata["disable_render_history"])
        self.assertTrue(metadata["render_history_disable_verified"])
        self.assertEqual(metadata["scene_light_state"]["direct_intensity_zeroed"], 2)
        self.assertTrue(metadata["deterministic_capture"]["render_history_disable_verified"])
        self.assertEqual(metadata["deterministic_capture_components"][0]["name"], "rgb")

    def test_write_setting_metadata_does_not_verify_render_history_without_readback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setting_dir = os.path.join(temp_dir, "scene_off_flashlight_off")
            os.makedirs(setting_dir)
            metadata_file = orbit_collection.write_setting_metadata(
                setting_dir=setting_dir,
                setting={
                    "name": "scene_off_flashlight_off",
                    "scene_lights_enabled": False,
                    "spawn_flashlight": False,
                    "enabled": False,
                    "intensity": 0.0,
                    "yaw_offset_degrees": 0.0,
                    "pitch_offset_degrees": 0.0,
                },
                scene_lights_enabled=False,
                scene_light_state={},
                disable_auto_exposure=True,
                disable_render_history=True,
                component_descs=[{
                    "name": "rgb",
                    "deterministic_capture_state": {
                        "always_persist_rendering_state_disabled": False,
                        "always_persist_rendering_state_attempts": [{
                            "property": "bAlwaysPersistRenderingState",
                            "set": False,
                            "readback": None,
                            "verified": False,
                        }],
                    },
                }],
                render_diagnostics={
                    "no_flashlight_ever_control": True,
                })

            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = orbit_collection.json.load(f)

        self.assertFalse(metadata["render_history_disable_verified"])
        self.assertFalse(metadata["deterministic_capture"]["render_history_disable_verified"])
        self.assertEqual(metadata["deterministic_capture"]["unverified_render_history_components"], ["rgb"])
        self.assertTrue(metadata["render_diagnostics"]["no_flashlight_ever_control"])

    def test_write_setting_metadata_records_scene_off_lighting_isolation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setting_dir = os.path.join(temp_dir, "scene_off_flashlight_off")
            os.makedirs(setting_dir)
            metadata_file = orbit_collection.write_setting_metadata(
                setting_dir=setting_dir,
                setting={
                    "name": "scene_off_flashlight_off",
                    "scene_lights_enabled": False,
                    "spawn_flashlight": False,
                    "enabled": False,
                    "intensity": 0.0,
                    "yaw_offset_degrees": 0.0,
                    "pitch_offset_degrees": 0.0,
                },
                scene_lights_enabled=False,
                scene_light_state={},
                disable_auto_exposure=True,
                disable_render_history=True,
                component_descs=[{
                    "name": "rgb",
                    "scene_off_lighting_isolation_state": {
                        "configured": True,
                        "show_flag_settings_set": True,
                    },
                    "deterministic_capture_state": {
                        "always_persist_rendering_state_disabled": True,
                    },
                }],
                scene_off_lighting_isolation_requested=True,
                render_diagnostics={
                    "no_flashlight_ever_control": True,
                })

            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = orbit_collection.json.load(f)

        self.assertTrue(metadata["scene_off_lighting_isolation"]["requested"])
        self.assertTrue(metadata["scene_off_lighting_isolation"]["engine_ini_applied"])
        self.assertTrue(metadata["scene_off_lighting_isolation"]["capture_show_flags_configured"])
        self.assertIn("SkyLighting", metadata["scene_off_lighting_isolation"]["disabled_show_flags"])
        self.assertIn("Materials", metadata["scene_off_lighting_isolation"]["disabled_show_flags"])
        self.assertIn("LightingOnlyOverride", metadata["scene_off_lighting_isolation"]["enabled_show_flags"])

    def test_write_setting_metadata_records_scene_off_rgb_capture_component(self):
        component_descs = orbit_collection.get_capture_component_descs(
            scene_off_lighting_isolation=True)
        for component_desc in component_descs:
            component_desc["deterministic_capture_state"] = {
                "always_persist_rendering_state_disabled": True,
            }
            component_desc["scene_off_lighting_isolation_state"] = {
                "configured": True,
                "show_flag_settings_set": True,
            }

        with tempfile.TemporaryDirectory() as temp_dir:
            setting_dir = os.path.join(temp_dir, "scene_off_flashlight_off")
            os.makedirs(setting_dir)
            metadata_file = orbit_collection.write_setting_metadata(
                setting_dir=setting_dir,
                setting={
                    "name": "scene_off_flashlight_off",
                    "scene_lights_enabled": False,
                    "spawn_flashlight": False,
                    "enabled": False,
                    "intensity": 0.0,
                    "yaw_offset_degrees": 0.0,
                    "pitch_offset_degrees": 0.0,
                },
                scene_lights_enabled=False,
                scene_light_state={},
                disable_auto_exposure=True,
                disable_render_history=True,
                component_descs=component_descs,
                scene_off_lighting_isolation_requested=True)

            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = orbit_collection.json.load(f)

        rgb_capture_component = metadata["rgb_capture_component"]
        self.assertEqual(
            rgb_capture_component["long_name"],
            orbit_collection.SCENE_OFF_LIGHTING_ONLY_RGB_COMPONENT_LONG_NAME)
        self.assertEqual(
            rgb_capture_component["capture_profile"],
            orbit_collection.RGB_CAPTURE_PROFILE_LIGHTING_ONLY)
        self.assertTrue(rgb_capture_component["scene_off_lighting_only_rgb_requested"])
        self.assertIn(rgb_capture_component, metadata["capture_components"])

    def test_residual_scene_off_illumination_diagnostics_flags_bright_no_flashlight_control(self):
        diagnostics = orbit_collection.get_residual_scene_off_illumination_diagnostics(
            render_diagnostics={
                "no_flashlight_ever_control": True,
            },
            rgb_luma_diagnostics={
                "mean_luma_median": 136.0,
            })

        self.assertTrue(diagnostics["checked"])
        self.assertTrue(diagnostics["likely_residual_environment_static_or_material_lighting"])

    def test_build_config_keeps_sp_core_ini_keys_compatible(self):
        args = orbit_collection.parse_args([
            "--mode", "render",
            "--map-path", "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark",
            "--width", "64",
            "--height", "48",
            "--fov-degrees", "63",
        ])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = orbit_collection.build_config(
                args=args,
                benchmarking=True,
                max_num_frames=3,
                user_config_files=[user_config_file])

        for key in (
            "OVERRIDE_CONFIG_EDITOR_INI",
            "CONFIG_EDITOR_INI_STRING",
            "OVERRIDE_CONFIG_ENGINE_INI",
            "CONFIG_ENGINE_INI_STRING",
            "OVERRIDE_CONFIG_GAME_INI",
            "CONFIG_GAME_INI_STRING",
            "OVERRIDE_CONFIG_GAME_USER_SETTINGS_INI",
            "CONFIG_GAME_USER_SETTINGS_INI_STRING",
            "OVERRIDE_CONFIG_INPUT_INI",
            "CONFIG_INPUT_INI_STRING",
        ):
            self.assertIn(key, config.SP_CORE)

        self.assertTrue(config.SP_CORE.OVERRIDE_CONFIG_ENGINE_INI)
        self.assertIn("r.CustomDepth=3", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.AutoExposure=False", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.EyeAdaptationQuality=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.LocalExposure.HighlightContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.LocalExposure.ShadowContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.DynamicGlobalIlluminationMethod=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.ReflectionMethod=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.Lumen.DiffuseIndirect.Allow=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.Lumen.Reflections.Allow=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.TemporalAA.Quality=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

        for key in (
            "EDITOR_INI_CONFIG_VALUES",
            "ENGINE_INI_CONFIG_VALUES",
            "GAME_INI_CONFIG_VALUES",
            "GAME_USER_SETTINGS_INI_CONFIG_VALUES",
            "INPUT_INI_CONFIG_VALUES",
        ):
            self.assertIn(key, config.SP_CORE)
            self.assertEqual(list(config.SP_CORE[key].keys()), [])

        config_dump = config.dump()
        self.assertIn("CONFIG_ENGINE_INI_STRING", config_dump)
        self.assertIn("ENGINE_INI_CONFIG_VALUES: {}", config_dump)

    def test_orbit_build_config_validation_lighting_mode_disables_gi_for_deterministic_render(self):
        args = orbit_collection.parse_args([
            "--mode", "render",
            "--render-lighting-mode", "validation",
        ])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = orbit_collection.build_config(
                args=args,
                benchmarking=True,
                max_num_frames=3,
                user_config_files=[user_config_file])

        self.assertIn("r.DynamicGlobalIlluminationMethod=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.ReflectionMethod=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.Lumen.DiffuseIndirect.Allow=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.Lumen.Reflections.Allow=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.TemporalAA.Quality=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

    def test_run_build_config_editor_backend_sets_exact_editor_game_fields(self):
        editor_executable = (
            "/home/yashturkar/Linux_Unreal_Engine_5.5.4/Engine/Binaries/Linux/UnrealEditor")
        editor_uproject = os.path.join(
            ROOT_DIR, "cpp", "unreal_projects", "SpearSim", "SpearSim.uproject")
        args = flashlight_run.parse_args([
            "--editor",
            "--editor-executable", editor_executable,
            "--editor-uproject", editor_uproject,
            "--editor-launch-mode", "game",
            "--map", "apartment_0000",
            "--resx", "1282",
            "--resy", "888",
            "--camera-hfov", "63",
            "--camera-vfov", "46",
            "--flashlight-profile", "realistic_live_flashlight",
        ])

        config = flashlight_run.build_config(args=args)

        self.assertEqual(config.SPEAR.LAUNCH_MODE, "editor")
        self.assertEqual(config.SPEAR.INSTANCE.EDITOR_EXECUTABLE, editor_executable)
        self.assertEqual(config.SPEAR.INSTANCE.EDITOR_UPROJECT, editor_uproject)
        self.assertEqual(config.SPEAR.INSTANCE.EDITOR_LAUNCH_MODE, "game")
        self.assertEqual(config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resx, 1282)
        self.assertEqual(config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resy, 888)
        self.assertEqual(args.camera_hfov, 63.0)
        self.assertEqual(args.camera_vfov, 46.0)
        self.assertEqual(args.outer_cone_angle, 30.0)

    def test_run_build_config_default_preserves_packaged_game_backend(self):
        args = flashlight_run.parse_args([])

        config = flashlight_run.build_config(args=args)

        self.assertEqual(config.SPEAR.LAUNCH_MODE, "game")
        self.assertEqual(
            config.SPEAR.INSTANCE.GAME_EXECUTABLE,
            os.path.join(
                ROOT_DIR,
                "cpp", "unreal_projects", "SpearSim", "Standalone-Development",
                "Linux", "SpearSim.sh"))

    def test_run_build_config_editor_backend_rejects_missing_path(self):
        editor_uproject = os.path.join(
            ROOT_DIR, "cpp", "unreal_projects", "SpearSim", "SpearSim.uproject")
        args = flashlight_run.parse_args([
            "--editor",
            "--editor-executable", "/missing/UnrealEditor",
            "--editor-uproject", editor_uproject,
            "--editor-launch-mode", "game",
        ])

        with self.assertRaisesRegex(ValueError, "Editor executable does not exist"):
            flashlight_run.build_config(args=args)

    def test_run_build_config_can_preserve_auto_exposure_when_enabled(self):
        args = flashlight_run.parse_args(["--enable-auto-exposure"])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = flashlight_run.build_config(
                args=args,
                user_config_files=[user_config_file])

        self.assertTrue(config.SP_CORE.OVERRIDE_CONFIG_ENGINE_INI)
        self.assertIn("r.CustomDepth=3", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.DefaultFeature.AutoExposure=False", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.EyeAdaptationQuality=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.DefaultFeature.LocalExposure.HighlightContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.DefaultFeature.LocalExposure.ShadowContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.RayTracing.Enable=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.Lumen.HardwareRayTracing=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

    def test_run_build_config_realistic_live_suppresses_local_exposure_with_auto_exposure_enabled(self):
        args = flashlight_run.parse_args(["--live-lighting-mode", "realistic", "--enable-auto-exposure"])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = flashlight_run.build_config(
                args=args,
                user_config_files=[user_config_file])

        self.assertIn("r.CustomDepth=3", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.DefaultFeature.AutoExposure=False", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.EyeAdaptationQuality=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.LocalExposure.HighlightContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.LocalExposure.ShadowContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DynamicGlobalIlluminationMethod=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.ReflectionMethod=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.Lumen.DiffuseIndirect.Allow=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.Lumen.Reflections.Allow=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.RayTracing.Enable=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.Lumen.HardwareRayTracing=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.Lumen.Reflections.HardwareRayTracing=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.Lumen.ScreenProbeGather.HardwareRayTracing=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

    def test_run_build_config_realistic_live_hardware_ray_tracing_can_be_disabled(self):
        args = flashlight_run.parse_args([
            "--live-lighting-mode", "realistic",
            "--disable-hardware-ray-tracing",
        ])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = flashlight_run.build_config(
                args=args,
                user_config_files=[user_config_file])

        self.assertIn("r.DynamicGlobalIlluminationMethod=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.ReflectionMethod=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.RayTracing.Enable=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.Lumen.HardwareRayTracing=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

    def test_orbit_build_config_preserves_temporal_rendering_when_enabled(self):
        args = orbit_collection.parse_args(["--mode", "render", "--enable-render-history"])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = orbit_collection.build_config(
                args=args,
                benchmarking=True,
                max_num_frames=3,
                user_config_files=[user_config_file])

        self.assertIn("r.CustomDepth=3", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.AutoExposure=False", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.DynamicGlobalIlluminationMethod=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.ReflectionMethod=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertNotIn("r.TemporalAA.Quality=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

    def test_orbit_build_config_isolates_scene_off_residual_lighting(self):
        args = orbit_collection.parse_args(["--mode", "render", "--disable-scene-lights"])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = orbit_collection.build_config(
                args=args,
                benchmarking=True,
                max_num_frames=3,
                user_config_files=[user_config_file])

        self.assertIn("r.CustomDepth=3", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("[SystemSettings]", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("ShowFlag.SkyLighting=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("ShowFlag.GlobalIllumination=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("ShowFlag.IndirectLightingCache=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("ShowFlag.VolumetricLightmap=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("ShowFlag.Materials=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("ShowFlag.LightingOnlyOverride=1", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

    def test_run_build_config_disables_auto_exposure_by_default(self):
        args = flashlight_run.parse_args([])

        with tempfile.TemporaryDirectory() as temp_dir:
            user_config_file = os.path.join(temp_dir, "user_config.yaml")
            with open(user_config_file, "w", encoding="utf-8") as f:
                f.write(
                    "SP_CORE:\n"
                    "  OVERRIDE_CONFIG_ENGINE_INI: True\n"
                    "  CONFIG_ENGINE_INI_STRING: |\n"
                    "    [/Script/Engine.RendererSettings]\n"
                    "    r.CustomDepth=3\n")

            config = flashlight_run.build_config(
                args=args,
                user_config_files=[user_config_file])

        self.assertTrue(config.SP_CORE.OVERRIDE_CONFIG_ENGINE_INI)
        self.assertIn("r.CustomDepth=3", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.AutoExposure=False", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.EyeAdaptationQuality=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.LocalExposure.HighlightContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)
        self.assertIn("r.DefaultFeature.LocalExposure.ShadowContrastScale=0", config.SP_CORE.CONFIG_ENGINE_INI_STRING)

    def test_light_setting_names_reject_path_escape_segments(self):
        for name in (".", "..", ".hidden", "nested/path"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    orbit_collection.validate_light_settings(make_light_settings(name=name))

    def test_prepare_setting_output_dir_rejects_before_deleting(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = os.path.join(temp_dir, "output")
            os.makedirs(output_dir)
            sentinel = os.path.join(temp_dir, "sentinel.txt")
            with open(sentinel, "w", encoding="utf-8") as f:
                f.write("keep")

            for name in (".", "..", ".hidden", "nested/path"):
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        orbit_collection.prepare_setting_output_dir(
                            output_dir=output_dir,
                            setting_name=name,
                            keep_existing_output=False)
                    self.assertTrue(os.path.exists(sentinel))
                    self.assertTrue(os.path.exists(output_dir))

    def test_prepare_setting_output_dir_rejects_symlink_escape(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = os.path.join(temp_dir, "output")
            outside_dir = os.path.join(temp_dir, "outside")
            os.makedirs(output_dir)
            os.makedirs(outside_dir)
            sentinel = os.path.join(outside_dir, "sentinel.txt")
            with open(sentinel, "w", encoding="utf-8") as f:
                f.write("keep")
            os.symlink(outside_dir, os.path.join(output_dir, "escape"))

            with self.assertRaises(ValueError):
                orbit_collection.prepare_setting_output_dir(
                    output_dir=output_dir,
                    setting_name="escape",
                    keep_existing_output=False)
            self.assertTrue(os.path.exists(sentinel))

    def test_prepare_setting_output_dir_creates_depth_npy_and_viridis_dirs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setting_dir, frame_dirs = orbit_collection.prepare_setting_output_dir(
                output_dir=temp_dir,
                setting_name="baseline_on",
                keep_existing_output=False)

            self.assertEqual(
                frame_dirs["depth_meters_npy"],
                os.path.join(setting_dir, "frames", "depth_meters_npy"))
            self.assertEqual(
                frame_dirs["depth_meters_viridis"],
                os.path.join(setting_dir, "frames", "depth_meters_viridis"))
            self.assertTrue(os.path.isdir(frame_dirs["depth_meters_npy"]))
            self.assertTrue(os.path.isdir(frame_dirs["depth_meters_viridis"]))

    def test_get_setting_video_files_includes_rgb_and_one_depth_video(self):
        setting_dir = os.path.realpath("/tmp/orbit-output/baseline_on")

        video_files = orbit_collection.get_setting_video_files(setting_dir=setting_dir)

        self.assertEqual(set(video_files.keys()), {"rgb", "depth_meters_viridis"})
        self.assertEqual(
            video_files["rgb"],
            os.path.join(setting_dir, "rgb.mp4"))
        self.assertEqual(
            video_files["depth_meters_viridis"],
            os.path.join(setting_dir, "depth_meters_viridis.mp4"))

    def test_depth_range_and_normalization_are_stable_across_sequence(self):
        first_depth = np.array([[1.0, 2.0, np.inf]], dtype=np.float32)
        second_depth = np.array([[[3.0], [5.0], [np.nan]]], dtype=np.float32)

        min_depth, max_depth = orbit_collection.update_depth_range(first_depth)
        min_depth, max_depth = orbit_collection.update_depth_range(
            second_depth,
            min_depth=min_depth,
            max_depth=max_depth)
        first_visualization = orbit_collection.normalize_depth_for_visualization(
            depth=first_depth,
            min_depth=min_depth,
            max_depth=max_depth)
        second_visualization = orbit_collection.normalize_depth_for_visualization(
            depth=second_depth,
            min_depth=min_depth,
            max_depth=max_depth)

        self.assertEqual(min_depth, 1.0)
        self.assertEqual(max_depth, 5.0)
        self.assertEqual(first_visualization.tolist(), [[0, 63, 0]])
        self.assertEqual(second_visualization.tolist(), [[127, 255, 0]])

    def test_degenerate_depth_range_maps_finite_pixels_to_midpoint(self):
        depth = np.array([[4.0, np.inf]], dtype=np.float32)

        visualization = orbit_collection.normalize_depth_for_visualization(
            depth=depth,
            min_depth=4.0,
            max_depth=4.0)

        self.assertEqual(visualization.tolist(), [[128, 0]])

    def test_depth_visualization_percentile_bounds_clip_far_outlier(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            depth_frame_file = os.path.join(temp_dir, "frame_0000.npy")
            np.save(depth_frame_file, np.array([[1.0, 2.0, 3.0, 4.0, 100000.0]], dtype=np.float32))

            min_depth, max_depth = orbit_collection.get_depth_visualization_bounds(
                depth_frame_files=[depth_frame_file],
                lower_percentile=0.0,
                upper_percentile=75.0,
                finite_min_depth=1.0,
                finite_max_depth=100000.0)
            visualization = orbit_collection.normalize_depth_for_visualization(
                depth=np.load(depth_frame_file),
                min_depth=min_depth,
                max_depth=max_depth)

        self.assertEqual(min_depth, 1.0)
        self.assertEqual(max_depth, 4.0)
        self.assertEqual(visualization.tolist(), [[0, 85, 170, 255, 255]])

    def test_depth_visualization_explicit_bounds_override_percentiles(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            depth_frame_file = os.path.join(temp_dir, "frame_0000.npy")
            np.save(depth_frame_file, np.array([[1.0, 2.0, 3.0, 4.0, 100000.0]], dtype=np.float32))

            min_depth, max_depth = orbit_collection.get_depth_visualization_bounds(
                depth_frame_files=[depth_frame_file],
                lower_percentile=25.0,
                upper_percentile=75.0,
                explicit_min_depth=0.0,
                explicit_max_depth=10.0,
                finite_min_depth=1.0,
                finite_max_depth=100000.0)

        self.assertEqual(min_depth, 0.0)
        self.assertEqual(max_depth, 10.0)

    def test_depth_visualization_args_reject_invalid_bounds(self):
        invalid_argvs = [
            ["--intensity", "-1"],
            ["--intensity", "nan"],
            ["--attenuation-radius", "0"],
            ["--attenuation-radius", "inf"],
            ["--indirect-lighting-intensity", "-1"],
            ["--indirect-lighting-intensity", "nan"],
            ["--inner-cone-angle", "-1"],
            ["--inner-cone-angle", "nan"],
            ["--outer-cone-angle", "5", "--inner-cone-angle", "10"],
            ["--outer-cone-angle", "inf"],
            ["--source-radius", "-1"],
            ["--source-radius", "nan"],
            ["--soft-source-radius", "-1"],
            ["--soft-source-radius", "inf"],
            ["--scene-light-intensity-scale", "-1"],
            ["--scene-light-intensity-scale", "nan"],
            ["--scene-light-intensity-scale", "inf"],
            ["--disable-auto-exposure", "--enable-auto-exposure"],
            ["--enable-flashlight-inverse-square", "--disable-flashlight-inverse-square"],
            ["--disable-render-history", "--enable-render-history"],
            ["--depth-visualization-lower-percentile", "-1"],
            ["--depth-visualization-upper-percentile", "101"],
            ["--depth-visualization-lower-percentile", "90", "--depth-visualization-upper-percentile", "90"],
            ["--depth-visualization-min-meters", "10", "--depth-visualization-max-meters", "10"],
            ["--depth-visualization-max-samples", "0"],
        ]

        for argv in invalid_argvs:
            with self.subTest(argv=argv):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        orbit_collection.parse_args(argv)

    def test_run_scene_light_intensity_scale_rejects_invalid_values(self):
        invalid_argvs = [
            ["--intensity", "-1"],
            ["--intensity", "nan"],
            ["--attenuation-radius", "0"],
            ["--attenuation-radius", "inf"],
            ["--inner-cone-angle", "-1"],
            ["--inner-cone-angle", "nan"],
            ["--outer-cone-angle", "5", "--inner-cone-angle", "10"],
            ["--outer-cone-angle", "inf"],
            ["--source-radius", "-1"],
            ["--source-radius", "nan"],
            ["--soft-source-radius", "-1"],
            ["--soft-source-radius", "inf"],
            ["--scene-light-intensity-scale", "-1"],
            ["--scene-light-intensity-scale", "nan"],
            ["--scene-light-intensity-scale", "inf"],
            ["--startup-warmup-seconds", "-1"],
            ["--startup-warmup-seconds", "nan"],
            ["--disable-auto-exposure", "--enable-auto-exposure"],
            ["--enable-flashlight-inverse-square", "--disable-flashlight-inverse-square"],
        ]

        for argv in invalid_argvs:
            with self.subTest(argv=argv):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        flashlight_run.parse_args(argv)

    def test_light_settings_reject_non_finite_numbers(self):
        for key in ("intensity", "yaw_offset_degrees", "pitch_offset_degrees"):
            settings = make_light_settings()
            settings[0][key] = float("nan")
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    orbit_collection.validate_light_settings(settings)

    def test_light_settings_reject_non_boolean_scene_lights_enabled(self):
        settings = make_light_settings()
        settings[0]["scene_lights_enabled"] = "false"

        with self.assertRaises(ValueError):
            orbit_collection.validate_light_settings(settings)

    def test_light_settings_reject_invalid_spawn_flashlight_controls(self):
        settings = make_light_settings()
        settings[0]["spawn_flashlight"] = "false"
        with self.assertRaises(ValueError):
            orbit_collection.validate_light_settings(settings)

        settings = make_light_settings()
        settings[0]["spawn_flashlight"] = False
        with self.assertRaises(ValueError):
            orbit_collection.validate_light_settings(settings)

    def test_initial_render_light_setup_uses_first_setting_not_orbit_baseline(self):
        settings = [
            {
                "name": "scene_off_flashlight_off",
                "scene_lights_enabled": False,
                "spawn_flashlight": False,
                "enabled": False,
                "intensity": 0.0,
                "yaw_offset_degrees": 0.0,
                "pitch_offset_degrees": 0.0,
            },
            {
                "name": "scene_off_flashlight_on",
                "scene_lights_enabled": False,
                "enabled": True,
                "intensity": 1500.0,
                "yaw_offset_degrees": 1.0,
                "pitch_offset_degrees": -2.0,
            },
        ]

        args = orbit_collection.parse_args([])
        setup = orbit_collection.get_initial_render_light_setup(args=args, light_settings=settings)

        self.assertEqual(setup["setting_name"], "scene_off_flashlight_off")
        self.assertFalse(setup["spawn_flashlight"])
        self.assertIsNone(setup["command"])

    def test_initial_render_light_setup_spawns_with_first_setting_command_when_needed(self):
        settings = [
            {
                "name": "scene_on_flashlight_off",
                "scene_lights_enabled": True,
                "enabled": False,
                "intensity": 0.0,
                "yaw_offset_degrees": 0.0,
                "pitch_offset_degrees": 0.0,
            },
        ]

        args = orbit_collection.parse_args([])
        setup = orbit_collection.get_initial_render_light_setup(args=args, light_settings=settings)

        self.assertTrue(setup["spawn_flashlight"])
        self.assertFalse(setup["command"].enabled)
        self.assertEqual(setup["command"].intensity, 0.0)

    def test_initial_render_light_setup_uses_profile_intensity_when_setting_omits_intensity(self):
        settings = [
            {
                "name": "scene_on_flashlight_on",
                "scene_lights_enabled": True,
                "enabled": True,
                "yaw_offset_degrees": 0.0,
                "pitch_offset_degrees": 0.0,
            },
        ]
        args = orbit_collection.parse_args([])

        setup = orbit_collection.get_initial_render_light_setup(args=args, light_settings=settings)

        self.assertTrue(setup["spawn_flashlight"])
        self.assertTrue(setup["command"].enabled)
        self.assertEqual(setup["command"].intensity, args.intensity)

    def test_scene_light_render_groups_default_to_scene_on_then_scene_off(self):
        settings = [
            {
                "name": "scene_on_flashlight_off",
                "scene_lights_enabled": True,
                "enabled": False,
                "intensity": 0.0,
                "yaw_offset_degrees": 0.0,
                "pitch_offset_degrees": 0.0,
            },
            {
                "name": "scene_off_flashlight_on",
                "scene_lights_enabled": False,
                "enabled": True,
                "intensity": 1500.0,
                "yaw_offset_degrees": 0.0,
                "pitch_offset_degrees": 0.0,
            },
            {
                "name": "scene_on_flashlight_on",
                "enabled": True,
                "intensity": 1500.0,
                "yaw_offset_degrees": 0.0,
                "pitch_offset_degrees": 0.0,
            },
        ]

        groups = orbit_collection.get_scene_light_render_groups(settings)

        self.assertEqual(
            [(enabled, [setting["name"] for setting in group]) for enabled, group in groups],
            [
                (True, ["scene_on_flashlight_off", "scene_on_flashlight_on"]),
                (False, ["scene_off_flashlight_on"]),
            ])

    def test_scene_off_group_args_disable_scene_lights_independent_of_scene_on_scale(self):
        args = orbit_collection.parse_args(["--mode", "render", "--scene-light-intensity-scale", "0.2"])

        group_args = orbit_collection.get_scene_light_group_args(args=args, scene_lights_enabled=False)

        self.assertTrue(group_args.disable_scene_lights)
        self.assertEqual(group_args.scene_light_intensity_scale, 1.0)
        self.assertFalse(args.disable_scene_lights)
        self.assertEqual(args.scene_light_intensity_scale, 0.2)

    def test_checked_in_orbit_light_settings_are_valid(self):
        settings_file = os.path.join(ROOT_DIR, "examples", "flashlight", "orbit_light_settings.json")
        with open(settings_file, "r", encoding="utf-8") as f:
            settings = orbit_collection.json.load(f)

        orbit_collection.validate_light_settings(settings)
        self.assertEqual(
            [setting["name"] for setting in settings],
            [
                "scene_on_flashlight_off",
                "scene_off_flashlight_off",
                "scene_off_flashlight_on",
                "scene_on_flashlight_on",
            ])
        self.assertEqual(
            [setting["scene_lights_enabled"] for setting in settings],
            [True, False, False, True])
        self.assertFalse(settings[1]["spawn_flashlight"])
        self.assertEqual(settings[2]["intensity"], 1200.0)
        self.assertEqual(settings[3]["intensity"], 1200.0)

    def test_planar_calibration_spec_uses_packaged_dark_cafeteria_at_100_meters(self):
        spec_file = os.path.join(
            ROOT_DIR, "examples", "flashlight", "planar_calibration_orbit_spec.json")
        with open(spec_file, "r", encoding="utf-8") as f:
            spec = json.load(f)

        orbit_collection.validate_orbit_spec(spec)
        self.assertIsNone(spec["map"])
        self.assertEqual(
            spec["map_path"],
            "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/"
            "cafeteria_500sqft_v2_flashlight_validation_dark")
        self.assertEqual(spec["start_camera_pose"]["camera_location"]["Z"], 10000.0)
        self.assertEqual(spec["target_point"]["Z"], 10000.0)

    def test_planar_proxy_setup_skips_undeclared_optional_properties(self):
        class PackagedCrashFaithfulProxy(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self):
                self.derived_state = {
                    "unqualified_function_descs": {
                        name: object()
                        for name in (
                            "SetVisibility", "SetIntensity", "SetIndirectLightingIntensity",
                            "SetAffectsWorld", "RecaptureSky")
                    },
                    "qualified_function_descs": {},
                }
                self.events = []

            def __getattribute__(self, name):
                if name in {
                        "get_editor_property", "set_editor_property", "get_property_value",
                        "set_property_value", "always_persist_rendering_state",
                        "bAlwaysPersistRenderingState", "PostProcessSettings",
                        "post_process_settings", "ShowFlagSettings", "show_flag_settings",
                        "ShowFlags", "show_flags", "Intensity", "IndirectLightingIntensity"}:
                    object.__getattribute__(self, "events").append(
                        ("unsafe-attribute-resolution", name))
                    raise AssertionError("packaged property proxy crash")
                return object.__getattribute__(self, name)

            def call(self, function_name, args=None, **kwargs):
                self.events.append(("declared-call", function_name, args, kwargs))

        component = PackagedCrashFaithfulProxy()

        deterministic = orbit_collection.configure_deterministic_capture_component(component)
        show_flags = orbit_collection.configure_scene_off_capture_show_flags(component)
        environment = orbit_collection.disable_scene_environment_component(
            component, "USkyLightComponent")

        self.assertFalse(deterministic["always_persist_rendering_state_disabled"])
        self.assertFalse(deterministic["dynamic_global_illumination_override_disabled"])
        self.assertFalse(deterministic["reflection_override_disabled"])
        self.assertFalse(show_flags["configured"])
        self.assertTrue(environment["visibility_disabled"])
        self.assertEqual(environment["methods_zeroed"], 3)
        self.assertEqual(environment["properties_zeroed"], 0)
        self.assertFalse(any(
            event[:2] == ("declared-call", "SetAffectsWorld")
            for event in component.events))
        self.assertFalse(any(event[0] == "unsafe-attribute-resolution" for event in component.events))

    def test_viewport_optics_proxy_fallbacks_remain_unverified_without_property_probes(self):
        class PackagedCrashFaithfulProxy(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self, function_names=()):
                self.derived_state = {
                    "unqualified_function_descs": {name: object() for name in function_names},
                    "qualified_function_descs": {},
                }
                self.events = []

            def __getattribute__(self, name):
                if name in {
                        "get_editor_property", "set_editor_property", "FOVAngle",
                        "OuterConeAngle", "PlayerCameraManager", "ViewTarget", "POV"}:
                    object.__getattribute__(self, "events").append(
                        ("unsafe-attribute-resolution", name))
                    raise AssertionError("packaged property proxy crash")
                return object.__getattribute__(self, name)

            def call(self, *args, **kwargs):
                self.events.append(("unexpected-call", args, kwargs))
                raise AssertionError("absent reflected methods must not be called")

        class Controller(PackagedCrashFaithfulProxy):
            def __init__(self, manager):
                super().__init__()
                self.manager = manager

            def get_property_value(self, property_name, as_unreal_object=None, as_value=None):
                self.events.append((
                    "explicit-property-read", property_name, as_unreal_object, as_value))
                if property_name == "PlayerCameraManager" and as_unreal_object == "APlayerCameraManager":
                    return self.manager
                raise AssertionError("optional property resolution is unsafe")

        model = orbit_collection.camera_calibration.resolve_camera_model(
            width=1280, height=887, camera_hfov=63.0, camera_vfov=46.0,
            width_constrained=True, height_constrained=True)
        manager = PackagedCrashFaithfulProxy()
        controller = Controller(manager)
        spotlight = PackagedCrashFaithfulProxy()

        readback = orbit_collection.collect_runtime_optics_readback(
            capture_path="viewport",
            camera_model=model,
            width=1280,
            height=887,
            spotlight_component=spotlight,
            light_actor=None,
            requested_camera_transform=None,
            viewport_player_controller=controller,
            requested_outer_half_angle_degrees=30.0)

        self.assertEqual(readback["camera"]["horizontal_fov_degrees"]["verdict"], "unverified")
        self.assertEqual(readback["camera"]["aspect_ratio"]["verdict"], "unverified")
        self.assertEqual(readback["spotlight_cone"]["verdict"], "unverified")
        self.assertEqual(controller.events, [
            ("explicit-property-read", "PlayerCameraManager", "APlayerCameraManager", None)])
        self.assertEqual(manager.events, [])
        self.assertEqual(spotlight.events, [])

    def test_derived_state_collision_retains_normal_python_behavior(self):
        class OrdinaryObject:
            def __init__(self):
                self.derived_state = {
                    "unqualified_function_descs": {},
                    "qualified_function_descs": {},
                }
                self.SourceRadius = 1.0
                self.calls = 0

            def SetFOV(self, NewFOV):
                self.calls += 1
                self.fov = NewFOV

        ordinary = OrdinaryObject()

        self.assertTrue(orbit_collection.try_call_method(ordinary, "SetFOV", NewFOV=63.0))
        self.assertTrue(flashlight_run.try_call_method(ordinary, "SetFOV", NewFOV=64.0))
        self.assertTrue(orbit_collection.flashlight_profiles.try_call_method(
            ordinary, "SetFOV", NewFOV=65.0))
        self.assertTrue(orbit_collection.try_set_float_property(
            ordinary, ("SourceRadius",), 12.0))
        self.assertTrue(flashlight_run.try_set_float_property(
            ordinary, ("SourceRadius",), 13.0))
        self.assertTrue(orbit_collection.flashlight_profiles.try_set_reflected_property(
            ordinary, ("SourceRadius",), 14.0))
        self.assertEqual(ordinary.calls, 3)
        self.assertEqual(ordinary.fov, 65.0)
        self.assertEqual(ordinary.SourceRadius, 14.0)

    def test_orbit_fallbacks_do_not_probe_absent_unreal_proxy_members(self):
        class PackagedCrashFaithfulProxy(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self):
                self.derived_state = {
                    "unqualified_function_descs": {},
                    "qualified_function_descs": {},
                }
                self.events = []

            def __getattribute__(self, name):
                if name in {"MissingMethod", "set_editor_property", "SourceRadius"}:
                    object.__getattribute__(self, "events").append(
                        ("unsafe-attribute-resolution", name))
                    raise AssertionError("packaged property proxy crash")
                return object.__getattribute__(self, name)

            def call(self, *args, **kwargs):
                self.events.append(("unexpected-call", args, kwargs))
                raise AssertionError("absent methods must not be called")

            def set_property_value(self, property_name, value):
                self.events.append(("explicit-property-write", property_name, value))
                raise AttributeError(property_name)

            def get_property_value(self, property_name, as_value=None):
                self.events.append(("explicit-property-read", property_name, as_value))
                raise AttributeError(property_name)

        proxy = PackagedCrashFaithfulProxy()

        self.assertFalse(orbit_collection.try_call_method(proxy, "MissingMethod"))
        self.assertFalse(orbit_collection.try_set_float_property(
            proxy, ("SourceRadius",), 12.0))
        self.assertFalse(orbit_collection.flashlight_profiles.try_call_method(
            proxy, "MissingMethod"))
        self.assertFalse(orbit_collection.flashlight_profiles.try_set_reflected_property(
            proxy, ("SourceRadius",), 12.0))
        self.assertEqual(
            orbit_collection.flashlight_profiles.try_get_reflected_property(
                proxy, ("SourceRadius",)),
            (False, None))
        self.assertEqual(
            orbit_collection.read_runtime_method(proxy, ("MissingMethod",))["state"],
            "unverified")
        self.assertFalse(any(event[0] == "unsafe-attribute-resolution" for event in proxy.events))
        self.assertFalse(any(event[0] == "unexpected-call" for event in proxy.events))

    def test_orbit_spec_rejects_non_finite_nested_numbers(self):
        invalid_specs = []
        spec = make_orbit_spec()
        spec["orbit_radius"] = float("inf")
        invalid_specs.append(spec)
        spec = make_orbit_spec()
        spec["start_camera_pose"]["camera_location"]["X"] = float("nan")
        invalid_specs.append(spec)
        spec = make_orbit_spec()
        spec["light_baseline_settings"]["yaw_offset_degrees"] = float("-inf")
        invalid_specs.append(spec)

        for spec in invalid_specs:
            with self.subTest(spec=spec):
                with self.assertRaises(ValueError):
                    orbit_collection.validate_orbit_spec(spec)

    def test_synthetic_bayer_selects_all_rggb_parities_and_preserves_row_order(self):
        rgb = np.zeros((2, 4, 3), dtype=np.float32)
        rgb[:, :, 0] = [[1, 2, 3, 4], [5, 6, 7, 8]]
        rgb[:, :, 1] = [[11, 12, 13, 14], [15, 16, 17, 18]]
        rgb[:, :, 2] = [[21, 22, 23, 24], [25, 26, 27, 28]]
        packed = orbit_collection.pack_scene_linear_rgb_to_rggb16le(rgb, 1.0)
        np.testing.assert_array_equal(
            packed["samples"], np.array([[1, 12, 3, 14], [15, 26, 17, 28]], dtype="<u2"))
        self.assertEqual(packed["payload_size_bytes"], 16)
        self.assertEqual(
            np.frombuffer(packed["payload"], dtype="<u2").reshape(2, 4).tolist(),
            [[1, 12, 3, 14], [15, 26, 17, 28]])

    def test_synthetic_bayer_fixed_quantization_boundaries_saturation_and_no_normalization(self):
        rgb = np.zeros((2, 4, 3), dtype=np.float64)
        selected = [-1.0, 0.49, 0.5, 1.5, 65534.5, 65535.0, 70000.0, 2.5]
        rgb[0, 0, 0], rgb[0, 1, 1], rgb[0, 2, 0], rgb[0, 3, 1] = selected[:4]
        rgb[1, 0, 1], rgb[1, 1, 2], rgb[1, 2, 1], rgb[1, 3, 2] = selected[4:]
        packed = orbit_collection.pack_scene_linear_rgb_to_rggb16le(rgb, 1.0)
        self.assertEqual(
            packed["samples"].ravel().tolist(),
            [0, 0, 1, 2, 65535, 65535, 65535, 3])
        self.assertEqual(packed["negative_input_count"], 1)
        self.assertEqual(packed["saturation_count"], 3)
        scaled = orbit_collection.pack_scene_linear_rgb_to_rggb16le(rgb, 2.0)
        self.assertEqual(scaled["samples"][0, 2], 1)
        self.assertEqual(scaled["samples"][0, 3], 3)

    def test_synthetic_bayer_is_little_endian_exact_length_and_rejects_invalid_input(self):
        rgb = np.zeros((2, 2, 3), dtype=np.float32)
        rgb[0, 0, 0] = 0x1234
        packed = orbit_collection.pack_scene_linear_rgb_to_rggb16le(rgb, 1.0)
        self.assertEqual(packed["payload"][:2], b"\x34\x12")
        self.assertEqual(len(packed["payload"]), 2 * 2 * 2)
        with self.assertRaisesRegex(ValueError, "even width and height"):
            orbit_collection.pack_scene_linear_rgb_to_rggb16le(
                np.zeros((3, 2, 3), dtype=np.float32), 1.0)
        invalid = np.zeros((2, 2, 3), dtype=np.float32)
        invalid[0, 0, 0] = np.nan
        with self.assertRaisesRegex(ValueError, "finite"):
            orbit_collection.pack_scene_linear_rgb_to_rggb16le(invalid, 1.0)

    def test_production_raw_descriptor_is_dedicated_and_excludes_post_process(self):
        descriptors = orbit_collection.get_capture_component_descs(production_raw=True)
        rgb = orbit_collection.get_rgb_capture_component_desc(descriptors)
        self.assertEqual(
            rgb["long_name"], "DefaultSceneRoot.linear_scene_color_hdr_fp16_")
        self.assertEqual(rgb["capture_source"], "SCS_SceneColorHDR")
        self.assertEqual(rgb["pixel_format"], "PF_FloatRGBA")
        self.assertEqual(rgb["channel_data_type"], "Float16")
        self.assertFalse(rgb["apply_post_process_volumes"])
        preview = orbit_collection.get_capture_component_descs()
        self.assertEqual(
            orbit_collection.get_rgb_capture_component_desc(preview)["long_name"],
            "DefaultSceneRoot.final_tone_curve_hdr_")

    def test_camera_sensor_generator_raw_descriptor_matches_runtime_contract(self):
        generator_file = os.path.join(
            ROOT_DIR, "editor", "create_asset_bp_camera_sensor.py")
        with open(generator_file, encoding="utf-8") as stream:
            tree = ast.parse(stream.read(), filename=generator_file)

        constants = {}
        blueprint_value = None
        for node in tree.body:
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            target = node.targets[0]
            if not isinstance(target, ast.Name):
                continue
            if target.id == "blueprint_desc":
                blueprint_value = node.value
            else:
                try:
                    constants[target.id] = ast.literal_eval(node.value)
                except (ValueError, TypeError):
                    pass
        self.assertIsInstance(blueprint_value, ast.Dict)

        def source_value(node):
            if isinstance(node, ast.Constant):
                return node.value
            if isinstance(node, ast.Name) and node.id in constants:
                return constants[node.id]
            if isinstance(node, ast.Attribute):
                return ast.unparse(node)
            return ast.unparse(node)

        component_list = None
        for key_node, value_node in zip(blueprint_value.keys, blueprint_value.values):
            if source_value(key_node) == "component_descs":
                component_list = value_node
                break
        self.assertIsInstance(component_list, ast.List)
        descriptors = []
        for descriptor_node in component_list.elts:
            descriptor = {
                source_value(key_node): source_value(value_node)
                for key_node, value_node in zip(descriptor_node.keys, descriptor_node.values)
            }
            descriptors.append(descriptor)
        raw = [
            descriptor for descriptor in descriptors
            if descriptor.get("name") == "linear_scene_color_hdr_fp16_"
        ]
        self.assertEqual(len(raw), 1)
        raw = raw[0]
        contract = orbit_collection.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT
        self.assertEqual((raw["width"], raw["height"], raw["fov_angle"]), (
            contract["width"], contract["height"], contract["fov_angle"]))
        self.assertEqual(raw["capture_source"], "unreal.SceneCaptureSource.SCS_SCENE_COLOR_HDR")
        self.assertEqual(raw["channel_data_type"], "unreal.SpArrayDataType.FLOAT16")
        self.assertEqual(raw["texture_render_target_format"],
                         "unreal.TextureRenderTargetFormat.RTF_RGBA16F")
        self.assertEqual(raw["num_channels_per_pixel"], contract["num_channels_per_pixel"])
        self.assertEqual(raw["texture_render_target_srgb"], contract["srgb"])
        self.assertEqual(
            raw["texture_render_target_force_linear_gamma"],
            contract["force_linear_gamma"])
        self.assertEqual(raw["texture_render_target_gamma"], contract["target_gamma"])
        self.assertTrue(raw["use_scene_view_extension"])
        self.assertTrue(raw["read_pixel_data"])
        self.assertEqual(raw["buffering_mode"], "unreal.SpBufferingMode.SINGLE_BUFFERED")
        self.assertFalse(raw["capture_every_frame"])
        self.assertFalse(raw["capture_on_movement"])
        self.assertFalse(raw["always_persist_rendering_state"])
        self.assertEqual(raw["post_process_blend_weight"], 0.0)
        runtime_raw = orbit_collection.get_rgb_capture_component_desc(
            orbit_collection.get_capture_component_descs(production_raw=True))
        for key in (
                "capture_source", "render_target_format", "pixel_format",
                "channel_data_type", "num_channels_per_pixel"):
            self.assertEqual(runtime_raw[key], contract[key])

    def test_all_clid_raw_runtime_getters_have_proven_ue55_signatures(self):
        for property_name, method_name in orbit_collection.CLID_RAW_RUNTIME_METHODS.items():
            with self.subTest(property_name=property_name, method_name=method_name):
                self.assertTrue(
                    orbit_collection.flashlight_profiles.has_proven_ue55_reflected_signature(
                        method_name, {}))
        self.assertTrue(
            orbit_collection.flashlight_profiles.has_proven_ue55_reflected_signature(
                "ConfigureCLIDRawLinearCapture", {}))
        self.assertTrue(
            orbit_collection.flashlight_profiles.has_proven_ue55_reflected_signature(
                "PrepareCLIDCapture", {"CaptureTransactionIdentity": 1}))
        self.assertTrue(
            orbit_collection.flashlight_profiles.has_proven_ue55_reflected_signature(
                "GetActorScale3D", {}))
        self.assertTrue(
            orbit_collection.flashlight_profiles.has_proven_ue55_reflected_signature(
                "GetMaterial", {"ElementIndex": 0}))

    def test_reflected_read_pixel_data_getter_is_invoked_and_verified(self):
        class ReflectedProxy(orbit_collection.spear.UnrealObject):
            __setattr__ = object.__setattr__

            def __init__(self):
                self.derived_state = {
                    "unqualified_function_descs": {"GetRuntimeReadPixelData": object()},
                    "qualified_function_descs": {},
                }
                self.calls = []

            def call(self, function_name, args=None, as_value=False, **kwargs):
                self.calls.append((function_name, args, as_value))
                return True

        component = ReflectedProxy()
        readback = orbit_collection.read_runtime_method(
            component, ("GetRuntimeReadPixelData",))
        self.assertEqual(readback, {
            "state": "verified",
            "method": "GetRuntimeReadPixelData",
            "actual": True,
        })
        self.assertEqual(
            component.calls, [("GetRuntimeReadPixelData", {}, True)])

    def test_cpp_raw_configuration_and_format_validation_are_separate_from_isolation(self):
        source = os.path.join(
            ROOT_DIR, "cpp", "unreal_plugins", "SpUnrealTypes", "Source",
            "SpUnrealTypes", "SpSceneCaptureComponent2D.cpp")
        with open(source, encoding="utf-8") as stream:
            text = stream.read()
        raw_body = text.split(
            "void USpSceneCaptureComponent2D::ConfigureCLIDRawLinearCapture()", 1)[1].split(
                "float USpSceneCaptureComponent2D::GetRuntimeFOVAngle()", 1)[0]
        self.assertIn("SCS_SceneColorHDR", raw_body)
        self.assertIn("RTF_RGBA16f", raw_body)
        self.assertIn("ESpArrayDataType::Float16", raw_body)
        self.assertIn("bTextureRenderTargetSRGB = false", raw_body)
        self.assertIn("bTextureRenderTargetForceLinearGamma = true", raw_body)
        self.assertIn("TextureRenderTargetGamma = 1.0f", raw_body)
        self.assertIn("WeightedBlendables.Array.Empty", raw_body)
        self.assertNotIn("ConfigureCLIDIsolation", raw_body)
        self.assertGreaterEqual(text.count("PF_FloatRGBA"), 3)
        self.assertIn("actual_bytes_per_pixel == getDeclaredBytesPerPixel", text)
        frame_getter = text.split(
            "int64 USpSceneCaptureComponent2D::GetRuntimeEngineFrameIdentity()", 1)[1].split(
                "int64 USpSceneCaptureComponent2D::GetRuntimeCaptureSerial()", 1)[0]
        self.assertIn("completed_engine_frame_identity_", frame_getter)
        self.assertNotIn("GFrameCounter", frame_getter)
        configuration_getter = text.split(
            "bool USpSceneCaptureComponent2D::GetRuntimeCLIDRawConfigurationValid()", 1)[1].split(
                "FString USpSceneCaptureComponent2D::GetRuntimeCaptureSourceDeclaration()", 1)[0]
        self.assertNotIn("bCameraCutThisFrame", configuration_getter)
        self.assertIn("view.bCameraCut", text)
        self.assertIn("view_family->RenderTarget == capture_target", text)
        self.assertIn("capture_target != nullptr", text)
        header_path = os.path.join(
            ROOT_DIR, "cpp", "unreal_plugins", "SpUnrealTypes", "Source",
            "SpUnrealTypes", "SpSceneCaptureComponent2D.h")
        with open(header_path, encoding="utf-8") as stream:
            header_text = stream.read()
        self.assertIn("std::atomic<const FRenderTarget*>", header_text)
        self.assertIn("refreshCaptureRenderTarget_GameThread", text)
        self.assertIn("active_.store(false, std::memory_order_release)", text)
        terminate_body = text.split(
            "void USpSceneCaptureComponent2D::Terminate()", 1)[1].split(
                "bool USpSceneCaptureComponent2D::IsInitialized()", 1)[0]
        self.assertLess(
            terminate_body.index("FlushRenderingCommands()"),
            terminate_body.index("readback_buffers_ = {nullptr, nullptr}"))
        self.assertLess(
            terminate_body.index("FlushRenderingCommands()"),
            terminate_body.index("scene_view_extension_ = nullptr"))
        self.assertIn("void USpSceneCaptureComponent2D::BeginDestroy()", text)
        self.assertNotIn("GetLastEyeAdaptationExposure", text)
        self.assertNotIn("view.State->GetPreExposure()", text)
        self.assertIn("SP_ASSERT(!clid_capture_submission_pending_.exchange(true))", text)
        self.assertIn("SP_ASSERT(BufferingMode == ESpBufferingMode::SingleBuffered)", text)
        self.assertIn("const FSpCaptureMetadata capture_metadata = snapshotSubmittedCaptureMetadata()", text)
        self.assertIn("publishCompletedCaptureMetadata(capture_metadata)", text)
        self.assertNotIn('TEXT("row_0_top_left_rows_top_to_bottom")', text)

    def test_cpp_submission_metadata_is_captured_before_all_readback_commands(self):
        source = os.path.join(
            ROOT_DIR, "cpp", "unreal_plugins", "SpUnrealTypes", "Source",
            "SpUnrealTypes", "SpSceneCaptureComponent2D.cpp")
        with open(source, encoding="utf-8") as stream:
            text = stream.read()
        sections = {
            "single": text.split("SpPackedArray USpSceneCaptureComponent2D::readPixelsSingleBuffered()", 1)[1].split("// double-buffered mode", 1)[0],
            "double": text.split("void USpSceneCaptureComponent2D::enqueueCopyPixelsDoubleBuffered()", 1)[1].split("SpPackedArray USpSceneCaptureComponent2D::readPixelsDoubleBuffered()", 1)[0],
            "triple": text.split("void USpSceneCaptureComponent2D::enqueueCopyPixelsTripleBuffered()", 1)[1].split("SpPackedArray USpSceneCaptureComponent2D::readPixelsTripleBuffered()", 1)[0],
        }
        single_snapshot = sections["single"].index(
            "const FSpCaptureMetadata expected_capture_metadata =")
        single_enqueue = sections["single"].index(
            "ENQUEUE_RENDER_COMMAND(SpReadCLIDSubmissionSnapshot)")
        self.assertLess(single_snapshot, single_enqueue)
        self.assertIn("expected_capture_metadata]", sections["single"])
        self.assertIn("readback_capture_metadata_.at(0)", sections["single"])

        for mode in ("double", "triple"):
            section = sections[mode]
            with self.subTest(mode=mode):
                snapshot = section.index(
                    "const FSpCaptureMetadata capture_metadata = snapshotSubmittedCaptureMetadata()")
                enqueue = section.index("ENQUEUE_RENDER_COMMAND")
                self.assertLess(snapshot, enqueue)
                self.assertIn("capture_metadata]", section)
        self.assertIn("SP_ASSERT(num_readbacks_pending_ == 0)", sections["double"])
        self.assertIn("SP_ASSERT(num_readbacks_pending_ == 0)", sections["triple"])

    def test_generic_single_buffer_transaction_member_publishes_joined_metadata(self):
        source = os.path.join(
            ROOT_DIR, "cpp", "unreal_plugins", "SpUnrealTypes", "Source",
            "SpUnrealTypes", "SpSceneCaptureComponent2D.cpp")
        with open(source, encoding="utf-8") as stream:
            text = stream.read()
        single = text.split(
            "SpPackedArray USpSceneCaptureComponent2D::readPixelsSingleBuffered()", 1
        )[1].split("// double-buffered mode", 1)[0]
        generic = single.split("} else {", 1)[1]
        self.assertIn("snapshotSubmittedCaptureMetadata()", generic)
        self.assertIn("capture_metadata.CaptureSerial >= 0", generic)
        self.assertIn("joinRendererPreExposure_RenderThread(capture_metadata)", generic)
        self.assertIn("readback, dest_ptr, completed_metadata", generic)
        self.assertNotIn("readback, dest_ptr, FSpCaptureMetadata()", generic)

    def test_clid_raw_exposure_scale_is_strictly_derived_from_observed_pre_exposure(self):
        values = {
            "configuration_valid": True, "read_pixel_data": True,
            "capture_source": "SCS_SceneColorHDR",
            "render_target_format": "RTF_RGBA16f", "pixel_format": "PF_FloatRGBA",
            "channel_data_type": "Float16", "num_channels_per_pixel": 4,
            "width": 2, "height": 2, "fov_angle": 63.0, "srgb": False,
            "force_linear_gamma": True, "target_gamma": 1.0,
            "override_render_target_format": True,
            "override_render_target_srgb": True,
            "override_render_target_force_linear_gamma": True,
            "override_render_target_gamma": True, "use_scene_view_extension": True,
            "capture_every_frame": False, "capture_on_movement": False,
            "always_persist_rendering_state": False, "post_process_blend_weight": 0.0,
            "buffering_mode": "SingleBuffered", "pre_exposure_disabled": True,
            "manual_exposure_configured": True,
            "post_process_configuration_intent_valid": True,
            "temporal_state_disabled": True, "row_pitch_bytes": 16,
            "mapped_buffer_height": 2,
            "orientation": "unverified_requires_packaged_asymmetric_chart",
            "engine_frame_identity": 10, "capture_serial": 1,
            "capture_transaction_identity": 2, "camera_cut_applied": True,
            "capture_pre_exposure": 4.0, "capture_exposure_scale": 0.25,
        }

        def evidence(overrides=None):
            actual = values | (overrides or {})
            return {
                "contract_version": "spear.clid_raw_runtime_evidence.v1",
                "provenance": orbit_collection.SYNTHETIC_BAYER_PROVENANCE,
                "readbacks": {
                    key: {"state": "verified", "method": orbit_collection.CLID_RAW_RUNTIME_METHODS[key], "actual": value}
                    for key, value in actual.items()},
            }

        observed = orbit_collection.validate_clid_raw_runtime_evidence(
            evidence(), width=2, height=2)
        self.assertEqual(observed["capture_pre_exposure"], 4.0)
        self.assertEqual(observed["capture_exposure_scale"], 0.25)
        for invalid in (0.5, -1.0, float("nan"), float("inf")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                orbit_collection.validate_clid_raw_runtime_evidence(
                    evidence({"capture_exposure_scale": invalid}), width=2, height=2)
        for overrides in (
                {"read_pixel_data": False},
                {"mapped_buffer_height": 1},
                {"mapped_buffer_height": True}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                orbit_collection.validate_clid_raw_runtime_evidence(
                    evidence(overrides), width=2, height=2)
        for mutation in ("wrong", "missing", "extra"):
            with self.subTest(method_mutation=mutation):
                forged = evidence()
                readback = forged["readbacks"]["capture_pre_exposure"]
                if mutation == "wrong":
                    readback["method"] = "forged"
                elif mutation == "missing":
                    readback.pop("method")
                else:
                    readback["method_alias"] = readback["method"]
                with self.assertRaises(ValueError):
                    orbit_collection.validate_clid_raw_runtime_evidence(
                        forged, width=2, height=2)


if __name__ == "__main__":
    unittest.main()
